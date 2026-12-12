"""Storage boundary. SQLite remains authoritative; Bigtable is an optional exchange adapter."""
import base64
import json
import time
from typing import Protocol
from ..layered_memory import MemoryStore


class RecordStore(Protocol):
    def put(self, user: str, layer: str, key: str, value: dict): ...
    def get(self, user: str, layer: str, key: str) -> dict | None: ...
    def delete(self, user: str, layer: str, key: str): ...


class SQLiteRepository:
    def __init__(self, db):
        self.db = db
        self.store = MemoryStore(db)
        from .storage import StorageDesign
        self.design=StorageDesign(db)

    def owner(self, user, session=None):
        owner = self.store.user(user)
        if not owner: raise LookupError('Unknown memory owner')
        if session: self.db.owned_session(user, session)
        return owner

    def notes(self, user, session=None):
        self.owner(user, session)
        notes=self.store.notes(user, session, limit=1000)
        return self._eligible_notes(user,notes)

    def retrieval_notes(self, user, session=None, *, include_history=False):
        """Past preferences remain searchable without promoting past tasks to current work."""
        self.owner(user,session)
        self.store.sync_facts(user)
        notes=self.db.rows("""SELECT * FROM memory_l1 WHERE user_id=? AND status='active'
            AND (? OR session_id IS NULL OR session_id=? OR kind IN ('profile','preference'))
            ORDER BY updated DESC,id""",(user,int(include_history),session))
        return [{**n,'scope':'durable' if n['session_id'] is None else
                 'this_conversation' if n['session_id']==session else 'historical_conversation'}
                for n in self._eligible_notes(user,notes)]

    def preferences(self,user):
        """Read all eligible enduring preferences, without a first-page cutoff."""
        self.owner(user);self.store.sync_facts(user)
        notes=self.db.rows("SELECT * FROM memory_l1 WHERE user_id=? AND status='active' AND session_id IS NULL AND memory_key LIKE 'preference.%' ORDER BY updated DESC,id",(user,))
        return [{'memory_key':n['memory_key'],'text':n['text']} for n in self._eligible_notes(user,notes)]

    def evidence_notes(self, user, note_ids):
        """Validate exact L3 citations across owned chats, independent of retrieval scope."""
        self.owner(user)
        ids=set(note_ids)
        if not ids:return []
        # A summary may cite more than SQLite's bind-variable limit. Filter this
        # user's rows in memory; never load another user's evidence.
        notes=self.db.rows("SELECT * FROM memory_l1 WHERE user_id=? AND status='active' ORDER BY updated DESC,id",(user,))
        return self._eligible_notes(user,[n for n in notes if n['id'] in ids])

    def _eligible_notes(self, user, notes):
        now=time.time();consent_floor=self.store.user(user)['memory_opt_in_after']
        visible={r['id']:r['session_id'] for r in self.db.rows('''SELECT m.id,m.session_id FROM messages m
            JOIN sessions s ON s.id=m.session_id WHERE s.user_id=? AND m.role='user'
            AND m.id>s.context_floor AND m.id>? AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(user,consent_floor))}
        metadata={r['note_id']:r for r in self.db.rows('SELECT m.* FROM memory_l1_metadata m JOIN memory_l1 n ON n.id=m.note_id WHERE n.user_id=?',(user,))}
        external={r['note_id'] for r in self.db.rows('SELECT note_id FROM memory_transaction_sources WHERE user_id=?',(user,))}
        return [{**n,**{k:v for k,v in metadata.get(n['id'],{}).items() if k!='note_id'}} for n in notes
                if (n['id'] in external or n['source_message'] in visible and n['session_id'] in (None,visible[n['source_message']])) and metadata.get(n['id'],{}).get('valid_from',0)<=now and (metadata.get(n['id'],{}).get('valid_until') is None or metadata[n['id']]['valid_until']>now)]

    def lexical(self,user,notes,terms,*,include_scores=False):
        if not notes or not terms:return []
        ids=[n['id'] for n in notes]
        match=' OR '.join('"'+t.replace('"','""')+'"' for t in sorted(terms)[:20])
        placeholders=','.join('?' for _ in ids)
        rows=self.db.rows('SELECT f.note_id,bm25(memory_l1_fts) score FROM memory_l1_fts f JOIN memory_l1 n ON n.id=f.note_id '
            'WHERE memory_l1_fts MATCH ? AND n.user_id=? AND n.id IN ('+placeholders+') ORDER BY score,n.updated DESC LIMIT 128',(match,user,*ids))
        return rows if include_scores else [r['note_id'] for r in rows]

    def embeddings(self, user, ids, model, dimensions):
        # Filter the tenant and eligible note IDs BEFORE building a vector index.
        return [r for r in self.db.rows('SELECT * FROM memory_l1_embeddings WHERE user_id=? AND model=? AND dimensions=?',
                (user, model, dimensions)) if r['note_id'] in ids]

    def graph_rows(self, user, note_ids, as_of=None):
        eligible = set(note_ids)
        as_of=time.time() if as_of is None else as_of
        edges = self.db.rows('''SELECT e.*,s.label subject,o.label object,s.entity_type subject_type,o.entity_type object_type
            FROM memory_l2_edges e JOIN memory_l2_entities s ON s.id=e.subject_id
            JOIN memory_l2_entities o ON o.id=e.object_id
            WHERE e.user_id=? AND e.valid_from<=? AND (e.valid_until IS NULL OR e.valid_until>?) ORDER BY e.valid_from DESC''', (user,as_of,as_of))
        result = []
        for edge in edges:
            evidence = {r['note_id'] for r in self.db.rows('SELECT note_id FROM memory_l2_evidence WHERE edge_id=?', (edge['id'],))}
            if evidence and evidence.issubset(eligible): result.append({**edge, 'note_ids': sorted(evidence)})
        return result

    def profile(self, user, domain=None, *, include_spending=True):
        profile=self.personal_profile(user,domain)
        if not include_spending:return profile
        from .summaries import spending_summary
        with self.db.connect() as c:summary=spending_summary(c,user)
        if summary:
            eligible={n['id'] for n in self.notes(user)}
            ids=summary['note_ids']
            if set(ids).issubset(eligible):
                return {'text':'\n'.join(t for t in (profile['text'],summary['text']) if t),'note_ids':list(dict.fromkeys(profile['note_ids']+ids))}
        return profile

    def personal_profile(self, user, domain=None):
        domain=domain or 'global'
        self.store.reconcile(user)
        with self.db.connect() as c:
            # Older clients can still save the canonical profile; build access paths
            # lazily if no partition exists. Never rewrite its validated content.
            if not c.execute("SELECT 1 FROM memory_l3_summaries WHERE user_id=? AND summary_type='profile'",(user,)).fetchone():
                from .storage import publish_summaries
                publish_summaries(c,user)
        summary=self.db.one("SELECT s.* FROM memory_l3_summaries s JOIN users u ON u.id=s.user_id WHERE s.user_id=? AND s.domain IN (?, 'global') AND s.summary_type='profile' AND s.status='active' AND s.memory_version=u.memory_version AND (s.valid_until IS NULL OR s.valid_until>?) ORDER BY s.domain=? DESC LIMIT 1",(user,domain,time.time(),domain))
        if summary:
            ids=json.loads(summary['note_ids'])
            eligible={n['id'] for n in self.evidence_notes(user,ids)}
            valid=set(ids).issubset(eligible)
            from .diagnostics import record
            record('profile_evidence',{'domain':summary['domain'],'cited_note_ids':ids,
                'excluded_note_ids':sorted(set(ids)-eligible),'status':'eligible' if valid else 'unsupported'})
            if valid:return {'text':summary['text'],'note_ids':ids}
        return {'text':'', 'note_ids':[]}

    def inspect(self, user, **options):
        from ..memory_inspector import memory_state
        self.owner(user)
        return {**memory_state(self.db, user, **options),'storage':self.design.status(user)}


class BigtableRepository:
    """Explicit opt-in record adapter for migration/export; never silently becomes primary.

    Family `memory`, qualifier `json`. Tenant/layer/key are encoded independently,
    preventing prefix collisions. SDK client injection keeps tests independent of GCP.
    Configure IAM/application-default credentials outside Aster. No create-table calls.
    """
    layers = frozenset({'l0','l1','l2_entities','l2_edges','l3','embeddings','ontology','registry'})

    def __init__(self, project=None, instance=None, table=None, client=None):
        if client is None:
            from google.cloud import bigtable
            client = bigtable.Client(project=project, admin=False)
        self.table = client.instance(instance).table(table)

    @staticmethod
    def segment(value):
        return base64.urlsafe_b64encode(value.encode()).rstrip(b'=')

    def key(self, user, layer, key):
        if not user or layer not in self.layers or not key: raise ValueError('Invalid memory record identity')
        return b'|'.join((self.segment(user), layer.encode(), self.segment(key)))

    def put(self, user, layer, key, value):
        row = self.table.direct_row(self.key(user, layer, key))
        row.set_cell('memory', b'json', json.dumps(value, ensure_ascii=False, allow_nan=False).encode())
        row.commit()

    def get(self, user, layer, key):
        row = self.table.read_row(self.key(user, layer, key))
        if row is None: return None
        return json.loads(row.cells['memory'][b'json'][0].value)

    def delete(self, user, layer, key):
        row = self.table.direct_row(self.key(user, layer, key)); row.delete(); row.commit()

    def put_snapshot(self, user, snapshot):
        """Publish an immutable version then a pointer; failed batches never replace current.

        This staging/export contract is not a live primary backend. Old generations
        are retained for recovery; production retention/deletion must be configured
        before exporting real users or promoting this adapter to primary storage.
        """
        import hashlib
        payload=json.dumps(snapshot,sort_keys=True,ensure_ascii=False,allow_nan=False)
        generation=hashlib.sha256(payload.encode()).hexdigest()
        self.put(user,'registry','snapshot:'+generation,snapshot)
        self.put(user,'registry','current',{'generation':generation})
        return generation

    def get_snapshot(self,user):
        pointer=self.get(user,'registry','current')
        return self.get(user,'registry','snapshot:'+pointer['generation']) if pointer else None

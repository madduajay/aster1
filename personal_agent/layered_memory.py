"""SQLite memory layers with source ownership, lineage and versioned ontology."""
import hashlib
import json
import math
import re
import struct
import time
from typing import Literal
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel,Field,ConfigDict

from . import config


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


INITIAL_ONTOLOGY={
    'entities':{name:{'description':description,'properties':{}} for name,description in {
        'Person':'A person, including the owning user.','Hotel':'A hotel property.',
        'HotelBrand':'A hotel brand.','Restaurant':'A restaurant.','City':'A city.',
        'Trip':'A scoped travel plan.','Reservation':'A reservation, whose operational status remains external.',
        'Preference':'An explicitly stated preference.','Goal':'A user-stated goal.'}.items()},
    'relationships':{
        'prefers':{'subjects':['Person'],'objects':['Hotel','HotelBrand','Restaurant','City','Preference']},
        'located_in':{'subjects':['Hotel','Restaurant'],'objects':['City']},
        'destination':{'subjects':['Trip'],'objects':['City']},
        'reservation_at':{'subjects':['Reservation'],'objects':['Hotel','Restaurant']},
        'has_goal':{'subjects':['Person'],'objects':['Goal']},
        'plans':{'subjects':['Person'],'objects':['Trip']}}}


class NoteProposal(BaseModel):
    model_config=ConfigDict(extra='forbid')
    text:str=Field(min_length=3,max_length=600)
    source_message:int
    source_episode:int|None=None
    evidence:str=Field(min_length=3,max_length=1000)
    kind:str=Field(pattern=r'^(profile|preference|event|plan)$')
    memory_key:str=Field(pattern=r'^[a-z][a-z0-9_.-]{2,119}$')
    durable:bool=False
    confidence:float=Field(ge=0,le=1)
    durability_reason:str=Field(default='',max_length=400)
    subject:Literal['user','other','unknown']='unknown'
    sensitivity:Literal['ordinary','sensitive','unknown']='unknown'


class EntityProposal(BaseModel):
    model_config=ConfigDict(extra='forbid')
    entity_type:str=Field(min_length=1,max_length=60)
    label:str=Field(min_length=1,max_length=160)
    properties:dict=Field(default_factory=dict,max_length=20)


class EdgeProposal(BaseModel):
    model_config=ConfigDict(extra='forbid')
    subject:EntityProposal
    relationship:str=Field(min_length=1,max_length=80)
    object:EntityProposal
    note_ids:list[str]=Field(min_length=1,max_length=12)
    confidence:float=Field(ge=0,le=1)


class OntologyChange(BaseModel):
    model_config=ConfigDict(extra='forbid')
    entity_types:dict[str,str]=Field(default_factory=dict)
    relationships:dict[str,dict]=Field(default_factory=dict)
    properties:dict[str,dict[str,str]]=Field(default_factory=dict)
    parents:dict[str,str]=Field(default_factory=dict)
    note_ids:list[str]=Field(min_length=2,max_length=20)


class ProfileInsight(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['explicit_fact','observed_pattern']
    text:str=Field(min_length=8,max_length=400)
    confidence:float=Field(ge=0.7,le=1)
    note_ids:list[str]=Field(min_length=1,max_length=20)
    edge_ids:list[str]=Field(default_factory=list,max_length=12)


class MemoryStore:
    def __init__(self,db):self.db=db

    @staticmethod
    def migrate(db):
        with db.connect() as c:
            c.executescript(Path(__file__).with_name('memory_schema.sql').read_text())
            if c.execute('SELECT 1 FROM memory_migrations WHERE version=1').fetchone():return
            c.execute('BEGIN IMMEDIATE')
            c.execute('INSERT OR IGNORE INTO ontology_versions VALUES(1,NULL,?,?,NULL)',(json.dumps(INITIAL_ONTOLOGY),time.time()))
            # Historical raw material is preserved as references. It is never
            # silently re-extracted under a new automatic-retention policy.
            for row in c.execute('SELECT m.id,s.user_id,m.session_id,m.role,m.created FROM messages m JOIN sessions s ON s.id=m.session_id').fetchall():
                c.execute("INSERT OR IGNORE INTO memory_l0(user_id,session_id,kind,source_id,agent,payload,eligible,created) VALUES(?,?,'message',?,'aster',?,0,?)",
                    (row['user_id'],row['session_id'],row['id'],json.dumps({'role':row['role'],'historical_reference':True}),row['created']))
            c.execute('INSERT INTO memory_migrations VALUES(1,?)',(time.time(),))

    def user(self,user):
        row=self.db.one('SELECT id,memory_version,memory_opt_in_after FROM users WHERE id=?',(user,))
        if not row:raise LookupError('Memory owner not found')
        return row

    def ontology(self):
        row=self.db.one('SELECT * FROM ontology_versions ORDER BY id DESC LIMIT 1')
        return {'version':row['id'],**json.loads(row['schema_json'])}

    def ingest_message(self,user,session,message):
        """Capture this accepted owned message before model execution; outbox is recovery."""
        from .memory import SECRET
        self.db.owned_session(user,session)
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            source=c.execute('SELECT * FROM messages WHERE id=? AND session_id=?',(message,session)).fetchone()
            if not source:raise LookupError('Message not found')
            text=source['content']
            payload=json.dumps({'role':source['role'],'text':'[private detail omitted]' if SECRET.search(text) else text[:16000]})
            c.execute("INSERT OR IGNORE INTO memory_l0(user_id,session_id,kind,source_id,agent,payload,created) VALUES(?,?,'message',?,'aster',?,?)",
                (user,session,message,payload,source['created']))
            c.execute("DELETE FROM memory_outbox WHERE kind='message' AND source_id=?",(message,))
            return c.execute("SELECT id FROM memory_l0 WHERE kind='message' AND source_id=?",(message,)).fetchone()[0]

    def drain(self,limit=500):
        from .memory import SECRET
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            for row in c.execute('SELECT * FROM memory_outbox ORDER BY source_id LIMIT ?',(limit,)).fetchall():
                if row['kind']=='message':
                    source=c.execute('SELECT m.*,s.user_id FROM messages m JOIN sessions s ON s.id=m.session_id WHERE m.id=?',(row['source_id'],)).fetchone()
                    if source:
                        text=source['content']
                        payload={'role':source['role'],'text':'[private detail omitted]' if SECRET.search(text) else text[:16000]}
                        c.execute("INSERT OR IGNORE INTO memory_l0(user_id,session_id,kind,source_id,agent,payload,created) VALUES(?,?,'message',?,'aster',?,?)",
                            (source['user_id'],source['session_id'],source['id'],json.dumps(payload),source['created']))
                else:
                    source=c.execute('SELECT e.*,r.user_id,r.session_id,r.created run_created FROM events e JOIN runs r ON r.id=e.run_id WHERE e.id=?',(row['source_id'],)).fetchone()
                    if source:
                        # Operational traces remain in their owning tables; do
                        # not duplicate account values, form input or secrets.
                        payload={'event_kind':source['kind'],'run_id':source['run_id'],'trace_reference':source['id']}
                        marker=c.execute("SELECT payload FROM events WHERE run_id=? AND kind='request_message' ORDER BY id LIMIT 1",(source['run_id'],)).fetchone()
                        root=json.loads(marker[0]).get('message_id') if marker else None
                        if root is None:
                            found=c.execute("SELECT id FROM messages WHERE session_id=? AND role='user' AND created<=? ORDER BY id DESC LIMIT 1",(source['session_id'],source['run_created'])).fetchone()
                            root=found[0] if found else None
                        payload['source_message']=root
                        event=json.loads(source['payload'])
                        if source['kind']=='availability_result':
                            payload['summary']=json.dumps([{
                                'domain':r.get('domain'),'status':r.get('status'),'available':r.get('available'),
                                'criteria':{k:v for k,v in r.get('criteria',{}).items() if k in {'venue','hotel','location','destination','origin','date','check_in','check_out','departure_date','return_date','party_size','guests','rooms','cabin'}}}
                                for r in event.get('results',[])][:30])
                        elif source['kind']=='browser_result':payload['summary']=json.dumps(event)
                        else:payload['summary']=source['kind']+' recorded; inspect authoritative application state for current values.'
                        if SECRET.search(payload['summary']):payload['summary']='[private detail omitted]'
                        c.execute("INSERT OR IGNORE INTO memory_l0(user_id,session_id,kind,source_id,agent,payload,created) VALUES(?,?,'event',?,'aster',?,?)",
                            (source['user_id'],source['session_id'],source['id'],json.dumps(payload),time.time()))
                c.execute('DELETE FROM memory_outbox WHERE kind=? AND source_id=?',(row['kind'],row['source_id']))

    def reconcile(self,user):
        self.user(user)
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('''DELETE FROM memory_l1 WHERE user_id=? AND (
                source_message IS NOT NULL AND NOT EXISTS(SELECT 1 FROM messages m JOIN sessions s ON s.id=m.session_id
                    WHERE m.id=memory_l1.source_message AND s.user_id=memory_l1.user_id AND m.role='user'
                    AND m.id>s.context_floor AND m.id NOT IN (SELECT message_id FROM context_exclusions))
                OR source_message IS NULL AND NOT EXISTS(SELECT 1 FROM memory_transaction_sources t WHERE t.note_id=memory_l1.id AND t.user_id=memory_l1.user_id)
                OR source_fact IS NOT NULL AND NOT EXISTS(SELECT 1 FROM facts f WHERE f.id=source_fact AND f.status='active'
                    AND f.user_id=memory_l1.user_id AND f.source_message=memory_l1.source_message AND f.text=memory_l1.text))''',(user,))
            c.execute('''DELETE FROM memory_note_inbox WHERE user_id=? AND NOT EXISTS(
                SELECT 1 FROM messages m JOIN sessions s ON s.id=m.session_id JOIN users u ON u.id=s.user_id
                WHERE m.id=memory_note_inbox.source_message AND s.user_id=memory_note_inbox.user_id
                AND m.id>s.context_floor AND m.id>u.memory_opt_in_after
                AND m.id NOT IN (SELECT message_id FROM context_exclusions))''',(user,))
            # Deleting a note removes its evidence links. Remove unsupported
            # assertions and any derived profile that referenced deleted notes.
            c.execute('DELETE FROM memory_l2_edges WHERE user_id=? AND NOT EXISTS(SELECT 1 FROM memory_l2_evidence WHERE edge_id=memory_l2_edges.id)',(user,))
            row=c.execute('SELECT * FROM memory_l3 WHERE user_id=?',(user,)).fetchone()
            if row:
                known={r[0] for r in c.execute('''SELECT n.id FROM memory_l1 n JOIN messages m ON m.id=n.source_message
                    JOIN sessions s ON s.id=m.session_id JOIN users u ON u.id=n.user_id WHERE n.user_id=? AND n.status='active'
                    AND s.user_id=n.user_id AND m.role='user' AND m.id>s.context_floor AND m.id>u.memory_opt_in_after
                    AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(user,))}
                version=c.execute('SELECT memory_version FROM users WHERE id=?',(user,)).fetchone()[0]
                expired=c.execute('SELECT 1 FROM memory_l3_insights WHERE user_id=? AND expires IS NOT NULL AND expires<=? LIMIT 1',(user,time.time())).fetchone()
                if expired or row['memory_version']!=version or not set(json.loads(row['note_ids'])).issubset(known):
                    c.execute('DELETE FROM memory_l3 WHERE user_id=?',(user,))

    def sync_facts(self,user):
        from .memory import safe_fact
        self.reconcile(user)
        with self.db.connect() as c:
            for f in c.execute('''SELECT f.*,m.content,m.session_id,s.context_floor FROM facts f
                JOIN messages m ON m.id=f.source_message JOIN sessions s ON s.id=m.session_id
                WHERE f.user_id=? AND s.user_id=? AND f.status='active' AND m.role='user'
                AND m.id>s.context_floor AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(user,user)).fetchall():
                if not safe_fact(f['text']) or not f['evidence'] or f['evidence'].casefold() not in f['content'].casefold():continue
                c.execute('''INSERT INTO memory_l1 VALUES(?,?,NULL,?,?,?,?,?,?,1,'active',?,?,NULL)
                    ON CONFLICT(id) DO UPDATE SET source_message=excluded.source_message,evidence=excluded.evidence,updated=excluded.updated''',
                    ('fact:'+str(f['id']),user,'profile' if f['memory_key'].startswith('profile.') else 'preference',f['text'],f['memory_key'],f['source_message'],f['evidence'],f['id'],f['created'],f['updated']))

    def notes(self,user,session=None,limit=100):
        self.sync_facts(user)
        if session:self.db.owned_session(user,session)
        return self.db.rows("SELECT * FROM memory_l1 WHERE user_id=? AND status='active' AND (session_id IS NULL OR session_id=?) ORDER BY updated DESC,id LIMIT ?",(user,session,limit))

    def review_notes(self,user,limit=100):
        self.sync_facts(user)
        return self.db.rows("SELECT * FROM memory_l1 WHERE user_id=? AND status='active' ORDER BY updated DESC,id LIMIT ?",(user,limit))

    def durable_notes(self,user,limit=100):
        self.sync_facts(user)
        return self.db.rows("SELECT * FROM memory_l1 WHERE user_id=? AND status='active' AND session_id IS NULL ORDER BY updated DESC,id LIMIT ?",(user,limit))

    def profile_evidence(self,user,limit=180):
        """Bounded cross-chat sample, retaining durable and graph-backed evidence."""
        from collections import defaultdict,deque
        from .memory import SECRET,NO_SAVE,HYPOTHETICAL
        self.sync_facts(user)
        candidates=self.db.rows('''SELECT n.*,m.created source_created,m.session_id source_session,m.content source_text
            FROM memory_l1 n JOIN messages m ON m.id=n.source_message JOIN sessions s ON s.id=m.session_id
            JOIN users u ON u.id=n.user_id WHERE n.user_id=? AND n.status='active' AND n.kind!='event'
            AND s.user_id=n.user_id AND m.role='user' AND m.id>s.context_floor AND m.id>u.memory_opt_in_after
            AND m.id NOT IN (SELECT message_id FROM context_exclusions)
            AND (n.session_id IS NULL OR m.created>?) ORDER BY m.created DESC,n.id''',(user,time.time()-90*86400))
        candidates=[n for n in candidates if len(n['evidence'].strip())>=3 and not any(p.search(n['source_text']) for p in (SECRET,NO_SAVE,HYPOTHETICAL))
            and n['evidence'].casefold() in n['source_text'].casefold()]
        edges=self.db.rows('''SELECT g.id,s.label subject,g.relationship,o.label object,g.confidence
            FROM memory_l2_edges g JOIN memory_l2_entities s ON s.id=g.subject_id
            JOIN memory_l2_entities o ON o.id=g.object_id WHERE g.user_id=? AND g.valid_until IS NULL
            ORDER BY g.valid_from DESC LIMIT 100''',(user,))
        for edge in edges:edge['note_ids']=[r['note_id'] for r in self.db.rows('SELECT note_id FROM memory_l2_evidence WHERE edge_id=?',(edge['id'],))]
        linked={nid for e in edges for nid in e['note_ids']};chosen={}
        for n in candidates:
            if n['session_id'] is None and len(chosen)<limit:chosen[n['id']]=n
        for n in candidates:
            if n['id'] in linked and len(chosen)<min(limit,60):chosen[n['id']]=n
        groups=defaultdict(deque)
        for n in candidates:
            if n['id'] not in chosen:groups[(n['source_session'],n['memory_key'])].append(n)
        while groups and len(chosen)<limit:
            for key in list(groups):
                n=groups[key].popleft();chosen[n['id']]=n
                if not groups[key]:del groups[key]
                if len(chosen)>=limit:break
        fields=('id','text','kind','memory_key','session_id','source_message','evidence','source_created','source_session','confidence')
        recurring=defaultdict(list)
        for n in chosen.values():
            if n['session_id'] is not None:recurring[n['memory_key']].append(n)
        recurring_groups=[]
        for key,notes in recurring.items():
            messages=len({n['source_message'] for n in notes});chats=len({n['source_session'] for n in notes})
            if messages>=3 and chats>=2:recurring_groups.append({'key':key,'message_count':messages,'chat_count':chats,'note_ids':[n['id'] for n in notes]})
        recurring_groups.sort(key=lambda g:(g['chat_count'],g['message_count']),reverse=True)
        return {'notes':[{**{k:n[k] for k in fields},'allowed_insight_kind':'explicit_fact' if n['session_id'] is None else 'observed_pattern_only'} for n in chosen.values()],
            'graph':[e for e in edges if e['note_ids'] and set(e['note_ids']).issubset(chosen)],
            'recurring_groups':recurring_groups[:12],
            'eligible_notes':len(candidates),'selected_notes':len(chosen),'pattern_window_days':90}

    def episodes(self,user,after=0,limit=12):
        self.user(user);self.drain()
        return self.db.rows('''SELECT e.* FROM memory_l0 e LEFT JOIN sessions s ON s.id=e.session_id JOIN users u ON u.id=e.user_id
            WHERE e.user_id=? AND e.eligible=1 AND e.id>?
            AND NOT EXISTS(SELECT 1 FROM memory_episode_reviews v JOIN memory_dream_runs d ON d.id=v.run_id
                WHERE v.episode_id=e.id AND v.user_id=e.user_id AND v.source_payload=e.payload AND d.state!='failed') AND (
                e.kind='external' AND EXISTS(SELECT 1 FROM memory_activity_sources a WHERE a.id=e.source_id AND a.user_id=e.user_id)
                OR e.kind='message' AND e.source_id>s.context_floor AND e.source_id>u.memory_opt_in_after
                    AND e.source_id NOT IN (SELECT message_id FROM context_exclusions)
                OR e.kind='event' AND json_extract(e.payload,'$.source_message')>s.context_floor
                    AND json_extract(e.payload,'$.source_message')>u.memory_opt_in_after
                    AND json_extract(e.payload,'$.source_message') NOT IN (SELECT message_id FROM context_exclusions)) ORDER BY e.id LIMIT ?''',(user,after,limit))

    def snapshot(self,user,stage,job_id,episode_ids=None,note_ids=None):
        self.sync_facts(user);self.drain()
        owner=self.user(user)
        last=self.db.one("SELECT COALESCE(MAX(m.id),0) n FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.user_id=?",(user,))['n']
        cursor=self.db.one("SELECT COALESCE(MAX(source_watermark),0) n FROM memory_dream_runs WHERE user_id=? AND stage='D1' AND state='completed'",(user,))['n']
        # Old completed runs without per-source reviews do not consume evidence.
        # Explicit batches may occur beyond an older backlog. Start at their
        # own range, while retaining the same eligibility/ownership filters.
        episodes=self.episodes(user,after=min(episode_ids)-1,limit=max(episode_ids)-min(episode_ids)+1) if stage=='D1' and episode_ids else self.episodes(user,limit=12) if stage=='D1' else []
        if episode_ids is not None:
            requested=set(episode_ids);episodes=[e for e in episodes if e['id'] in requested]
            if stage!='D1' or len(requested)>12 or {e['id'] for e in episodes}!=requested:
                raise ValueError('Backfill batch must contain at most twelve owned, eligible, unreviewed sources')
        notes=self.consolidation_notes(user,limit=1000 if note_ids is not None else 12)
        if note_ids is not None:
            requested=set(note_ids);notes=[n for n in notes if n['id'] in requested]
            if stage!='D2' or len(requested)>12 or {n['id'] for n in notes}!=requested:
                raise ValueError('Graph batch must contain at most twelve owned, active, unreviewed notes')
        watermark=max([cursor]+[e['id'] for e in episodes])
        with self.db.connect() as c:
            c.execute("INSERT OR IGNORE INTO memory_dream_runs VALUES(?,?,?,'running',?,?,?,?,NULL,NULL,0)",
                (job_id,user,stage,owner['memory_version'],watermark,last,time.time()))
        run=self.db.one('SELECT * FROM memory_dream_runs WHERE id=?',(job_id,))
        if run['user_id']!=user or run['stage']!=stage:raise ValueError('Dream ownership mismatch')
        with self.db.connect() as c:
            frontiers=[r[0] for episode in episodes for r in c.execute('SELECT ingest_sequence FROM memory_l0_records WHERE episode_id=? AND user_id=?',(episode['id'],user))]
            if frontiers:c.execute('UPDATE memory_dreaming_execution SET from_sequence=?,to_sequence=? WHERE run_id=?',(min(frontiers),max(frontiers),job_id))
        return {'run':run,'episodes':episodes,'notes':notes,'ontology':self.ontology()}

    def prepare_backfill(self,user):
        """Hydrate original user evidence; never undo consent floors or exclusions."""
        from .memory import SECRET
        self.user(user);changed=0
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            for r in c.execute('''SELECT e.id,m.content FROM memory_l0 e JOIN messages m ON m.id=e.source_id
                JOIN sessions s ON s.id=m.session_id JOIN users u ON u.id=e.user_id
                WHERE e.user_id=? AND e.kind='message' AND e.eligible=0 AND m.role='user'
                AND s.user_id=e.user_id AND m.id>s.context_floor AND m.id>u.memory_opt_in_after
                AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(user,)).fetchall():
                text='[private detail omitted]' if SECRET.search(r['content']) else r['content'][:16000]
                c.execute('UPDATE memory_l0 SET payload=?,eligible=1 WHERE id=?',(json.dumps({'role':'user','text':text,'backfilled':True}),r['id']));changed+=1
        return changed

    def review_episode(self,user,run,episode_id,note_ids=(),category='',reason=''):
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self.guard(c,user,run)
            episode=c.execute('SELECT * FROM memory_l0 WHERE id=? AND user_id=?',(episode_id,user)).fetchone()
            if not episode:raise ValueError('Unknown or foreign episode')
            previous=c.execute('SELECT note_ids FROM memory_episode_reviews WHERE episode_id=?',(episode_id,)).fetchone()
            ids=set(note_ids)|set(json.loads(previous['note_ids']) if previous else [])
            c.execute('INSERT INTO memory_episode_reviews VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(episode_id) DO UPDATE SET run_id=excluded.run_id,outcome=excluded.outcome,category=excluded.category,reason=excluded.reason,note_ids=excluded.note_ids,source_payload=excluded.source_payload,created=excluded.created',
                (episode_id,user,run,'extracted' if ids else 'skipped',category,reason,json.dumps(sorted(ids)),episode['payload'],time.time()))

    def consolidation_notes(self,user,limit=12):
        self.sync_facts(user);version=self.ontology()['version']
        return self.db.rows('''SELECT n.* FROM memory_l1 n WHERE n.user_id=? AND n.status='active' AND n.source_message IS NOT NULL
            AND NOT EXISTS(SELECT 1 FROM memory_graph_reviews v WHERE v.note_id=n.id AND v.user_id=n.user_id
                AND v.source_text=n.text AND v.ontology_version=? AND (v.outcome='skipped' OR EXISTS(
                    SELECT 1 FROM memory_l2_evidence e JOIN memory_l2_edges g ON g.id=e.edge_id
                    WHERE e.note_id=n.id AND g.user_id=n.user_id AND g.valid_until IS NULL)))
            ORDER BY n.updated,n.id LIMIT ?''',(user,version,limit))

    def review_graph_note(self,user,run,note_id,outcome,reason):
        note=self.active_notes(user,[note_id])[0]
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self.guard(c,user,run)
            c.execute('INSERT OR REPLACE INTO memory_graph_reviews VALUES(?,?,?,?,?,?,?,?)',
                (note_id,run,user,outcome,reason,note['text'],self.ontology()['version'],time.time()))

    def guard(self,c,user,run):
        from .knowledge.storage import StorageDesign
        StorageDesign.guard(c,user,run)
        job=c.execute('SELECT * FROM memory_dream_runs WHERE id=? AND user_id=?',(run,user)).fetchone()
        owner=c.execute('SELECT memory_version FROM users WHERE id=?',(user,)).fetchone()
        last=c.execute('SELECT COALESCE(MAX(m.id),0) FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.user_id=?',(user,)).fetchone()[0]
        if not job or job['state']!='running' or owner[0]!=job['memory_version'] or last!=job['message_watermark'] and not c.execute('SELECT 1 FROM memory_dreaming_execution WHERE run_id=? AND fencing_token IS NOT NULL',(run,)).fetchone():
            raise ValueError('Memory changed or user became active; restart from fresh evidence')

    def save_note(self,user,run,proposal):
        from .memory import Fact,retention_origin,SECRET
        p=NoteProposal.model_validate(proposal)
        job=self.db.one('SELECT * FROM memory_dream_runs WHERE id=? AND user_id=?',(run,user))
        source=self.db.one('''SELECT m.*,s.user_id,s.context_floor FROM messages m JOIN sessions s ON s.id=m.session_id
            WHERE m.id=? AND s.user_id=? AND m.role='user' AND m.id>s.context_floor
            AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(p.source_message,user))
        event_episode=self.db.one("SELECT * FROM memory_l0 WHERE id=? AND user_id=? AND kind='event'",(p.source_episode,user)) if p.source_episode else None
        event_payload=json.loads(event_episode['payload']) if event_episode else {}
        event_note=bool(event_episode and event_payload.get('source_message')==p.source_message and p.kind=='event' and not p.durable)
        evidence_text=event_payload.get('summary','') if event_note else source['content'] if source else ''
        if not source or p.evidence.casefold() not in evidence_text.casefold() or SECRET.search(p.text) or SECRET.search(evidence_text) or p.sensitivity!='ordinary':raise ValueError('A visible ordinary non-secret source is required; evidence must be a verbatim substring of source text, without added attribution or quotes')
        owner=self.user(user)
        if source['id']<=owner['memory_opt_in_after']:raise ValueError('Source predates memory consent boundary')
        # D1 can extract only the bounded new batch, not all historical chats.
        episode=event_episode if event_note else self.db.one("SELECT * FROM memory_l0 WHERE user_id=? AND kind='message' AND source_id=? AND eligible=1 AND id<=?",(user,source['id'],job['source_watermark']))
        if not episode or episode['id']>job['source_watermark'] or not episode['eligible']:raise ValueError('Source is not an eligible captured experience')
        fid=None
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self.guard(c,user,run)
            if p.durable:
                if p.kind not in {'profile','preference'}:raise ValueError('Events and plans remain session scoped')
                f=Fact(text=p.text,source_message=p.source_message,importance=5,memory_key=p.memory_key,evidence=p.evidence,
                    kind=p.kind,retention='stable_user_fact',subject=p.subject,sensitivity=p.sensitivity,confidence=p.confidence,
                    durability_reason=p.durability_reason)
                origin=retention_origin(f,source)
                if not origin:raise ValueError('Only unambiguous lasting self-declarations qualify as durable memory')
                fid,_=self.db.put_fact(user,p.text,p.source_message,p.memory_key,evidence=p.evidence,origin=origin,conn=c)
                c.execute('UPDATE memory_dream_runs SET memory_version=(SELECT memory_version FROM users WHERE id=?) WHERE id=?',(user,run))
            note_id='fact:'+str(fid) if fid else 'note:'+digest([user,source['id'],p.kind,p.text])
            inserted=c.execute("INSERT OR IGNORE INTO memory_l1 VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?,?)",
                (note_id,user,None if p.durable else source['session_id'],p.kind,p.text,p.memory_key,p.source_message,p.evidence,fid,p.confidence,time.time(),time.time(),event_episode['source_id'] if event_note else None)).rowcount
            c.execute('INSERT OR IGNORE INTO memory_l1_sources VALUES(?,?)',(note_id,episode['id']))
            if inserted:c.execute('UPDATE memory_l1_metadata SET dreaming_run_id=? WHERE note_id=?',(run,note_id))
        return note_id

    def active_notes(self,user,ids,durable=False):
        self.reconcile(user)
        notes=self.db.rows("SELECT * FROM memory_l1 WHERE user_id=? AND status='active'",(user,))
        found=[n for n in notes if n['id'] in ids and (not durable or n['session_id'] is None)]
        if not ids or len({n['id'] for n in found})!=len(set(ids)):raise ValueError('Unknown, excluded, scoped or foreign memory evidence')
        return found

    def save_edge(self,user,run,proposal):
        p=EdgeProposal.model_validate(proposal);notes=self.active_notes(user,p.note_ids)
        ontology=self.ontology();relation=ontology['relationships'].get(p.relationship)
        def ancestors(kind):
            result=[]
            while kind and kind not in result:
                result.append(kind);kind=ontology['entities'].get(kind,{}).get('parent')
            return result
        if not relation or not set(ancestors(p.subject.entity_type))&set(relation['subjects']) or not set(ancestors(p.object.entity_type))&set(relation['objects']):raise ValueError('Relationship violates ontology')
        text=' '.join(n['text']+' '+n['evidence'] for n in notes).casefold()
        session_ids={n['session_id'] for n in notes}
        if len(session_ids-{None})>1:raise ValueError('Do not merge independent session plans')
        for entity in (p.subject,p.object):
            if entity.entity_type not in ontology['entities']:raise ValueError('Unknown entity type')
            if not (entity.entity_type=='Person' and entity.label=='User') and entity.label.casefold() not in text:raise ValueError('Entity label is absent from source evidence')
            allowed={}
            for kind in reversed(ancestors(entity.entity_type)):allowed.update(ontology['entities'][kind]['properties'])
            for key,value in entity.properties.items():
                kind=allowed.get(key)
                valid=kind=='string' and isinstance(value,str) or kind=='number' and type(value) in {int,float} and math.isfinite(value) or kind=='boolean' and type(value) is bool
                if kind=='date':
                    try:datetime.strptime(value,'%Y-%m-%d');valid=True
                    except (ValueError,TypeError):valid=False
                if not valid or str(value).casefold() not in text:raise ValueError('Entity property is not typed and grounded')
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self.guard(c,user,run)
            ids=[]
            for e in (p.subject,p.object):
                eid=digest([user,e.entity_type,e.label.casefold()]);ids.append(eid)
                inserted=c.execute('INSERT OR IGNORE INTO memory_l2_entities VALUES(?,?,?,?,?,?)',(eid,user,e.entity_type,e.label,json.dumps(e.properties),ontology['version'])).rowcount
                if inserted:c.execute('UPDATE memory_dreaming_execution SET nodes_created=nodes_created+1 WHERE run_id=?',(run,))
            eid=digest([user,*ids,p.relationship,sorted(s for s in session_ids if s)])
            properties=json.dumps({'session_id':next(iter(session_ids-{None}),None)})
            valid_from=max(n['updated'] for n in notes)
            if relation.get('cardinality')=='one':
                prior=c.execute('SELECT valid_from FROM memory_l2_edges WHERE user_id=? AND subject_id=? AND relationship=? AND properties=? AND valid_until IS NULL',(user,ids[0],p.relationship,properties)).fetchall()
                if any(r['valid_from']>valid_from for r in prior):raise ValueError('An older assertion cannot overwrite a newer relationship')
                c.execute('UPDATE memory_l2_edges SET valid_until=? WHERE user_id=? AND subject_id=? AND relationship=? AND properties=? AND object_id!=? AND valid_until IS NULL',(valid_from,user,ids[0],p.relationship,properties,ids[1]))
            inserted=c.execute('INSERT OR IGNORE INTO memory_l2_edges VALUES(?,?,?,?,?,?,?,?,?,?)',
                (eid,user,ids[0],p.relationship,ids[1],properties,p.confidence,valid_from,None,ontology['version'])).rowcount
            if inserted:c.execute('UPDATE memory_dreaming_execution SET edges_created=edges_created+1 WHERE run_id=?',(run,))
            c.executemany('INSERT OR IGNORE INTO memory_l2_evidence VALUES(?,?)',[(eid,n) for n in set(p.note_ids)])
        return eid

    def save_profile(self,user,run,summary,note_ids,insights=()):
        from .memory import safe_fact
        validated=[]
        if insights:
            if len(insights)>12:raise ValueError('Keep at most twelve distinct profile insights')
            insights=[ProfileInsight.model_validate(i) for i in insights]
            if len({(i.kind,i.text) for i in insights})!=len(insights):raise ValueError('Duplicate profile insight')
            if set(note_ids)!={nid for i in insights for nid in i.note_ids}:raise ValueError('Profile citations must exactly match its insights')
            eligible={n['id']:n for n in self.profile_evidence(user,limit=10000)['notes']}
            for i in insights:
                if not set(i.note_ids).issubset(eligible):raise ValueError('Profile evidence is excluded, expired, sensitive or foreign')
                notes=[eligible[nid] for nid in set(i.note_ids)]
                if not safe_fact(i.text):raise ValueError('Invalid insight text')
                if i.kind=='explicit_fact':
                    if any(n['session_id'] is not None for n in notes):raise ValueError('Explicit profile facts require durable notes')
                    expires=None
                else:
                    if len({n['source_message'] for n in notes})<3 or len({n['source_session'] for n in notes})<2:
                        raise ValueError('Observed patterns require three independent user messages across two chats')
                    if i.confidence>0.9 or not i.text.startswith('Observed: '):raise ValueError('Patterns need an Observed: label and confidence at most 0.9')
                    expires=max(n['source_created'] for n in notes)+90*86400
                    if expires<=time.time():raise ValueError('Observed pattern has expired')
                for eid in i.edge_ids:
                    edge=self.db.one('SELECT id FROM memory_l2_edges WHERE id=? AND user_id=? AND valid_until IS NULL',(eid,user))
                    evidence={r['note_id'] for r in self.db.rows('SELECT note_id FROM memory_l2_evidence WHERE edge_id=?',(eid,))}
                    if not edge or not evidence or not evidence.issubset(i.note_ids):raise ValueError('Graph citation must be active, owned and backed by the cited notes')
                validated.append((i,min(n['source_created'] for n in notes),max(n['source_created'] for n in notes),expires))
            summary='\n'.join(i.text for i in insights)
        else:self.active_notes(user,note_ids,durable=True)
        if not safe_fact(summary) or len(summary)>3000:raise ValueError('Invalid profile')
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self.guard(c,user,run)
            version=c.execute('SELECT memory_version FROM users WHERE id=?',(user,)).fetchone()[0]
            c.execute('INSERT INTO memory_l3 VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET summary=excluded.summary,note_ids=excluded.note_ids,memory_version=excluded.memory_version,ontology_version=excluded.ontology_version,updated=excluded.updated',
                (user,summary,json.dumps(sorted(set(note_ids))),version,self.ontology()['version'],time.time()))
            c.execute('DELETE FROM memory_l3_insights WHERE user_id=?',(user,))
            for i,first,last,expires in validated:
                c.execute('INSERT INTO memory_l3_insights VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (digest([user,i.kind,i.text]),user,i.kind,i.text,i.confidence,json.dumps(sorted(set(i.note_ids))),json.dumps(sorted(set(i.edge_ids))),first,last,expires))

            from .knowledge.storage import publish_summaries
            publish_summaries(c,user,run)

    def evolve(self,user,run,proposal,activate=True):
        p=OntologyChange.model_validate(proposal);notes=self.active_notes(user,p.note_ids)
        if len({n['source_message'] for n in notes})<2:raise ValueError('Ontology evolution needs independent supporting experiences')
        current=self.ontology();schema={k:current[k] for k in ('entities','relationships')}
        schema=json.loads(json.dumps(schema));status='accepted' if activate else 'pending';reason='Validated additive change' if activate else 'Awaiting review'
        name=lambda value:bool(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{2,59}',value))
        for key,description in p.entity_types.items():
            if not name(key) or key in schema['entities'] or not 5<=len(description)<=300:raise ValueError('Entity additions must be new, generic, described types')
            schema['entities'][key]={'description':description,'properties':{}}
        for key,rule in p.relationships.items():
            if not name(key) or key in schema['relationships'] or set(rule)-{'subjects','objects','cardinality'} or not {'subjects','objects'}.issubset(rule):raise ValueError('Only additive typed relationships are supported')
            if rule.get('cardinality','many') not in {'one','many'}:raise ValueError('Unsupported cardinality rule')
            if any(not isinstance(rule[k],list) or not rule[k] or any(t not in schema['entities'] for t in rule[k]) for k in ('subjects','objects')):raise ValueError('Unknown relationship endpoints')
            schema['relationships'][key]=rule
        for child,parent in p.parents.items():
            if child not in p.entity_types or parent not in schema['entities']:raise ValueError('Only new entity types may acquire a parent')
            current_parent=parent;seen={child}
            while current_parent:
                if current_parent in seen:raise ValueError('Ontology hierarchy must not contain cycles')
                seen.add(current_parent);current_parent=p.parents.get(current_parent) or schema['entities'][current_parent].get('parent')
            schema['entities'][child]['parent']=parent
        for entity,properties in p.properties.items():
            if entity not in schema['entities']:raise ValueError('Unknown property owner')
            inherited=set();ancestor=entity
            while ancestor:
                inherited.update(schema['entities'][ancestor]['properties'])
                ancestor=schema['entities'][ancestor].get('parent')
            for key,kind in properties.items():
                if not name(key) or key in inherited or kind not in {'string','number','boolean','date'}:raise ValueError('Only new typed properties are supported')
                schema['entities'][entity]['properties'][key]=kind
        if schema=={k:current[k] for k in schema}:raise ValueError('No ontology changes proposed')
        pid=digest([user,run,p.model_dump()])
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self.guard(c,user,run)
            if c.execute('SELECT MAX(id) FROM ontology_versions').fetchone()[0]!=current['version']:raise ValueError('Ontology changed; revalidate proposal')
            c.execute('INSERT OR IGNORE INTO ontology_proposals VALUES(?,?,?,?,?,?,?,?,?)',
                (pid,user,run,current['version'],json.dumps(p.model_dump()),json.dumps(p.note_ids),status,reason,time.time()))
            if activate:
                c.execute('INSERT OR IGNORE INTO ontology_versions(parent_id,schema_json,created,proposal_id) VALUES(?,?,?,?)',(current['version'],json.dumps(schema),time.time(),pid))
                from .knowledge.storage import normalize_ontology
                normalize_ontology(c,c.execute('SELECT * FROM ontology_versions WHERE proposal_id=?',(pid,)).fetchone())
        return {'proposal_id':pid,'status':status}

    def retrieve(self,user,query='',session=None,limit=8,vector=None):
        notes=self.notes(user,session,limit=1000)
        terms=set(re.findall(r'\w{3,}',query.casefold()))
        scores={n['id']:len(terms&set(re.findall(r'\w{3,}',n['text'].casefold()))) for n in notes}
        if terms:
            match=' OR '.join('"'+t+'"' for t in sorted(terms)[:20])
            for r in self.db.rows('SELECT f.note_id FROM memory_l1_fts f JOIN memory_l1 n ON n.id=f.note_id WHERE memory_l1_fts MATCH ? AND n.user_id=?',(match,user)):
                if r['note_id'] in scores:scores[r['note_id']]+=1
        if vector:
            wanted={n['id'] for n in notes}
            for row in self.db.rows('SELECT * FROM memory_l1_embeddings WHERE user_id=? AND dimensions=? AND model=?',(user,len(vector),config.MEMORY_EMBEDDING_MODEL)):
                if row['note_id'] not in wanted:continue
                values=struct.unpack('<'+str(len(vector))+'f',row['vector'])
                norm=math.sqrt(sum(x*x for x in values)*sum(x*x for x in vector))
                if norm:scores[row['note_id']]+=2*sum(a*b for a,b in zip(values,vector))/norm
        chosen=sorted(notes,key=lambda n:(scores[n['id']],n['updated']),reverse=True)[:limit]
        ids={n['id'] for n in chosen};edges=[]
        for e in self.db.rows('''SELECT e.*,s.label subject,o.label object FROM memory_l2_edges e
            JOIN memory_l2_entities s ON s.id=e.subject_id JOIN memory_l2_entities o ON o.id=e.object_id
            WHERE e.user_id=? AND e.valid_until IS NULL ORDER BY e.valid_from DESC LIMIT 200''',(user,)):
            evidence={r['note_id'] for r in self.db.rows('SELECT note_id FROM memory_l2_evidence WHERE edge_id=?',(e['id'],))}
            if evidence and evidence.issubset(ids):edges.append({k:e[k] for k in ('subject','relationship','object','confidence')})
        profile=self.db.one('SELECT summary,note_ids FROM memory_l3 WHERE user_id=?',(user,))
        return {'profile':profile['summary'] if profile else '',
            'notes':[{k:n[k] for k in ('id','text','kind','session_id','source_message','source_fact','confidence')} for n in chosen],
            'dependency_note_ids':sorted(ids|set(json.loads(profile['note_ids']) if profile else [])),
            'graph':edges[:12],'ontology_version':self.ontology()['version']}

    def track_retrieval(self,user,session,result,run=None):
        """Record conservative response lineage for tool and subagent reads."""
        row=self.db.one("SELECT id FROM runs WHERE user_id=? AND session_id=? AND status IN ('running','resuming')"+(" AND id=?" if run else "")+' LIMIT 1',
            (user,session,run) if run else (user,session))
        if row and result.get('dependency_note_ids'):
            self.db.event(row['id'],'memory_retrieved',{'note_ids':result['dependency_note_ids']})

    def record_response(self,user,message,note_ids):
        with self.db.connect() as c:
            if not c.execute('SELECT m.id FROM messages m JOIN sessions s ON s.id=m.session_id WHERE m.id=? AND s.user_id=?',(message,user)).fetchone():raise LookupError('Response owner not found')
            for nid in set(note_ids):
                if c.execute('SELECT id FROM memory_l1 WHERE id=? AND user_id=?',(nid,user)).fetchone():
                    c.execute('INSERT OR IGNORE INTO memory_response_notes VALUES(?,?)',(message,nid))

    def inspect(self,user):
        self.sync_facts(user)
        return {'counts':{layer:self.db.one('SELECT COUNT(*) n FROM memory_'+layer+' WHERE user_id=?',(user,))['n'] for layer in ('l0','l1','l2_entities','l2_edges','l3')},
            'ontology_version':self.ontology()['version'],'runs':self.db.rows('SELECT id,stage,state,created,completed,error FROM memory_dream_runs WHERE user_id=? ORDER BY created DESC LIMIT 10',(user,))}

    def enqueue(self,user,session,agent,note):
        from .memory import SECRET
        self.db.owned_session(user,session);p=NoteProposal.model_validate(note)
        source=next((m for m in self.db.visible_messages(user,session) if m['id']==p.source_message and m['role']=='user'),None)
        if not source or p.evidence.casefold() not in source['content'].casefold() or SECRET.search(p.text) or SECRET.search(source['content']):raise ValueError('A visible exact non-secret user source is required')
        key=digest([user,session,p.model_dump()])
        self.db.execute('INSERT OR IGNORE INTO memory_note_inbox(id,user_id,session_id,agent,source_message,payload,created) VALUES(?,?,?,?,?,?,?)',
            (key,user,session,agent,p.source_message,p.model_dump_json(),time.time()))
        return {'status':'queued_for_D1','candidate_id':key}

    def forget_note(self,user,note_id):
        note=self.db.one('SELECT * FROM memory_l1 WHERE id=? AND user_id=?',(note_id,user))
        if not note:raise LookupError('Memory note not found')
        if note['source_fact']:
            self.db.forget(user,str(note['source_fact']));return
        if note['source_message'] is None:
            with self.db.connect() as c:
                c.execute('BEGIN IMMEDIATE')
                if not c.execute('SELECT 1 FROM memory_transaction_sources WHERE user_id=? AND note_id=?',(user,note_id)).fetchone():raise ValueError('Unknown external memory source')
                # Retain a withdrawn marker so the next D2 rollup does not
                # recreate the same category from retained ledger evidence.
                c.execute("UPDATE memory_l1 SET status='forgotten' WHERE id=? AND user_id=?",(note_id,user))
                c.execute("INSERT OR IGNORE INTO context_exclusions SELECT message_id,'Transaction memory withdrawn' FROM memory_response_notes WHERE note_id=?",(note_id,))
                c.execute("UPDATE sessions SET summary='',covered=context_floor WHERE id IN (SELECT m.session_id FROM messages m JOIN memory_response_notes d ON d.message_id=m.id WHERE d.note_id=?)",(note_id,))
                c.execute('DELETE FROM memory_l2_edges WHERE user_id=? AND id IN (SELECT edge_id FROM memory_l2_evidence WHERE note_id=?)',(user,note_id))
                c.execute("DELETE FROM memory_l3_summaries WHERE user_id=? AND domain='spending' AND summary_type='spending'",(user,))
            return
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute("INSERT OR IGNORE INTO context_exclusions VALUES(?,'Layered memory withdrawn')",(note['source_message'],))
            c.execute('DELETE FROM memory_l1 WHERE user_id=? AND source_message=?',(user,note['source_message']))
            c.execute('DELETE FROM memory_l3 WHERE user_id=?',(user,))
            c.execute('UPDATE users SET memory_version=memory_version+1 WHERE id=?',(user,))

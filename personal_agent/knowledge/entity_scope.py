"""Entity-only memory eligibility, independent of hybrid ranking or model selection."""
import json
import re
import time
import unicodedata
from dataclasses import dataclass,field
from .diagnostics import record
from ..layered_memory import digest


def normalize(value):
    return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',value).casefold()))


@dataclass(frozen=True)
class EntityScope:
    names:tuple[str,...]
    labels:tuple[str,...]
    identities:tuple[dict,...]=()
    alias_groups:tuple=()
    validated_notes:dict=field(default_factory=dict)
    validated_targets:dict=field(default_factory=dict)
    validated_profiles:frozenset=frozenset()
    identity_status:str='ambiguous_target'

    @classmethod
    def resolve(cls,repository,user,names,identities=()):
        names=tuple(dict.fromkeys(n.strip() for n in names if normalize(n)))
        if not names:raise ValueError('Entity retrieval requires a grounded focus')
        rows=repository.db.rows('''SELECT i.entity_id,i.normalized_alias,n.label FROM memory_l2_entity_index i
            JOIN memory_l2_entities n ON n.id=i.entity_id AND n.user_id=i.user_id
            WHERE i.user_id=? AND i.status='active' ''',(user,))
        groups=[]
        for name in names:
            ids={r['entity_id'] for r in rows if normalize(r['normalized_alias'])==normalize(name) or normalize(r['label'])==normalize(name)}
            aliases=[name]
            if len(ids)==1:aliases.extend(v for r in rows if r['entity_id'] in ids for v in (r['label'],r['normalized_alias']))
            groups.append((name,tuple(dict.fromkeys(aliases))))
        labels=tuple(dict.fromkeys(v for _,aliases in groups for v in aliases))
        return cls(names,labels,tuple(identities),tuple(groups))

    def aliases(self,name):
        return next((values for key,values in self.alias_groups if normalize(key)==normalize(name)),(name,))

    def mentions(self,text):
        corpus=' '+normalize(text)+' '
        return any(' '+normalize(name)+' ' in corpus for name in self.labels)

    def edge_matches(self,edge):
        labels={normalize(n) for n in self.labels}
        named=normalize(edge['subject']) in labels or normalize(edge['object']) in labels
        if not named or self.identity_status!='matched':return named
        # An edge about B cannot borrow verified notes about A in a comparison.
        targets={normalize(self.validated_targets.get(nid,'')) for nid in edge['note_ids']}
        if len(targets)!=1 or '' in targets:return False
        target=next(iter(targets))
        aliases={normalize(a) for a in self.aliases(target)}
        return normalize(edge['subject']) in aliases or normalize(edge['object']) in aliases

    def candidates(self,repository,user,notes):
        all_ids={n['id'] for n in notes}
        edges=[e for e in repository.graph_rows(user,all_ids) if self.edge_matches(e)]
        linked={nid for e in edges for nid in e['note_ids']}
        return [n for n in notes if self.mentions(n['text']) or n['id'] in linked]

    def notes(self,repository,user,notes):
        from .entity_identity import EntityIdentityMatcher,note_fingerprint
        matcher=EntityIdentityMatcher(repository)
        kept=[n for n in notes if n['id'] in self.validated_notes
            and self.validated_notes[n['id']]==note_fingerprint(n,matcher.source(user,n))]
        selected={n['id'] for n in kept}
        record('entity_scope',{'policy':'qualified_entity_v1','focus_entities':list(self.names),'identity_status':self.identity_status,
            'matched_note_ids':[n['id'] for n in kept],'excluded_note_ids':[n['id'] for n in notes if n['id'] not in selected],
            'empty':not kept,
            'rule':'Cited identity qualifiers must match the actual target; names and aliases only generate candidates'})
        return kept

    def profile(self,repository,user,note_ids):
        """Whole validated insights only; a mixed general profile is not entity memory."""
        repository.store.reconcile(user)
        current=repository.db.one('''SELECT p.* FROM memory_l3 p JOIN users u ON u.id=p.user_id
            WHERE p.user_id=? AND p.memory_version=u.memory_version''',(user,))
        if not current:return {'text':'','note_ids':[]}
        allowed=set(note_ids);rows=repository.db.rows('SELECT * FROM memory_l3_insights WHERE user_id=?',(user,))
        parts=[];cited=set()
        for row in rows:
            ids=set(json.loads(row['note_ids']))
            key=digest({'text':row['text'],'note_ids':sorted(ids)})
            if key in self.validated_profiles and ids and ids<=allowed and (row['expires'] is None or row['expires']>time.time()):
                parts.append(row['text']);cited.update(ids)
        if not rows:
            ids=set(json.loads(current['note_ids']))
            key=digest({'text':current['summary'],'note_ids':sorted(ids)})
            if key in self.validated_profiles and ids and ids<=allowed:parts=[current['summary']];cited=ids
        result={'text':'\n'.join(parts),'note_ids':sorted(cited)}
        record('profile_evidence',{'scope':'entity','focus_entities':list(self.names),'cited_note_ids':result['note_ids'],
            'status':'eligible' if parts else 'no_entity_profile','topic_profile_fallback':False})
        return result

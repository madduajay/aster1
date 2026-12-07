"""Hybrid retrieval, fusing independent rankings rather than incomparable raw scores."""
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from ..layered_memory import digest
from .. import config
from .storage import domain_for


@dataclass
class RetrievalSnapshot:
    version: int
    notes: list
    profile: dict
    ontology_version: int


class MemoryRetrieval:
    def __init__(self, repository, semantic, graph, ontology, context, client=None, selector=None):
        self.selector=selector
        self.repository,self.semantic,self.graph,self.ontology,self.context,self.client=repository,semantic,graph,ontology,context,client

    def snapshot(self,user,query='',session=None,vector=None):
        self.repository.owner(user,session)
        version=self.repository.owner(user)['memory_version']
        notes=self.repository.notes(user,session)
        terms=set(re.findall(r'\w{3,}',query.casefold()))
        scores={n['id']:len(terms & set(re.findall(r'\w{3,}',n['text'].casefold()))) for n in notes}
        lexical=sorted((n for n in notes if scores[n['id']]>0), key=lambda n:(-scores[n['id']],-n['updated'],n['id']))
        semantic=self.semantic.search(user,notes,vector) if vector else []
        temporal=sorted(notes,key=lambda n:(-n['updated'],n['id']))
        ranks={n['id']:0.0 for n in notes}
        graph_hits=[]
        for edge in self.repository.graph_rows(user,[n['id'] for n in notes]):
            labels=' '.join(edge[k] for k in ('subject','relationship','object')).casefold()
            if terms & set(re.findall(r'\w{3,}',labels)):graph_hits.extend(edge['note_ids'])
        lexical_ids=self.repository.lexical(user,notes,terms) or [n['id'] for n in lexical]
        lists=[(lexical_ids,1.0),([nid for nid,score in semantic if score>0],1.0),(list(dict.fromkeys(graph_hits)),0.7)]
        # Recency is a weak tie breaker, not a replacement for query relevance.
        if not terms:lists.append(([n['id'] for n in temporal],1.0))
        for ids,weight in lists:
            for rank,nid in enumerate(ids):ranks[nid]+=weight/(60+rank+1)
        ranked=sorted(notes,key=lambda n:(-ranks[n['id']],-n['updated'],n['id']))
        return RetrievalSnapshot(version,ranked,self.repository.profile(user,domain_for(query)),self.ontology.schema()['version'])

    def compose(self,user,query,snapshot,budget=None,selection=None,metadata=None):
        chosen=snapshot.notes[:8]
        profile=snapshot.profile
        if selection is not None:
            by_id={n['id']:n for n in snapshot.notes}
            chosen=[by_id[nid] for nid in selection.note_ids]
            if not selection.include_profile:profile={'text':'','note_ids':[]}
        graph=self.graph.traverse(user,[n['id'] for n in chosen],query,limit=32 if selection is not None else 12)
        if selection is not None:
            by_id={e['id']:e for e in graph}
            graph=[by_id[eid] for eid in selection.edge_ids if eid in by_id]
        fields=('id','text','kind','session_id','source_message','source_fact','confidence')
        result=self.context.build(profile,[{k:n[k] for k in fields} for n in chosen],graph,snapshot.ontology_version,budget,selection=metadata)
        if self.repository.owner(user)['memory_version']!=snapshot.version:raise ValueError('Memory changed during retrieval; retry with fresh context')
        return result

    def retrieve(self,user,query='',session=None,vector=None,budget=None):
        return self.compose(user,query,self.snapshot(user,query,session,vector),budget)

    def candidate_notes(self,user,snapshot):
        notes=snapshot.notes[:self.selector.candidate_limit]
        ids=list({n['source_message'] for n in notes})
        timestamps={}
        if ids:
            rows=self.repository.db.rows('SELECT m.id,m.created FROM messages m JOIN sessions s ON s.id=m.session_id WHERE s.user_id=? AND m.id IN ('+','.join('?' for _ in ids)+')',(user,*ids))
            timestamps={r['id']:datetime.fromtimestamp(r['created'],timezone.utc).isoformat() for r in rows}
        return [{**n,'source_at':timestamps.get(n['source_message'])} for n in notes]

    @staticmethod
    def fingerprint(snapshot,graph):
        # Detect invalidation, expiry, scope changes, new profile versions and graph
        # updates across the model await; never reuse a pre-forget model result.
        return digest({'version':snapshot.version,'ontology':snapshot.ontology_version,
            'notes':snapshot.notes,'profile':snapshot.profile,'graph':graph})

    async def aretrieve(self,user,query='',session=None,budget=None,current_request=None):
        import asyncio
        vector=None
        if config.MEMORY_SEMANTIC_RETRIEVAL and query.strip() and self.client and hasattr(self.client,'embeddings'):
            if self.repository.db.one('SELECT note_id FROM memory_l1_embeddings WHERE user_id=? LIMIT 1',(user,)):
                try:
                    async with asyncio.timeout(3):
                        response=await self.client.embeddings.create(model=config.MEMORY_EMBEDDING_MODEL,input=[query[:2000]],dimensions=config.MEMORY_EMBEDDING_DIMENSIONS)
                    vector=response.data[0].embedding
                except (Exception,): pass # Same service lexical path, never a local database bypass.
        snapshot=self.snapshot(user,query,session,vector)
        if self.selector is None:return self.compose(user,query,snapshot,budget)
        candidates=self.candidate_notes(user,snapshot)
        request=query if current_request is None else current_request
        trigger=self.selector.trigger(request,candidates,snapshot.profile,budget if budget is not None else self.context.budget)
        if trigger is None:
            return self.compose(user,query,snapshot,budget,metadata={'mode':'deterministic','reason':'not_needed'})
        graph=self.graph.traverse(user,[n['id'] for n in candidates],query,limit=32)
        signature=self.fingerprint(snapshot,graph)
        selection=await self.selector.select(request,candidates,graph,snapshot.profile,retrieval_query=query)
        fresh=self.snapshot(user,query,session,vector)
        fresh_graph=self.graph.traverse(user,[n['id'] for n in fresh.notes[:self.selector.candidate_limit]],query,limit=32)
        if self.fingerprint(fresh,fresh_graph)!=signature:
            return self.compose(user,query,fresh,budget,metadata={'mode':'deterministic','reason':'memory_changed'})
        metadata={'mode':'llm' if selection.note_ids is not None else 'deterministic',
                  'reason':trigger if selection.note_ids is not None else selection.reason,
                  'candidate_notes':selection.candidate_count}
        return self.compose(user,query,fresh,budget,selection if selection.note_ids is not None else None,metadata)

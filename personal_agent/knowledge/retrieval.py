"""Hybrid retrieval, fusing independent rankings rather than incomparable raw scores."""
import re
from dataclasses import dataclass
from .diagnostics import collector,record
import time
from datetime import datetime, timezone
from ..layered_memory import digest
from .. import config
from .storage import domain_for

RETRIEVAL_POLICY='cross_chat_relevance_v6'


def relevance_terms(text):
    """Conservative plural normalization shared by query, notes and summaries."""
    words=set(re.findall(r'\w{3,}',text.casefold()))
    return {word[:-3]+'y' if len(word)>5 and word.endswith('ies') else
            word[:-1] if len(word)>4 and word.endswith('s') and not word.endswith(('ss','us','is')) else word
            for word in words}


def broad_memory_query(query):
    return not query.strip() or bool(re.search(r'what (?:do you know|do you remember|have you learned) about me|summari[sz]e.*(?:preferences|profile|memory)|(?:all|everything).*(?:memory|memories|about me)',query,re.I))


@dataclass
class RetrievalSnapshot:
    version: int
    notes: list
    profile: dict
    ontology_version: int
    trace: dict | None = None


class MemoryRetrieval:
    def __init__(self, repository, semantic, graph, ontology, context, client=None, selector=None):
        self.selector=selector
        self.repository,self.semantic,self.graph,self.ontology,self.context,self.client=repository,semantic,graph,ontology,context,client

    def snapshot(self,user,query='',session=None,vector=None,entity_scope=None):
        self.repository.owner(user,session)
        version=self.repository.owner(user)['memory_version']
        notes=self.repository.retrieval_notes(user,session,include_history=True) if entity_scope else self.repository.retrieval_notes(user,session)
        if entity_scope:notes=entity_scope.notes(self.repository,user,notes)
        from ..db import STOP_WORDS
        from .spending import spending_topic
        broad=broad_memory_query(query)
        spending=spending_topic(query) or broad
        excluded_domain=[n['id'] for n in notes if n.get('domain')=='spending' and not spending]
        excluded_ids=set(excluded_domain)
        notes=[n for n in notes if n['id'] not in excluded_ids]
        terms=relevance_terms(query)-relevance_terms(' '.join(STOP_WORDS))-relevance_terms('please sure yes suggest suggestions recommend recommendation recommendations would like')
        scores={n['id']:len(terms & relevance_terms(n['text']+' '+n.get('memory_key',''))) for n in notes}
        lexical=sorted((n for n in notes if scores[n['id']]>0), key=lambda n:(-scores[n['id']],-n['updated'],n['id']))
        semantic_scores=self.semantic.search(user,notes,vector) if vector else []
        semantic=[(nid,score) for nid,score in semantic_scores if score>=.35]
        temporal=sorted(notes,key=lambda n:(-n['updated'],n['id']))
        ranks={n['id']:0.0 for n in notes}
        graph_hits=[];graph_matches=[]
        graph_pool=self.repository.graph_rows(user,[n['id'] for n in notes])
        if entity_scope:graph_pool=[e for e in graph_pool if entity_scope.edge_matches(e)]
        for edge in graph_pool:
            labels=' '.join(edge[k] for k in ('subject','relationship','object')).casefold()
            if terms & relevance_terms(labels):
                graph_hits.extend(edge['note_ids'])
                graph_matches.append({k:edge[k] for k in ('id','subject','relationship','object','note_ids')})
        tracing=collector.get() is not None
        lexical_rows=self.repository.lexical(user,notes,terms,include_scores=True) if tracing else None
        fts_ids=[r['note_id'] for r in lexical_rows or []] if tracing else self.repository.lexical(user,notes,terms)
        # FTS uses unstemmed tokens. Keep normalized-overlap matches too when
        # another record has an exact FTS hit (restaurants versus restaurant).
        lexical_ids=list(dict.fromkeys(fts_ids+[n['id'] for n in lexical]))
        lists=[(lexical_ids,1.0),([nid for nid,score in semantic if score>0],1.0),(list(dict.fromkeys(graph_hits)),0.7)]
        entity_ids=[n['id'] for n in notes] if entity_scope else []
        if entity_ids:lists.append((entity_ids,1.0))
        # Recency is a weak tie breaker, not a replacement for query relevance.
        if broad:lists.append(([n['id'] for n in temporal],1.0))
        for ids,weight in lists:
            for rank,nid in enumerate(ids):ranks[nid]+=weight/(60+rank+1)
        ranked=sorted(notes,key=lambda n:(-ranks[n['id']],-n['updated'],n['id']))
        # A ranked position is not evidence of relevance: never fill the context
        # with zero-signal records simply to reach eight notes.
        relevant={n['id'] for n in ranked if broad or ranks[n['id']]>0}
        rejected=[n['id'] for n in ranked if n['id'] not in relevant]
        ranked=[n for n in ranked if n['id'] in relevant]
        profile=entity_scope.profile(self.repository,user,[n['id'] for n in notes]) if entity_scope else self.repository.profile(user,domain_for(query),include_spending=spending)
        profile_note_matches=sorted(set(profile['note_ids']) & relevant)
        profile_term_matches=sorted(terms & relevance_terms(profile['text']))
        profile_relevant=bool(entity_scope and profile['text'] or profile_note_matches or profile_term_matches)
        profile_semantic=[]
        if not broad and profile['text'] and not profile_relevant and vector:
            # Observed patterns can be grounded in historical tasks. Their
            # citations may support semantic relevance without making those
            # old tasks current L1 instructions.
            evidence=self.repository.evidence_notes(user,profile['note_ids'])
            profile_semantic=[{'note_id':nid,'cosine':score} for nid,score in self.semantic.search(user,evidence,vector) if score>=.35]
            profile_relevant=bool(profile_semantic)
        record('profile_relevance',{'included':bool(profile['text']) and (broad or profile_relevant),
            'broad_query':broad,'matching_note_ids':profile_note_matches,
            'matching_terms':profile_term_matches,'semantic_support':profile_semantic})
        if not broad and not profile_relevant:
            profile={'text':'','note_ids':[]}
        ontology_version=self.ontology.schema()['version']
        record('relevance_filter',{'policy':RETRIEVAL_POLICY,'excluded_domain_note_ids':excluded_domain,'excluded_no_signal_note_ids':rejected,'semantic_min_cosine':.35})
        if tracing:
            positions=lambda ids:{nid:i+1 for i,nid in enumerate(ids)}
            lp=positions(lexical_ids);sp=positions([nid for nid,score in semantic if score>0]);gp=positions(list(dict.fromkeys(graph_hits)))
            tp=positions([n['id'] for n in temporal]);ep=positions(entity_ids)
            bm25={r['note_id']:r['score'] for r in lexical_rows or []};cosine=dict(semantic_scores)
            trace={'query':query,'scope':{'user_id':user,'session_id':session},'memory_version':version,'ontology_version':ontology_version,
                'created_at':time.time(),'candidate_pool':notes,'l3_candidate':profile,'matching_graph_edges':graph_matches,
                'graph_pool':[{k:e[k] for k in ('id','subject','relationship','object','note_ids','confidence','valid_from')} for e in graph_pool],
                'ranking_policy':{'method':'reciprocal_rank_fusion','constant':60,'weights':{'lexical':1.0,'semantic':1.0,'graph':.7,'entity':1.0 if entity_scope else 0},'entity_scope_arm':bool(entity_scope),'tie_breaker':'updated DESC, id ASC','lexical_backend':'fts5_bm25' if lexical_rows else 'term_overlap','semantic_backend':self.semantic.backend,'recency_arm':broad,'semantic_min_cosine':.35,'relevance_filter':RETRIEVAL_POLICY},
                'ranking':[{'id':n['id'],'fused_rank':i+1,'fused_score':ranks[n['id']],
                    'lexical_rank':lp.get(n['id']),'lexical_score':bm25[n['id']] if n['id'] in bm25 else scores[n['id']],
                    'lexical_score_type':'bm25_lower_is_better' if n['id'] in bm25 else 'term_overlap_count',
                    'semantic_rank':sp.get(n['id']),'semantic_cosine':cosine.get(n['id']),
                    'graph_rank':gp.get(n['id']),'graph_signal':'supporting_note_from_matching_edge' if n['id'] in gp else None,
                    'entity_rank':ep.get(n['id']),
                    'contributions':{'lexical':1/(60+lp[n['id']]) if n['id'] in lp else 0,'semantic':1/(60+sp[n['id']]) if n['id'] in sp else 0,'graph':.7/(60+gp[n['id']]) if n['id'] in gp else 0,
                    'recency':1/(60+tp[n['id']]) if broad else 0,
                    'entity':1/(60+ep[n['id']]) if n['id'] in ep else 0}} for i,n in enumerate(ranked)]}
            record('retrieval',trace)
        return RetrievalSnapshot(version,ranked,profile,ontology_version)

    def compose(self,user,query,snapshot,budget=None,selection=None,metadata=None,entity_scope=None):
        chosen=snapshot.notes[:8]
        profile=snapshot.profile
        if selection is not None:
            by_id={n['id']:n for n in snapshot.notes}
            chosen=[by_id[nid] for nid in selection.note_ids]
            if not selection.include_profile:profile={'text':'','note_ids':[]}
        scope_options={'entity_scope':entity_scope} if entity_scope else {}
        graph=self.graph.traverse(user,[n['id'] for n in chosen],query,limit=32 if selection is not None else 12,**scope_options)
        if selection is not None:
            by_id={e['id']:e for e in graph}
            # The model selects useful notes; their validated L2 links can be
            # enriched AFTER that selection. A crowded pre-selection payload
            # must not permanently erase links to newly selected preferences.
            preferred=[by_id[eid] for eid in selection.edge_ids if eid in by_id]
            chosen_edges={e['id'] for e in preferred}
            graph=(preferred+[e for e in graph if e['id'] not in chosen_edges])[:12]
        if collector.get() is not None:
            selection_view=collector.get().get('llm_selection',{})
            model_ids=set(selection_view.get('note_refs',{}).values())
            chosen_ids={n['id'] for n in chosen}
            excluded=[]
            for rank,n in enumerate(snapshot.notes):
                if n['id'] in chosen_ids:continue
                reason='outside_top_8'
                if selection is not None:
                    reason='selection_input_not_captured' if 'note_refs' not in selection_view else 'not_selected_by_llm' if n['id'] in model_ids else 'outside_selector_candidate_limit' if rank>=getattr(self.selector,'candidate_limit',32) else 'selector_input_budget'
                excluded.append({'id':n['id'],'reason':reason})
            record('pre_builder_selection',{'method':'llm' if selection is not None else 'top_8','graph_policy':'enrich_selected_note_evidence','selected_note_ids':[n['id'] for n in chosen],'selected_edge_ids':[e['id'] for e in graph],'include_profile':bool(profile['text']),'excluded_notes':excluded})
        fields=('id','text','kind','memory_key','session_id','source_message','source_fact','confidence','scope')
        result=self.context.build(profile,[{k:n[k] for k in fields} for n in chosen],graph,snapshot.ontology_version,budget,selection=metadata)
        if self.repository.owner(user)['memory_version']!=snapshot.version:raise ValueError('Memory changed during retrieval; retry with fresh context')
        return result

    def retrieve(self,user,query='',session=None,vector=None,budget=None):
        record('request',{'current_request':query,'retrieval_query':query})
        record('llm_selection',{'status':'not_used','reason':'synchronous retrieval path'})
        record('embedding',{'status':'provided' if vector is not None else 'not_requested','vectors_logged':False})
        return self.compose(user,query,self.snapshot(user,query,session,vector),budget)

    def candidate_notes(self,user,snapshot):
        notes=snapshot.notes[:self.selector.candidate_limit]
        # A broad topic can otherwise be flooded by repeated historical venue
        # feedback, pushing its explicit user preferences out of the input budget.
        # Preserve hybrid rank within each group; this is sampling, not a new score.
        notes=sorted(notes,key=lambda n:not (n['session_id'] is None and n['kind']=='preference'))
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

    async def aretrieve(self,user,query='',session=None,budget=None,current_request=None,*,entity_scope=None):
        import asyncio
        record('request',{'current_request':query if current_request is None else current_request,'retrieval_query':query})
        if entity_scope:
            initial=self.snapshot(user,query,session,entity_scope=entity_scope)
            if not initial.notes and not initial.profile['text']:
                record('embedding',{'status':'not_needed_empty_entity_scope','vectors_logged':False})
                record('llm_selection',{'status':'not_needed','reason':'empty_entity_scope'})
                return self.compose(user,query,initial,budget,entity_scope=entity_scope)
        vector=None
        embedding_status='empty_query' if not query.strip() else 'disabled' if not config.MEMORY_SEMANTIC_RETRIEVAL else 'no_provider_or_stored_vectors'
        if config.MEMORY_SEMANTIC_RETRIEVAL and query.strip() and self.client and hasattr(self.client,'embeddings'):
            if self.repository.db.one('SELECT note_id FROM memory_l1_embeddings WHERE user_id=? LIMIT 1',(user,)):
                try:
                    async with asyncio.timeout(3):
                        response=await self.client.embeddings.create(model=config.MEMORY_EMBEDDING_MODEL,input=[query[:2000]],dimensions=config.MEMORY_EMBEDDING_DIMENSIONS)
                    vector=response.data[0].embedding
                    embedding_status='generated'
                except (Exception,) as exc:embedding_status='timeout' if isinstance(exc,TimeoutError) else 'provider_error' # Same service lexical path, never a local database bypass.
        record('embedding',{'status':embedding_status,'model':config.MEMORY_EMBEDDING_MODEL,'dimensions':config.MEMORY_EMBEDDING_DIMENSIONS,'vectors_logged':False})
        snapshot=self.snapshot(user,query,session,vector,entity_scope)
        if self.selector is None:
            record('llm_selection',{'status':'disabled'})
            return self.compose(user,query,snapshot,budget,entity_scope=entity_scope)
        candidates=self.candidate_notes(user,snapshot)
        request=query if current_request is None else current_request
        trigger=self.selector.trigger(request,candidates,snapshot.profile,budget if budget is not None else self.context.budget)
        if trigger is None:
            record('llm_selection',{'status':'not_needed'})
            return self.compose(user,query,snapshot,budget,metadata={'mode':'deterministic','reason':'not_needed'},entity_scope=entity_scope)
        scope_options={'entity_scope':entity_scope} if entity_scope else {}
        graph=self.graph.traverse(user,[n['id'] for n in candidates],query,limit=32,**scope_options)
        signature=self.fingerprint(snapshot,graph)
        selection=await self.selector.select(request,candidates,graph,snapshot.profile,retrieval_query=query)
        fresh=self.snapshot(user,query,session,vector,entity_scope)
        fresh_graph=self.graph.traverse(user,[n['id'] for n in self.candidate_notes(user,fresh)],query,limit=32,**scope_options)
        if self.fingerprint(fresh,fresh_graph)!=signature:
            record('llm_selection',{'status':'discarded','reason':'memory_changed'})
            return self.compose(user,query,fresh,budget,metadata={'mode':'deterministic','reason':'memory_changed'},entity_scope=entity_scope)
        metadata={'mode':'llm' if selection.note_ids is not None else 'deterministic',
                  'reason':trigger if selection.note_ids is not None else selection.reason,
                  'candidate_notes':selection.candidate_count}
        return self.compose(user,query,fresh,budget,selection if selection.note_ids is not None else None,metadata,entity_scope)

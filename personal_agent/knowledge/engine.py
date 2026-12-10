"""One allowlisted API shared by HTTP and deterministic embedded transports."""
import inspect
import asyncio
import re
from contextvars import ContextVar
from .diagnostics import collector,enabled as tracing_enabled
from .cache import ContextCache,MISS,SCHEMA_VERSION,TTL_SECONDS
from ..layered_memory import digest
from .storage import domain_for
from .. import config
from .repository import SQLiteRepository
from .semantic import SemanticSearch
from .graph import GraphEngine
from .ontology import OntologyManager
from .context import ContextBuilder
from .retrieval import MemoryRetrieval
from .selection import EvidenceSelector
from .writer import MemoryWriter
from ..dreaming_agents import MemoryService


class KnowledgeService:
    store_operations=frozenset({'inspect','reconcile','track_retrieval','record_response','enqueue','forget_note','prepare_backfill','episodes','consolidation_notes'})
    legacy_operations=frozenset({'context','queue_summary','clear_completed_summary','retry_pending','save_declared_name','summarize'})
    global_operations=frozenset({'ontology','ontology_inspect','seed_users','health','drain','running_dreams'})
    subagent_operations=frozenset({'retrieve','propose'})

    def __init__(self, db, model=None, client=None, default_idle_seconds=None, selector_model=None):
        self.db=db;self.default_idle_seconds=default_idle_seconds
        self.repository=SQLiteRepository(db)
        self.cache=ContextCache(db)
        self.trace_reference=ContextVar('aster_memory_trace_reference',default=None)
        self._context_flights={}
        from .session_history import SessionRecall
        self.session_recall=SessionRecall(db,selector_model)
        self.semantic=SemanticSearch(self.repository)
        self.graph=GraphEngine(self.repository)
        self.ontology=OntologyManager(self.repository)
        self.context=ContextBuilder()
        self.selector=EvidenceSelector(selector_model,self.context) if selector_model is not None else None
        self.retrieval=MemoryRetrieval(self.repository,self.semantic,self.graph,self.ontology,self.context,client,self.selector)
        self.layered=MemoryService(db,model,client)
        self.writer=MemoryWriter(self.repository,model,self.layered)
        self.writer.default_idle_seconds=default_idle_seconds or 1800
        self.agents=self.layered.agents
        self.agents.writer=self.writer
        self.agents.graph_engine=self.graph
        self.agents.ontology_manager=self.ontology

    def due(self,now=None):
        if self.default_idle_seconds is not None:
            from .. import config
            self.db.execute('''INSERT OR IGNORE INTO memory_user_settings(user_id,timezone,d1_idle_seconds)
                SELECT d.user_id,?,? FROM memory_schedule_dirty d
                WHERE NOT EXISTS(SELECT 1 FROM memory_user_settings s WHERE s.user_id=d.user_id)''',
                (config.TIMEZONE,self.default_idle_seconds))
        from .transactions import Transactions
        return Transactions(self.db).due(now)+self.layered.due(now)

    def cached_value(self,kind,user,session,agent,identity,build):
        key=self.cache.key(user,session,agent,kind,identity)
        hit=self.cache.get(key,user,session,agent,kind)
        if hit is not MISS:return hit
        generation=self.cache.generation(user)
        result=build()
        self.cache.put(key,user,session,agent,kind,result,generation)
        return result

    def cached_facts(self,user,query='',session=None,*,inspect=False,agent='harness'):
        from ..db import STOP_WORDS
        terms=list(dict.fromkeys(t for t in re.findall(r"\w{2,}",query.lower()) if t not in STOP_WORDS))[:20]
        def read():
            rows=self.db.facts(user,query,inspect=inspect)
            visible={r['id'] for r in self.db.rows('''SELECT m.id FROM messages m JOIN sessions s ON s.id=m.session_id
                JOIN users u ON u.id=s.user_id WHERE s.user_id=? AND m.role='user' AND m.id>s.context_floor
                AND m.id>u.memory_opt_in_after AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(user,))}
            return [r for r in rows if r['source_message'] in visible]
        return self.cached_value('facts',user,session,agent,{'terms':terms,'inspect':inspect},read)

    def cached_profile(self,user,session=None):
        from ..memory_profile import read_profile
        def read():
            profile=read_profile(self.db,user)
            if profile:
                allowed={f['id'] for f in self.cached_facts(user,session=session,inspect=True)}
                if not set(profile['fact_ids']).issubset(allowed):return None
            return profile
        return self.cached_value('legacy_profile',user,session,'harness',{},read)

    def context_key(self,user,query,session,agent,mode,budget,vector=None,current_request=None):
        request=' '.join((query if current_request is None else current_request).casefold().split())
        normalized=' '.join(query.casefold().split())
        # Repeating the same question must not create new keys merely because it
        # also appears in the recent-topic suffix. Other context remains binding.
        topic=re.sub(r'(?<!\S)'+re.escape(request)+r'(?!\S)',' ',normalized) if request else normalized
        policy={'semantic':config.MEMORY_SEMANTIC_RETRIEVAL,'model':config.MEMORY_EMBEDDING_MODEL,
                'dimensions':config.MEMORY_EMBEDDING_DIMENSIONS,'selector':self.selector is not None and config.MEMORY_EVIDENCE_SELECTION_ENABLED,'trace_schema':1 if tracing_enabled() else None,'retrieval_policy':'query_relevance_v2'}
        identity={'mode':mode,'request':request,'topic':' '.join(topic.split()),'budget':self.context.budget if budget is None else budget,'vector':vector,'policy':policy}
        return self.cache.key(user,session,agent,'context',identity)

    def prepare_context(self,user,query):
        # Hydrate derived access paths only on a miss, before recording the
        # generation. No-op fact upserts do not change the cache generation.
        self.repository.store.sync_facts(user)
        self.repository.profile(user,domain_for(query))
        self.ontology.schema()

    def _trace_build(self,user,key,build):
        import time
        trace={} if tracing_enabled() else None
        token=collector.set(trace)
        try:
            value=build()
            reference=None
            if trace is not None:
                from ..eval_capture import capture_retrieval
                reference=capture_retrieval(user,{'schema_version':'1.0','built_at':time.time(),**trace})
            return value,reference
        finally:collector.reset(token)

    def _cache_trace(self,value,reference):
        return {**value,'_eval_trace_ref':reference} if reference else value

    def _return_trace(self,value,hit):
        reference=value.pop('_eval_trace_ref',None)
        self.trace_reference.set({'id':reference,'cache_hit':hit,'status':'captured' if reference else 'unavailable'})
        return value

    def retrieve(self,user,query='',session=None,*,vector=None,budget=None,agent='harness'):
        self.repository.owner(user,session)
        key=self.context_key(user,query,session,agent,'sync',budget,vector)
        result=self.cache.get(key,user,session,agent,'context');hit=result is not MISS
        if result is MISS:
            self.prepare_context(user,query);generation=self.cache.generation(user)
            value,reference=self._trace_build(user,key,lambda:self.retrieval.retrieve(user,query,session,vector,budget))
            result=self._cache_trace(value,reference)
            self.cache.put(key,user,session,agent,'context',result,generation)
        result=self._return_trace(result,hit)
        if session:self.repository.store.track_retrieval(user,session,result)
        return result

    async def aretrieve(self,user,query='',session=None,*,budget=None,current_request=None,agent='harness'):
        self.repository.owner(user,session)
        key=self.context_key(user,query,session,agent,'async',budget,current_request=current_request)
        result=self.cache.get(key,user,session,agent,'context');hit=result is not MISS
        if result is MISS:
            self.prepare_context(user,query);generation=self.cache.generation(user)
            flight_key=(key,generation)
            task=self._context_flights.get(flight_key)
            if task is None:
                async def build():
                    import time
                    trace={} if tracing_enabled() else None;token=collector.set(trace)
                    try:
                        value=await self.retrieval.aretrieve(user,query,session,budget,current_request)
                        reference=None
                        if trace is not None:
                            from ..eval_capture import capture_retrieval
                            reference=capture_retrieval(user,{'schema_version':'1.0','built_at':time.time(),**trace})
                        stored=self._cache_trace(value,reference)
                        if value.get('selection',{}).get('reason') not in {'timeout','provider_error','invalid_selection','memory_changed'}:
                            self.cache.put(key,user,session,agent,'context',stored,generation)
                        return stored
                    finally:collector.reset(token)
                task=asyncio.create_task(build());self._context_flights[flight_key]=task
                def finished(done):
                    if self._context_flights.get(flight_key) is done:self._context_flights.pop(flight_key,None)
                    if not done.cancelled():done.exception()
                task.add_done_callback(finished)
            result=await asyncio.shield(task)
            import copy
            result=copy.deepcopy(result)
        result=self._return_trace(result,hit)
        if session:self.repository.store.track_retrieval(user,session,result)
        return result

    def operation(self, operation, user, args, kwargs, role='harness'):
        if role not in {'harness','travel','dining'}:raise PermissionError('Unknown memory client')
        if role!='harness' and operation not in self.subagent_operations:raise PermissionError('Memory operation is not allowed for this role')
        if operation not in self.global_operations:self.repository.owner(user)
        if operation=='health':return lambda: {'service':'aster-memory','ready':True,'storage':'sqlite',
            'components':['retrieval','semantic_search','graph_engine','ontology_manager','memory_writer','repository','context_builder'],
            'storage_schema_version':SCHEMA_VERSION,'context_cache':{'table':'memory_context_cache','ttl_seconds':TTL_SECONDS,'enabled':True},'storage_scope':['A','B','C','G'],
            'session_recall':{'skill':'session-recall','semantic_resolution':self.session_recall.model is not None,'max_offset':10,'dated_topic_search':True,'history_result_limit':50},
            'evidence_selection':{'enabled':self.selector is not None and config.MEMORY_EVIDENCE_SELECTION_ENABLED,'strategy':'extractive'}}
        if operation=='retrieve':return lambda *a,**kw:self.retrieve(user,*a,agent=role,**kw)
        if operation=='propose':return lambda session,note:self.repository.store.enqueue(user,session,role if role!='harness' else 'aster',note)
        if operation=='drain':return self.repository.store.drain
        if operation=='transactions':
            return lambda limit=100:self.db.rows('SELECT id,occurred_on,merchant,amount_minor,currency,category FROM transactions WHERE user_id=? ORDER BY occurred_on DESC,id LIMIT ?',(user,min(max(int(limit),1),500)))
        if operation=='aggregate_transactions':
            from .spending import SpendingRequest,aggregate_transactions
            return lambda **options:aggregate_transactions(self.db,user,SpendingRequest.model_validate(options))
        if operation=='running_dreams':return lambda:self.db.one("SELECT COUNT(*) n FROM memory_dream_runs WHERE state='running'")['n']
        if operation=='dream':
            if self.db.one("SELECT id FROM runs WHERE user_id=? AND status IN ('running','resuming','approval','input')",(user,)):raise ValueError('User is active; dreaming deferred')
            return lambda *a,**kw:self.agents.run(user,*a,**kw)
        if operation=='ontology':return self.ontology.schema
        if operation=='ontology_inspect':return self.ontology.inspect
        if operation=='seed_users':return self.writer.seed_users
        if operation=='session_recall':
            from .session_history import previous_session
            return lambda session,message:previous_session(self.db,user,session,message)
        if operation=='storage_status':return lambda:{**self.repository.design.status(user),'context_cache':self.cache.status(user)}
        if operation=='resolve_entity':return lambda entity_type,alias:self.repository.design.resolve(user,entity_type,alias)
        if operation=='incoming_edges':return lambda target:self.repository.design.incoming(user,target,[n['id'] for n in self.repository.notes(user)])
        if operation=='inspect':return lambda **kw:{**self.repository.inspect(user,**kw),'context_cache':self.cache.status(user)}
        if operation=='settings':return lambda *a,**kw:self.writer.settings(user,*a,**kw)
        if operation=='facts_by_status':return lambda status:self.repository.db.rows('SELECT id,text FROM facts WHERE user_id=? AND status=?',(user,status))
        if operation=='facts':return lambda *a,**kw:self.cached_facts(user,*a,agent=role,**kw)
        if operation=='forget':return lambda fid:self.repository.db.forget(user,fid)
        if operation=='preferences':return lambda:self.cached_value('preferences',user,None,role,{},lambda:self.repository.db.rows("SELECT memory_key,text FROM facts WHERE user_id=? AND status='active' AND memory_key LIKE 'preference.%' LIMIT 20",(user,)))
        if operation=='dependencies':return lambda session:self.repository.db.dependencies(user,session)
        if operation=='record_dependencies':return lambda *a,**kw:self.repository.db.record_dependencies(user,*a,**kw)
        if operation=='retire_context':return lambda *a,**kw:self.writer.retire_context(user,*a,**kw)
        if operation=='command':return lambda *a,**kw:self.writer.command(user,*a,**kw)
        if operation=='status':return lambda:self.writer.status(user)
        if operation=='queue_review':return lambda *a,**kw:self.writer.queue_review(user,*a,**kw)
        if operation=='consolidate':return lambda:self.writer.consolidator.consolidate(user)
        if operation=='legacy.context':return lambda session,query:self.writer.legacy.context(user,session,query,facts_reader=self.cached_facts,profile_reader=self.cached_profile)
        if operation.startswith('legacy.') and operation[7:] in self.legacy_operations:
            return lambda *a,**kw:getattr(self.writer.legacy,operation[7:])(user,*a,**kw)
        if operation.startswith('store.') and operation[6:] in self.store_operations:
            # Model-originated agent tags cannot impersonate another client.
            if operation=='store.enqueue':return lambda session,agent,note:self.repository.store.enqueue(user,session,agent,note)
            return lambda *a,**kw:getattr(self.repository.store,operation[6:])(user,*a,**kw)
        raise ValueError('Unknown memory operation')

    def call(self,operation,user='',args=(),kwargs=None,role='harness'):
        kwargs=kwargs or {}
        function=self.operation(operation,user,args,kwargs,role)
        value=function(*args,**kwargs)
        if inspect.isawaitable(value):
            value.close();raise ValueError('Use the asynchronous memory operation')
        return value

    async def acall(self,operation,user='',args=(),kwargs=None,role='harness'):
        kwargs=kwargs or {}
        if operation=='session_recall':
            if role!='harness':raise PermissionError('Memory operation is not allowed for this role')
            self.repository.owner(user)
            return await self.session_recall.resolve(user,*args,**kwargs)
        if operation=='retrieve':
            if role not in {'harness','travel','dining'}:raise PermissionError('Unknown memory client')
            self.repository.owner(user)
            return await self.aretrieve(user,*args,agent=role,**kwargs)
        value=self.operation(operation,user,args,kwargs,role)(*args,**kwargs)
        return await value if inspect.isawaitable(value) else value

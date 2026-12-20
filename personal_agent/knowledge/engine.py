"""One allowlisted API shared by HTTP and deterministic embedded transports."""
import inspect
import asyncio
import json
import re
import time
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
from .retrieval import MemoryRetrieval,RETRIEVAL_POLICY
from .selection import EvidenceSelector
from .writer import MemoryWriter
from .active_context import POLICY as ACTIVE_CONTEXT_POLICY
from ..dreaming_agents import MemoryService


class KnowledgeService:
    store_operations=frozenset({'inspect','reconcile','track_retrieval','record_response','enqueue','forget_note','prepare_backfill','episodes','consolidation_notes'})
    legacy_operations=frozenset({'context','queue_summary','clear_completed_summary','retry_pending','save_declared_name','summarize'})
    global_operations=frozenset({'ontology','ontology_inspect','seed_users','health','drain','running_dreams','agent_memory'})
    subagent_operations=frozenset({'retrieve','propose','cached_contexts'})

    def __init__(self, db, model=None, client=None, default_idle_seconds=None, selector_model=None, context_model=None, identity_model=None):
        self.db=db;self.default_idle_seconds=default_idle_seconds
        self.repository=SQLiteRepository(db)
        self.cache=ContextCache(db)
        self.trace_reference=ContextVar('aster_memory_trace_reference',default=None)
        self._context_flights={}
        self._version_lock={}
        self._snapshot_build_slots=asyncio.Semaphore(2)
        from .session_history import SessionRecall
        self.session_recall=SessionRecall(db,selector_model)
        from .active_context import ActiveContextResolver
        self.active_context=ActiveContextResolver(db,context_model if context_model is not None else selector_model)
        from .entity_identity import EntityIdentityMatcher
        self.identity_matcher=EntityIdentityMatcher(self.repository,identity_model)
        self.semantic=SemanticSearch(self.repository)
        self.graph=GraphEngine(self.repository)
        self.ontology=OntologyManager(self.repository)
        self.context=ContextBuilder()
        self.selector=EvidenceSelector(selector_model,self.context) if selector_model is not None else None
        self.retrieval=MemoryRetrieval(self.repository,self.semantic,self.graph,self.ontology,self.context,client,self.selector)
        self.layered=MemoryService(db,model,client)
        self.writer=MemoryWriter(self.repository,model,self.layered)
        self.writer.default_idle_seconds=default_idle_seconds or 300
        self.agents=self.layered.agents
        self.agents.writer=self.writer
        self.agents.graph_engine=self.graph
        self.agents.ontology_manager=self.ontology
        self.agents.identity_model=identity_model
        self.agents.selector_model=selector_model

    def due(self,now=None):
        if self.default_idle_seconds is not None:
            from .. import config
            self.db.execute('''INSERT OR IGNORE INTO memory_user_settings(user_id,timezone,d1_idle_seconds)
                SELECT d.user_id,?,? FROM memory_schedule_dirty d
                WHERE NOT EXISTS(SELECT 1 FROM memory_user_settings s WHERE s.user_id=d.user_id)''',
                (config.TIMEZONE,self.default_idle_seconds))
        from .transactions import Transactions
        ledger=Transactions(self.db)
        # Daily ledger generation is ingestion, before freezing D1/D2 cutoffs.
        # Its existing deterministic projection is published inside D2 below.
        for request in ledger.due(now):ledger.generate_day(request['user_id'],request['day'],now)
        return self.layered.due(now)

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

    def context_key(self,user,query,session,agent,mode,budget,vector=None,current_request=None,resolved=None):
        request=' '.join((query if current_request is None else current_request).casefold().split())
        normalized=' '.join(query.casefold().split())
        # Repeating the same question must not create new keys merely because it
        # also appears in the recent-topic suffix. Other context remains binding.
        topic=re.sub(r'(?<!\S)'+re.escape(request)+r'(?!\S)',' ',normalized) if request else normalized
        policy={'semantic':config.MEMORY_SEMANTIC_RETRIEVAL,'model':config.MEMORY_EMBEDDING_MODEL,
                'dimensions':config.MEMORY_EMBEDDING_DIMENSIONS,'selector':self.selector is not None and config.MEMORY_EVIDENCE_SELECTION_ENABLED,'trace_schema':1 if tracing_enabled() else None,'retrieval_policy':RETRIEVAL_POLICY}
        identity={'mode':mode,'request':request,'topic':' '.join(topic.split()),'budget':self.context.budget if budget is None else budget,'vector':vector,'policy':policy}
        if resolved is not None:
            from .active_context import POLICY
            if not self.db.one('SELECT 1 FROM memory_session_contexts WHERE id=? AND user_id=? AND session_id=?',
                (resolved['context_id'],user,session)):raise LookupError('Resolved context not owned')
            identity={'mode':mode,'resolved_context':resolved['context_id'],'memory_signature':resolved['memory_signature'],
                'resolver_policy':POLICY,'budget':self.context.budget if budget is None else budget,'vector':vector,'policy':policy}
        return self.cache.key(user,session,agent,'context',identity)

    def prepare_context(self,user,query):
        self.prepare_contexts(user,[query])

    def prepare_contexts(self,user,queries):
        # Hydrate derived access paths only on a miss, before recording the
        # generation. No-op fact upserts do not change the cache generation.
        self.repository.store.sync_facts(user)
        for domain in dict.fromkeys(domain_for(query) for query in queries):
            self.repository.profile(user,domain)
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

    def add_agent_memory(self,user,query,value,budget=None):
        from .agent_memory import retrieve
        shared=retrieve(self.db,user,query)
        if shared:
            candidate={**value,'agent_memory':shared}
            if self.context.tokens(candidate)<=(budget or self.context.budget):
                candidate['token_count']=self.context.tokens(candidate)
                from .diagnostics import record
                record('builder_output',candidate.copy())
                return candidate
        return value

    def _cache_trace(self,value,reference):
        return {**value,'_eval_trace_ref':reference} if reference else value

    def _return_trace(self,value,hit,key):
        reference=value.pop('_eval_trace_ref',None)
        row=self.db.one('SELECT created_at,expires_at FROM memory_context_cache WHERE cache_key=?',(key,))
        self.trace_reference.set({'id':reference,'cache_hit':hit,'status':'captured' if reference else 'unavailable',
            'cache_key':key,'created_at':row['created_at'] if row else None,'expires_at':row['expires_at'] if row else None})
        return value

    def retrieve(self,user,query='',session=None,*,vector=None,budget=None,agent='harness'):
        self.repository.owner(user,session)
        key=self.context_key(user,query,session,agent,'sync',budget,vector)
        result=self.cache.get(key,user,session,agent,'context');hit=result is not MISS
        if result is MISS:
            self.prepare_context(user,query);generation=self.cache.generation(user)
            value,reference=self._trace_build(user,key,lambda:self.add_agent_memory(user,query,self.retrieval.retrieve(user,query,session,vector,budget),budget))
            result=self._cache_trace(value,reference)
            self.cache.put(key,user,session,agent,'context',result,generation)
        result=self._return_trace(result,hit,key)
        if session:self.repository.store.track_retrieval(user,session,result)
        return result

    async def aretrieve(self,user,query='',session=None,*,budget=None,current_request=None,agent='harness',_resolved=None):
        self.repository.owner(user,session)
        entity_scope=None;unresolved_scope=False
        if _resolved is not None:
            row=self.db.one('SELECT state_json FROM memory_session_contexts WHERE id=? AND user_id=? AND session_id=?',(_resolved['context_id'],user,session))
            if not row:raise LookupError('Resolved context not owned')
            state=json.loads(row['state_json'])
            unresolved_scope=state.get('routing_status')=='isolated'
            if state.get('scope')=='specific' and state.get('focus_entities'):
                from .entity_scope import EntityScope
                entity_scope=EntityScope.resolve(self.repository,user,state.get('focus_entities',[]),state.get('entity_identities',[]))
        key=self.context_key(user,query,session,agent,'async',budget,current_request=current_request,resolved=_resolved)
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
                        bound_scope=await self.identity_matcher.bind(entity_scope,user,session) if entity_scope else None
                        options={'entity_scope':bound_scope} if bound_scope else {}
                        if unresolved_scope:
                            value=self.context.build({'text':'','note_ids':[]},[],[],self.ontology.schema()['version'],budget,
                                selection={'mode':'abstain','reason':'unresolved_context'})
                            record_status={'status':'unresolved_context','targets':[]}
                            value['entity_identity']=record_status
                            if trace is not None:trace['entity_identity']=record_status
                        else:value=await self.retrieval.aretrieve(user,query,session,budget,current_request,**options)
                        if bound_scope:value['entity_identity']={'status':bound_scope.identity_status,'targets':list(bound_scope.identities)}
                        if not entity_scope and not unresolved_scope:value=self.add_agent_memory(user,query,value,budget)
                        reference=None
                        if trace is not None:
                            from ..eval_capture import capture_retrieval
                            reference=capture_retrieval(user,{'schema_version':'1.0','built_at':time.time(),**trace})
                        stored=self._cache_trace(value,reference)
                        identity_unavailable=bound_scope and bound_scope.identity_status in {'identity_model_unavailable','identity_verification_failed','identity_input_too_large'}
                        if not identity_unavailable and value.get('selection',{}).get('reason') not in {'timeout','provider_error','invalid_selection','memory_changed'}:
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
        result=self._return_trace(result,hit,key)
        if session:self.repository.store.track_retrieval(user,session,result)
        return result

    async def resolve_retrieve(self,user,session,message,*,budget=None):
        self.repository.owner(user,session)
        resolution=await self.active_context.resolve(user,session,message)
        from .versions import bind_resolution
        resolution=bind_resolution(self.db,user,resolution)
        source=self.db.one("SELECT content FROM messages WHERE id=? AND session_id=? AND role='user'",(message,session))
        scopes=[resolution,*resolution.get('supporting_contexts',[])]
        for attempt in range(2):
            if attempt:
                resolution=await self.active_context.resolve(user,session,message)
                scopes=[resolution,*resolution.get('supporting_contexts',[])]
            generation=self.cache.generation(user);memories=[];lookups=[]
            for scope in scopes:
                # Broad selections must not be pruned to the first cuisine/city.
                request=scope['retrieval_query'] if scope.get('scope')=='topic' else source['content']
                memory=await self.aretrieve(user,scope['retrieval_query'],session,budget=budget,
                    current_request=request,_resolved=scope)
                memories.append(memory)
                lookups.append({**self.trace_reference.get(),'context_id':scope['context_id'],
                    'context_label':scope['context_label'],'label':scope['label'],'topic':scope.get('topic',''),
                    'scope':scope.get('scope','specific'),'content_status':'available' if memory['notes'] or memory['profile'] or memory['graph'] else 'empty',
                    'entity_identity':memory.get('entity_identity'),
                    'role':'primary' if len(lookups)==0 else 'supporting'})
            if len(scopes)==1 or generation==self.cache.generation(user):break
            if attempt:raise ValueError('Memory changed while combining contexts; retry with fresh memory')
        if len(memories)==1:
            memory=memories[0];cache=lookups[0].copy()
        else:
            trace={'schema_version':'1.0','built_at':time.time(),
                'request':{'current_request':source['content'],'retrieval_query':resolution['retrieval_query']},
                'retrieval':{'scope':{'user_id':user,'session_id':session}},'context_lookups':lookups}
            token=collector.set(trace if tracing_enabled() else None)
            try:
                memory=self.context.combine(memories,budget)
                if any(s.get('scope')=='topic' for s in scopes):memory=self.add_agent_memory(user,resolution['retrieval_query'],memory,budget)
            finally:collector.reset(token)
            if tracing_enabled():
                from ..eval_capture import capture_retrieval
                reference=capture_retrieval(user,trace)
            else:reference=None
            hit=all(r['cache_hit'] for r in lookups)
            cache={'id':reference,'status':'captured' if reference else 'unavailable','cache_hit':hit,
                'cache_key':None,'combined':True,'contexts':lookups,
                'context_id':resolution['context_id'],'context_label':resolution['context_label'],
                'created_at':min((r['created_at'] for r in lookups if r.get('created_at')),default=None),
                'expires_at':min((r['expires_at'] for r in lookups if r.get('expires_at')),default=None)}
            self.repository.store.track_retrieval(user,session,memory)
        cache['lookup_result']='hit' if cache['cache_hit'] else 'partial_hit' if any(r['cache_hit'] for r in lookups) else 'miss'
        self.trace_reference.set(cache)
        self.active_context.record_cache(user,session,message,resolution,cache)
        return {'memory':memory,'resolved_context':resolution,'cache':cache}

    def operation(self, operation, user, args, kwargs, role='harness'):
        if role=='scheduler':
            if operation=='learning_due':return self.due
            if operation in {'learning_execute','learning_submit'}:
                from .scheduler import execute
                async def scheduled(request):
                    if request.get('user_id')!=user:raise PermissionError('Worker scope mismatch')
                    if request not in self.due():return {'status':'deferred'}
                    if operation=='learning_submit':
                        scheduler=getattr(self,'learning_scheduler',None)
                        if scheduler is None:
                            from .scheduler import LearningScheduler
                            scheduler=LearningScheduler(self)
                        return scheduler.submit(request)
                    return await execute(self,request)
                return scheduled
            raise PermissionError('Worker operation denied')
        if role not in {'harness','travel','dining'}:raise PermissionError('Unknown memory client')
        if role!='harness' and operation not in self.subagent_operations:raise PermissionError('Memory operation is not allowed for this role')
        if operation not in self.global_operations:self.repository.owner(user)
        if operation=='health':return lambda: {'service':'aster-memory','ready':True,'storage':'sqlite',
            'components':['retrieval','semantic_search','graph_engine','ontology_manager','memory_writer','repository','context_builder'],
            'retrieval':{'policy':RETRIEVAL_POLICY,'cross_chat_preferences':True,'cross_chat_summary_evidence':True,
                'entity_identity':{'policy':'qualified_entity_v1','model_configured':self.identity_matcher.model is not None,'ambiguous_matches':'exclude'}},
            'active_context':{'enabled':config.MEMORY_LAYERED_RETRIEVAL,'model_configured':self.active_context.model is not None,'policy':ACTIVE_CONTEXT_POLICY,'broad_topics':True,'max_supporting_contexts':3,
                'request_timeout_seconds':self.active_context.timeout,'queue_timeout_seconds':self.active_context.queue_timeout,'max_attempts':config.MEMORY_CONTEXT_ROUTING_ATTEMPTS},
            'storage_schema_version':self.db.one('SELECT MAX(version) v FROM memory_migrations')['v'],'context_cache':{'table':'memory_context_cache','ttl_seconds':TTL_SECONDS,'enabled':True,'harness_cache':'redis_when_configured_else_sqlite_local','publications':'memory_publications','watermarks':'user_context_version_conversation_event'},'learning':{'light_interval_seconds':300,'eligible_users':'any_pending_events','deep_schedule':'daily_after_snapshot_catchup','per_user_serialization':True,'driver':'local_scheduler_or_gke_dag','cache_polling':False},'storage_scope':['A','B','C','G'],
            'snapshot_serving':{'policy':'d1_all_contexts_v2','learning_builds_all_known_contexts':True,
                'foreground_materialization':'required_contexts_only','build_concurrency':2},
            'session_recall':{'skill':'session-recall','semantic_resolution':self.session_recall.model is not None,'max_offset':10,'dated_topic_search':True,'history_result_limit':50},
            'evidence_selection':{'enabled':self.selector is not None and config.MEMORY_EVIDENCE_SELECTION_ENABLED,'strategy':'extractive'}}
        if operation=='retrieve':return lambda *a,**kw:self.retrieve(user,*a,agent=role,**kw)
        if operation=='cached_contexts':
            from ..harness_memory import read_cached_contexts
            return lambda context_ids:read_cached_contexts(self.db,user,context_ids,role)
        if operation in {'memory_view','memory_peek'}:
            from .versions import view
            async def memory_view(known_version=None,required_contexts=None):
                if operation=='memory_peek':return await view(self,user,known_version,materialize=False,required_contexts=required_contexts)
                async with self._version_lock.setdefault(user,asyncio.Lock()):
                    return await view(self,user,known_version,required_contexts=required_contexts)
            return memory_view
        if operation=='propose':return lambda session,note:self.repository.store.enqueue(user,session,role if role!='harness' else 'aster',note)
        if operation=='capture_message':return lambda session,message:self.repository.store.ingest_message(user,session,message)
        if operation=='session_context':
            return lambda session:self.writer.legacy.context(user,session,'',
                facts_reader=lambda *_:[],profile_reader=lambda *_:None)
        if operation=='drain':return self.repository.store.drain
        if operation=='transactions':
            return lambda limit=100:self.db.rows('SELECT id,occurred_on,merchant,amount_minor,currency,category FROM transactions WHERE user_id=? ORDER BY occurred_on DESC,id LIMIT ?',(user,min(max(int(limit),1),500)))
        if operation=='ingest_activity':
            from .activity import ingest
            return lambda **value:ingest(self.db,user,**value)
        if operation=='aggregate_transactions':
            from .spending import SpendingRequest,aggregate_transactions
            return lambda **options:aggregate_transactions(self.db,user,SpendingRequest.model_validate(options))
        if operation=='running_dreams':return lambda:self.db.one("SELECT COUNT(*) n FROM memory_dream_runs WHERE state='running'")['n']
        if operation=='dream':
            return lambda *a,**kw:self.agents.run(user,*a,**kw)
        if operation=='interaction_history':
            from .interaction_history import InteractionHistory
            history=InteractionHistory(self)
            def action(mode,**options):
                if mode not in {'seed','project','status','embed'}:raise ValueError('Unknown history operation')
                return getattr(history,mode)(user,**options)
            return action
        if operation=='agent_memory':
            from .agent_memory import inspect
            return lambda:inspect(self.db)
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
        if operation in {'inspect_sessions','inspect_session','inspect_prompt_memory','inspect_session_activity'}:
            from .session_inspection import list_sessions,inspect_session,prompt_memory,session_activity
            return lambda *a,**kw:{'inspect_sessions':list_sessions,'inspect_session':inspect_session,
                'inspect_prompt_memory':prompt_memory,'inspect_session_activity':session_activity}[operation](self.db,user,*a,**kw)
        if operation=='settings':return lambda *a,**kw:self.writer.settings(user,*a,**kw)
        if operation=='facts_by_status':return lambda status:self.repository.db.rows('SELECT id,text FROM facts WHERE user_id=? AND status=?',(user,status))
        if operation=='facts':return lambda *a,**kw:self.cached_facts(user,*a,agent=role,**kw)
        if operation=='forget':return lambda fid:self.repository.db.forget(user,fid)
        if operation=='preferences':return lambda:self.cached_value('preferences',user,None,role,{'policy':'complete_preferences_v2'},lambda:self.repository.preferences(user))
        if operation=='dependencies':return lambda session:self.repository.db.dependencies(user,session)
        if operation=='record_dependencies':return lambda *a,**kw:self.repository.db.record_dependencies(user,*a,**kw)
        if operation=='retire_context':return lambda *a,**kw:self.writer.retire_context(user,*a,**kw)
        if operation=='command':return lambda *a,**kw:self.writer.command(user,*a,**kw)
        if operation=='status':return lambda:self.writer.status(user)
        if operation=='queue_review':return lambda *a,**kw:self.writer.queue_review(user,*a,**kw)
        if operation=='consolidate':return lambda:self.writer.consolidator.consolidate(user)
        if operation=='legacy.context':return lambda session,query:self.writer.legacy.context(user,session,query,facts_reader=self.cached_facts,profile_reader=self.cached_profile)
        if operation=='legacy.save_declared_name':
            def capture_name(session,message):
                self.repository.store.ingest_message(user,session,message)
                return self.writer.legacy.save_declared_name(user,session,message)
            return capture_name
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
        if operation=='resolve_retrieve':
            if role!='harness':raise PermissionError('Memory operation is not allowed for this role')
            return await self.resolve_retrieve(user,*args,**kwargs)
        if operation=='resolve_context':
            if role!='harness':raise PermissionError('Memory operation is not allowed for this role')
            self.repository.owner(user)
            session,message=args
            if set(kwargs)-{'turn_analysis','analysis_mode'}:raise ValueError('Unknown context analysis option')
            resolution=await self.active_context.resolve(user,session,message,**kwargs)
            from .versions import bind_resolution
            resolution=bind_resolution(self.db,user,resolution)
            cache={'lookup_result':'not_requested','cache_hit':None,'reason':'Application response uses direct conversation evidence',
                'context_id':resolution['context_id'],'context_label':resolution['context_label']}
            self.active_context.record_cache(user,session,message,resolution,cache)
            return {'resolved_context':resolution,'cache':cache}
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

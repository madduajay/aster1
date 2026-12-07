"""One allowlisted API shared by HTTP and deterministic embedded transports."""
import inspect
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
        return self.layered.due(now)

    def retrieve(self,user,query='',session=None,**kwargs):
        result=self.retrieval.retrieve(user,query,session,**kwargs)
        if session:self.repository.store.track_retrieval(user,session,result)
        return result

    def operation(self, operation, user, args, kwargs, role='harness'):
        if role not in {'harness','travel','dining'}:raise PermissionError('Unknown memory client')
        if role!='harness' and operation not in self.subagent_operations:raise PermissionError('Memory operation is not allowed for this role')
        if operation not in self.global_operations:self.repository.owner(user)
        if operation=='health':return lambda: {'service':'aster-memory','ready':True,'storage':'sqlite',
            'components':['retrieval','semantic_search','graph_engine','ontology_manager','memory_writer','repository','context_builder'],
            'storage_schema_version':2,'storage_scope':['A','B','C','G'],
            'session_recall':{'skill':'session-recall','semantic_resolution':self.session_recall.model is not None,'max_offset':10,'dated_topic_search':True,'history_result_limit':50},
            'evidence_selection':{'enabled':self.selector is not None and config.MEMORY_EVIDENCE_SELECTION_ENABLED,'strategy':'extractive'}}
        if operation=='retrieve':return lambda *a,**kw:self.retrieve(user,*a,**kw)
        if operation=='propose':return lambda session,note:self.repository.store.enqueue(user,session,role if role!='harness' else 'aster',note)
        if operation=='drain':return self.repository.store.drain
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
        if operation=='storage_status':return lambda:self.repository.design.status(user)
        if operation=='resolve_entity':return lambda entity_type,alias:self.repository.design.resolve(user,entity_type,alias)
        if operation=='incoming_edges':return lambda target:self.repository.design.incoming(user,target,[n['id'] for n in self.repository.notes(user)])
        if operation=='inspect':return lambda **kw:self.repository.inspect(user,**kw)
        if operation=='settings':return lambda *a,**kw:self.writer.settings(user,*a,**kw)
        if operation=='facts_by_status':return lambda status:self.repository.db.rows('SELECT id,text FROM facts WHERE user_id=? AND status=?',(user,status))
        if operation=='facts':return lambda *a,**kw:self.repository.db.facts(user,*a,**kw)
        if operation=='forget':return lambda fid:self.repository.db.forget(user,fid)
        if operation=='preferences':return lambda:self.repository.db.rows("SELECT memory_key,text FROM facts WHERE user_id=? AND status='active' AND memory_key LIKE 'preference.%' LIMIT 20",(user,))
        if operation=='dependencies':return lambda session:self.repository.db.dependencies(user,session)
        if operation=='record_dependencies':return lambda *a,**kw:self.repository.db.record_dependencies(user,*a,**kw)
        if operation=='retire_context':return lambda *a,**kw:self.writer.retire_context(user,*a,**kw)
        if operation=='command':return lambda *a,**kw:self.writer.command(user,*a,**kw)
        if operation=='status':return lambda:self.writer.status(user)
        if operation=='queue_review':return lambda *a,**kw:self.writer.queue_review(user,*a,**kw)
        if operation=='consolidate':return lambda:self.writer.consolidator.consolidate(user)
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
            result=await self.retrieval.aretrieve(user,*args,**kwargs)
            session=kwargs.get('session',args[1] if len(args)>1 else None)
            if session:self.repository.store.track_retrieval(user,session,result)
            return result
        value=self.operation(operation,user,args,kwargs,role)(*args,**kwargs)
        return await value if inspect.isawaitable(value) else value

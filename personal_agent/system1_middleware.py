"""GLiNER routing and deterministic responses inside the native DeepAgent graph."""
import json
import time
from typing import Annotated,NotRequired

from deepagents.graph import DeepAgentState
from langchain.agents.middleware import AgentMiddleware,hook_config
from langchain.agents.middleware.types import ModelResponse,PrivateStateAttr
from langchain_core.messages import AIMessage,HumanMessage,RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from .system1 import Gatekeeper,render_result
from .harness_turns import make_record,materialize,compact_records,valid_records,attach,audit_record,current_history
from .harness_turns import record_graph_handoff
from .knowledge.versions import privacy_guard
from .steering import pending,FollowupPending


class AsterState(DeepAgentState):
    aster_context:NotRequired[Annotated[dict,PrivateStateAttr]]
    aster_turn:NotRequired[Annotated[dict,PrivateStateAttr]]
    aster_turns:NotRequired[Annotated[dict,PrivateStateAttr]]
    aster_records:NotRequired[Annotated[dict,PrivateStateAttr]] # Legacy migration input, cleared on next invocation.
    aster_visibility_guard:NotRequired[Annotated[dict,PrivateStateAttr]]


def context_message(context):
    current=context['current_user_message']
    return HumanMessage(id='aster-user-'+str(current['id']),content=current['content'])


def model_context(context,*,combined_interpretation=False):
    """Current memory and task metadata; native messages own chat/tool history."""
    omitted={'summary','recent_messages','unsummarized_messages','harness_turns','current_user_message',
        'active_request_messages','combined_user_request','_memory_dependencies','application_response','completed_evidence_plan'}
    result={k:v for k,v in context.items() if k not in omitted and not k.startswith('_')}
    if result.get('turn_analysis'):
        result['turn_analysis']={k:v for k,v in result['turn_analysis'].items() if k in {'requested_mode','accepted','backend','prediction','tool_task','deferred_fields','status','checkpoint_entities'}}
        if combined_interpretation:
            # The native repair envelope owns current locked/pending values.
            # Historical entity facts stay here once; checkpoint data is intact.
            result['turn_analysis']={k:v for k,v in result['turn_analysis'].items()
                if k not in {'prediction','tool_task','deferred_fields'}}
    result['turn_parameters']=[{k:row.get(k) for k in ('source_message_id','resolved_context','resolved_task','memory_reference')}
        for row in context.get('harness_turns',[])]
    result['completed_work']=[{**row,'result_reference':{'container':'native_tool_messages','call_id':row.get('call_id')}}
        if row.get('result_reference',{}).get('container')=='harness_turns' else row for row in result.get('completed_work',[])]
    for key in ('recent_availability','pending_availability'):
        if key in result:
            result[key]=[{k:v for k,v in row.items() if k in {'query_id','domain','criteria','status','missing_fields','request_id'}}
                for row in result[key]]
    result['completed_work']=[{k:v for k,v in row.items() if k!='result'} for row in result.get('completed_work',[])]
    plan=context.get('completed_evidence_plan')
    if plan:result['completed_evidence_plan']={**plan,'calls':[{k:v for k,v in c.items() if k!='result'} for c in plan['calls']]}
    return result


def checkpoint_context(context):
    # Exact turns/tool results already occupy native message channels. Current
    # memory remains checkpointed for safe interrupt/resume, once per snapshot.
    return model_context(context)


def checkpoint_records(state,messages=None):
    """Read native turn metadata, retaining the pre-migration input boundary."""
    return materialize(list((state.get('aster_turns') or state.get('aster_records') or {}).values()),
        state.get('messages',[]) if messages is None else messages)


class System1Middleware(AgentMiddleware):
    state_schema=AsterState

    def __init__(self,service):
        self.service=service;self.db=service.db

    async def _select_route(self,user,session,run,context):
        # A new or recovered interpretation replaces only current-turn routing;
        # earlier parameters and completed tools remain in native checkpoints.
        context.pop('system1_parameters',None)
        context.pop('system1_memory_use',None)
        analysis=context.get('turn_analysis') or {}
        gate=Gatekeeper(self.service)
        if context.get('application_response') is not None and analysis.get('accepted') and analysis.get('requested_mode')!='llm':
            gate.record(user,session,run,context,{'route':'clarification' if context.get('travel_date_review') else 'direct_response',
                'reason':'Source-grounded application response','deepagent_required':False})
            return context['application_response']
        return await gate.plan(user,session,run,context)

    def _record_turn(self,user,session,run,context,rows):
        mid=context['current_user_message']['id']
        record=make_record(self.db,user,session,run,context)
        previous=next((r for r in rows if r['source_message_id']==mid),None)
        if previous:record.update(tool_calls=previous['tool_calls'],created_at=previous['created_at'])
        rows=[r for r in rows if r['source_message_id']!=mid]+[record]
        attach(context,rows,self.db,run)
        from .completed_work import evidence_plan
        context['completed_evidence_plan']=evidence_plan(context)
        return record,rows

    @hook_config(can_jump_to=['end'])
    async def abefore_agent(self,state,runtime):
        invocation=runtime.context
        user,run,context=invocation.user_id,invocation.run_id,invocation.data
        session=context['session_id']
        context['execution_architecture']='deepagent_system1_v2'
        from .thread_ids import main_thread_id
        from langchain_openai import ChatOpenAI
        context.setdefault('checkpoint_thread_id',main_thread_id(user,session))
        context['native_structured_answer']=isinstance(self.service.engine.model,ChatOpenAI)
        mid=context['current_user_message']['id']
        rows=checkpoint_records(state)
        rows=valid_records(self.db,user,session,rows,mid)
        attach(context,rows)
        # Native checkpoint evidence is available to memory resolution too,
        # not only to the model after memory has already been resolved.
        await self.service.prepare_system1_context(user,session,run,context)
        direct=await self._select_route(user,session,run,context)
        record,rows=self._record_turn(user,session,run,context,rows)
        with self.db.connect() as c:guard=privacy_guard(c,user)
        messages=[]
        visibility_changed=state.get('aster_visibility_guard') not in (None,guard)
        if visibility_changed:messages.append(RemoveMessage(id=REMOVE_ALL_MESSAGES))
        # Import existing chats once. Later compaction stays under the native
        # summarizer; never re-expand compacted history from SQL every turn.
        prior=[m for m in state.get('messages',[]) if getattr(m,'id','')!=f'aster-user-{mid}']
        visible=self.db.visible_messages(user,session)
        if not prior or visibility_changed:
            # add_messages updates an existing ID in place. Reset the initial
            # input message before importing history so the current turn is
            # last, where the native summarizer preserves it.
            if not visibility_changed:messages.append(RemoveMessage(id=REMOVE_ALL_MESSAGES))
            for message in visible:
                if message['id']>=mid:continue
                kind=HumanMessage if message['role']=='user' else AIMessage
                prefix='aster-user-' if message['role']=='user' else 'aster-history-answer-'
                messages.append(kind(id=prefix+str(message['id']),content=message['content']))
        else:
            # Replace pre-migration serialized context envelopes in-place.
            exact={f"aster-user-{m['id']}":m['content'] for m in visible if m['role']=='user'}
            messages.extend(HumanMessage(id=m.id,content=exact[m.id]) for m in prior
                if getattr(m,'type',None)=='human' and m.id in exact and m.content!=exact[m.id])
            # Multiple user messages can arrive during one in-flight run. The
            # service submits the latest ID; persist the intervening utterances
            # too, in chronological order, before that latest native message.
            frontier=max((int(r['source_message_id']) for r in (state.get('aster_turns') or state.get('aster_records') or {}).values()),default=0)
            additions=[m for m in context.get('active_request_messages',[]) if frontier<m['id']<mid]
            # Opening notifications arrive between graph invocations. Import
            # their owned, visible message once so a follow-up can refer to it.
            notices={r['message_id'] for r in self.db.rows('''SELECT a.message_id
                FROM availability_chat_messages a JOIN messages m ON m.id=a.message_id
                WHERE m.session_id=? AND m.id>? AND m.id<?''',(session,frontier,mid))}
            known={getattr(m,'id',None) for m in prior}
            additions.extend(m for m in visible if m['id'] in notices and
                'aster-history-answer-'+str(m['id']) not in known)
            if additions:
                messages=[RemoveMessage(id=REMOVE_ALL_MESSAGES),
                    *[HumanMessage(id=m.id,content=exact[m.id]) if getattr(m,'type',None)=='human' and m.id in exact else m for m in prior],
                    *[(HumanMessage(id='aster-user-'+str(m['id']),content=m['content']) if m['role']=='user'
                       else AIMessage(id='aster-history-answer-'+str(m['id']),content=m['content']))
                      for m in sorted(additions,key=lambda m:m['id'])]]
        messages.append(context_message(context))
        turn={'run_id':run,'message_id':mid,'execution':'deepagent_system1_v2',
            'status':'handled_by_system1' if direct is not None else 'direct_tool' if context['system1_gate']['route']=='direct_tool' else 'requires_model',
            'response_message_id':f'aster-answer-{mid}' if direct is not None else None,'completed_call_ids':[]}
        if direct is not None:
            record.update(status='handled_by_system1',prepared_response=direct)
            messages.append(AIMessage(id=f'aster-answer-{mid}',content=direct))
        result={'messages':messages,'aster_context':checkpoint_context(context),'aster_turn':turn,
            'aster_turns':compact_records(rows),'aster_records':{},'aster_visibility_guard':guard,
            'structured_response':None}
        record_graph_handoff(self.db,user,session,run,context,
            'system1_middleware' if turn['status']!='requires_model' else 'submitted_context')
        from .eval_capture import capture_context,capture_event
        capture_context(user,session,run,mid,context.get('shared_memory'),
            self.service.memory_gateway.trace_reference.get(),harness_context=context,force=True,delivery='system1_middleware')
        capture_event(user,run,'system1_middleware',{'message_id':mid,
            'model_required':turn['status']=='requires_model','checkpoint_thread_id':context['checkpoint_thread_id']},force=True)
        if direct is not None:result['jump_to']='end'
        return result

    @hook_config(can_jump_to=['end'])
    async def abefore_model(self,state,runtime):
        from langgraph.types import interrupt
        if pending(self.db,runtime.context.run_id):interrupt({'type':'followup_pending'})
        # Native interrupt/resume keeps messages and completed tool tasks in
        # place. A newly merged utterance re-enters the same System 1 hooks.
        if (state.get('aster_turn') or {}).get('message_id')!=runtime.context.data['current_user_message']['id']:
            return await self.abefore_agent(state,runtime)
        return None

    async def awrap_model_call(self,request,handler):
        runtime=request.runtime
        invocation=runtime.context
        user,run,context=invocation.user_id,invocation.run_id,invocation.data
        session=context['session_id']
        decision=context.get('system1_gate',{})
        if decision.get('route')!='direct_tool':
            started=time.perf_counter()
            from .analysis_recovery import required,failed
            recovering=required(context)
            try:result=await handler(request)
            except Exception as exc:
                from langgraph.errors import GraphInterrupt
                if recovering and not isinstance(exc,(GraphInterrupt,FollowupPending)):
                    failed(self.service.analyzer,user,session,context['current_user_message']['id'],exc)
                    self.db.event(run,'native_analysis_recovery',{'status':'failed','error_type':type(exc).__name__})
                raise
            context['_last_main_model_ms']=round((time.perf_counter()-started)*1000,2)
            self.db.event(run,'main_model_timing',{'duration_ms':context['_last_main_model_ms'],
                'combined_interpretation':context.get('turn_analysis',{}).get('status')=='deferred',
                'analysis_recovery':recovering,
                'usage':[getattr(m,'usage_metadata',None) for m in result.result if getattr(m,'usage_metadata',None)]})
            return result
        mid=context['current_user_message']['id'];call_id='aster-system1-'+str(mid)
        tool=next((m for m in request.messages if getattr(m,'type',None)=='tool' and m.tool_call_id==call_id),None)
        if tool is None:
            name=decision['tool'];params=decision['parameters']
            native=name
            args=params
            return ModelResponse(result=[AIMessage(id='aster-system1-call-'+str(mid),content='',tool_calls=[
                {'name':native,'args':args,'id':call_id,'type':'tool_call'}])])
        from availability.native_mcp import payload
        result=payload(tool)
        rows=checkpoint_records(request.state,request.messages)
        attach(context,valid_records(self.db,user,session,rows,mid))
        if result.get('status') not in {'completed','not_found','needs_input','approval_required','unavailable','not_configured'} or getattr(tool,'status','success')=='error':
            context['system1_gate']={**decision,'route':'system2','reason':'The returned tool outcome needs interpretation','deepagent_required':True}
            # Supply the executed result and updated context to reasoning, once.
            messages=[context_message(context) if getattr(m,'id',None)=='aster-user-'+str(mid) else m for m in request.messages]
            return await handler(request.override(messages=messages))
        if decision['tool']=='aggregate_spending':
            body='\n'.join('- '+str(r.get('category','total'))+': '+str(r.get('amount_minor',0)/100)+' '+r.get('currency','') for r in result.get('category_totals',[])) or json.dumps(result,ensure_ascii=False)
        else:body=render_result(result)
        return ModelResponse(result=[AIMessage(id='aster-answer-'+str(mid),content=body)])

    @hook_config(can_jump_to=['model','end'])
    async def aafter_model(self,state,runtime):
        invocation=runtime.context;context=invocation.data
        analysis=context.get('turn_analysis') or {}
        structured=state.get('structured_response')
        from .analysis_recovery import required,complete,failed,AnalysisRecoveryError
        if required(context):
            user,run=invocation.user_id,invocation.run_id
            session=context['session_id'];mid=context['current_user_message']['id']
            try:
                if structured is None:raise AnalysisRecoveryError('Recovery did not return structured interpretation')
                patch=structured.model_dump() if hasattr(structured,'model_dump') else dict(structured)
                context['turn_analysis']=complete(self.service.analyzer,user,session,mid,patch,context.get('_last_main_model_ms',0))
            except (ValueError,TypeError,KeyError) as exc:
                failed(self.service.analyzer,user,session,mid,exc)
                self.db.event(run,'native_analysis_recovery',{'status':'failed','error_type':type(exc).__name__})
                raise AnalysisRecoveryError('Turn interpretation could not be recovered') from exc
            await self.service.prepare_system1_context(user,session,run,context)
            # Re-evaluate routing using the recovered task, then let the same
            # native model/tool node continue. Never resubmit the user prompt.
            direct=await self._select_route(user,session,run,context)
            _,rows=self._record_turn(user,session,run,context,checkpoint_records(state))
            # Interpretation JSON is internal, not an assistant answer and not
            # a completed lookup. Remove it from the native conversation.
            last=state.get('messages',[])[-1]
            updates=[RemoveMessage(id=last.id)] if getattr(last,'type',None)=='ai' else []
            turn=dict(state.get('aster_turn') or {})
            turn['status']='direct_tool' if context['system1_gate']['route']=='direct_tool' else 'requires_model'
            result={'jump_to':'model','messages':updates,'structured_response':None,
                'aster_turn':turn,'aster_context':checkpoint_context(context),'aster_turns':compact_records(rows)}
            if direct is not None:
                updates.append(AIMessage(id=f'aster-answer-{mid}',content=direct))
                turn.update(status='handled_by_system1',response_message_id=f'aster-answer-{mid}')
                result['jump_to']='end'
            self.db.event(run,'native_analysis_recovery',{'status':'recovered','message_id':mid,'new_l0_writes':0,
                'route':context['system1_gate']['route']})
            return result
        if analysis.get('status')!='deferred' or structured is None:return None
        value=structured.model_dump() if hasattr(structured,'model_dump') else dict(structured)
        patch=value.pop('turn_interpretation',None)
        if patch is None:return None
        user,run=invocation.user_id,invocation.run_id
        session=context['session_id'];mid=context['current_user_message']['id']
        try:completed=self.service.analyzer.complete_deferred(user,session,mid,patch,context.get('_last_main_model_ms',0))
        except ValueError as exc:
            from .nlu import DeferredEntitySourceError
            completed=await self.service.analyzer.fallback_deferred(user,session,mid,
                entity_error=exc if isinstance(exc,DeferredEntitySourceError) else None,
                main_duration_ms=context.get('_last_main_model_ms',0))
        context['turn_analysis']=completed
        rows=checkpoint_records(state)
        row=next((r for r in rows if r['source_message_id']==mid),None)
        if row:row['analysis']={k:completed[k] for k in ('accepted','backend','requested_mode','prediction','tool_task') if k in completed}
        attach(context,rows)
        from .nlu_merge import NAMED,GENERIC_NAMES
        predicted=completed['prediction'];pure={'compare','explain','recommend','summarize','answer_question','recall_history'}
        topics={c.get('topic') for c in (context.get('completed_evidence_plan') or {}).get('calls',[])}
        changed=(not set(predicted['intents'])<=pure or bool(set(predicted['topics'])-{'General','Unknown'}-topics)
            or any(e['type'] in NAMED and e['text'].casefold().strip() not in GENERIC_NAMES for e in predicted['entities']))
        if changed:
            # Re-enter the native model node only when resolved interpretation
            # actually requires a different memory scope or an executable task.
            context['_interpretation_needs_native_planning']=True
            await self.service.prepare_system1_context(user,session,run,context)
            context.pop('completed_evidence_plan',None)
            return {'jump_to':'model','structured_response':None,'aster_context':checkpoint_context(context),
                'aster_turns':compact_records(rows)}
        self.db.event(run,'native_interpretation_completed',{'message_id':mid,'fields':completed.get('deferred_fields',[]),
            'model_call_reused':True,'new_l0_writes':0})
        return {'structured_response':value,'aster_context':checkpoint_context(context),'aster_turns':compact_records(rows)}

    async def awrap_tool_call(self,request,handler):
        runtime=request.runtime
        invocation=runtime.context
        user,run,context=invocation.user_id,invocation.run_id,invocation.data
        session=context['session_id']
        # Each native tool task receives only this conversation's checkpoint evidence.
        rows=checkpoint_records(request.state)
        rows=valid_records(self.db,user,session,rows,context['current_user_message']['id'])
        attach(context,rows)
        token=current_history.set(tuple(rows))
        try:
            try:result=await handler(request)
            except (FollowupPending,):raise
            except Exception as exc:
                from langgraph.errors import GraphInterrupt
                if isinstance(exc,GraphInterrupt) or not request.tool_call['id'].startswith('aster-system1-'):raise
                from langchain_core.messages import ToolMessage
                result=ToolMessage(tool_call_id=request.tool_call['id'],name=request.tool_call['name'],status='error',
                    content=json.dumps({'status':'error','message':'The lookup has no confirmed outcome. Do not claim success or blindly repeat it.'}))
            if getattr(result,'type',None)=='tool':
                result=result.model_copy(update={'additional_kwargs':{**result.additional_kwargs,'completed_at':time.time()}})
            return result
        finally:current_history.reset(token)

    async def aafter_agent(self,state,runtime):
        invocation=runtime.context
        user,run,context=invocation.user_id,invocation.run_id,invocation.data
        session=context['session_id']
        rows=checkpoint_records(state)
        mid=context['current_user_message']['id']
        row=next((r for r in rows if r['source_message_id']==mid),None)
        turn=dict(state.get('aster_turn') or {})
        if row:
            last=next((m for m in reversed(state.get('messages',[])) if getattr(m,'type',None)=='ai' and not getattr(m,'tool_calls',None)),None)
            handled=context.get('system1_gate',{}).get('route')!='system2'
            row.update(status='handled_by_system1' if handled else 'requires_deepagent',updated_at=time.time(),
                decision=context.get('system1_gate',row['decision']))
            if not handled:turn['status']='requires_model'
            if last and handled:
                row['prepared_response']=last.content
                turn.pop('response',None)
                turn.update(status='handled_by_system1',response_message_id=last.id)
            turn['completed_call_ids']=[c['call_id'] for c in row['tool_calls'] if c['status']=='returned']
            for call in row['tool_calls']:
                if call['status']!='returned':continue
                if not self.db.one("SELECT id FROM events WHERE run_id=? AND kind='system1_execution' AND json_extract(payload,'$.call_id')=?",(run,call['call_id'])):
                    self.db.event(run,'system1_execution',{'call_id':call['call_id'],'tool':call['tool'],
                        'domain':row['resolved_task'].get('domain'),'parameters':call['parameters'],'result':call['result'],
                        'source_message_id':mid,'source_message_ids':row['resolved_task'].get('source_message_ids',[mid]),
                        'context_id':row['resolved_context'].get('context_id'),'executor':'deepagent_tool_node',
                        'deepagent_model_calls':0,'selected_entity':call['parameters'].get('venue') or call['parameters'].get('hotel')})
            audit_record(self.db,run,row)
        attach(context,rows)
        return {'aster_turn':turn,'aster_turns':compact_records(rows),'aster_records':{},'aster_context':checkpoint_context(context)}

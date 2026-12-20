"""GLiNER routing and deterministic responses inside the native DeepAgent graph."""
import json
import time
from typing import NotRequired

from deepagents.graph import DeepAgentState
from langchain.agents.middleware import AgentMiddleware,hook_config
from langchain.agents.middleware.types import ModelResponse
from langchain_core.messages import AIMessage,HumanMessage,RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from .system1 import Gatekeeper,render_result
from .harness_turns import make_record,materialize,valid_records,attach,audit_record,current_history
from .harness_turns import record_graph_handoff
from .knowledge.versions import privacy_guard
from .steering import pending,FollowupPending


class AsterState(DeepAgentState):
    aster_context:NotRequired[dict]
    aster_turn:NotRequired[dict]
    aster_records:NotRequired[dict]
    aster_visibility_guard:NotRequired[dict]


def context_message(context):
    return HumanMessage(id='aster-user-'+str(context['current_user_message']['id']),content=(
        'Continue this session and answer current_user_message in the supplied context.\n'+json.dumps(context,ensure_ascii=False)))


class System1Middleware(AgentMiddleware):
    state_schema=AsterState

    def __init__(self,service,user,session,run,context):
        self.service=service;self.db=service.db;self.user=user;self.session=session;self.run=run;self.context=context
        from .thread_ids import main_thread_id
        context.setdefault('checkpoint_thread_id',main_thread_id(user,session))

    @hook_config(can_jump_to=['end'])
    async def abefore_agent(self,state,runtime):
        context=self.context;context['execution_architecture']='deepagent_system1_v2'
        await self.service.prepare_system1_context(self.user,self.session,self.run,context)
        mid=context['current_user_message']['id']
        rows=materialize(list(state.get('aster_records',{}).values()),state.get('messages',[]))
        rows=valid_records(self.db,self.user,self.session,rows,mid)
        attach(context,rows)
        # A merged follow-up is a new turn. Prior inputs remain in checkpoint
        # evidence and must not masquerade as this turn's resolved task.
        context.pop('system1_parameters',None)
        context.pop('system1_memory_use',None)
        gate=Gatekeeper(self.service)
        if context.get('application_response') is not None:
            gate.record(self.user,self.session,self.run,context,{'route':'clarification' if context.get('travel_date_review') else 'direct_response',
                'reason':'Source-grounded application response','deepagent_required':False})
            direct=context['application_response']
        else:direct=await gate.plan(self.user,self.session,self.run,context)
        record=make_record(self.db,self.user,self.session,self.run,context)
        previous=next((r for r in rows if r['source_message_id']==mid),None)
        if previous:record={**record,'tool_calls':previous['tool_calls'],'created_at':previous['created_at']}
        rows=[r for r in rows if r['source_message_id']!=mid]+[record]
        attach(context,rows,self.db,self.run)
        from .completed_work import evidence_plan
        context['completed_evidence_plan']=evidence_plan(context)
        with self.db.connect() as c:guard=privacy_guard(c,self.user)
        messages=[]
        if state.get('aster_visibility_guard') not in (None,guard):messages.append(RemoveMessage(id=REMOVE_ALL_MESSAGES))
        messages.append(context_message(context))
        turn={'run_id':self.run,'message_id':mid,'execution':'deepagent_system1_v2',
            'status':'handled_by_system1' if direct is not None else 'direct_tool' if context['system1_gate']['route']=='direct_tool' else 'requires_model',
            'response':direct,'completed_call_ids':[]}
        if direct is not None:
            record.update(status='handled_by_system1',prepared_response=direct)
            messages.append(AIMessage(id=f'aster-answer-{mid}',content=direct))
        result={'messages':messages,'aster_context':context,'aster_turn':turn,
            'aster_records':{str(r['source_message_id']):r for r in rows},'aster_visibility_guard':guard}
        record_graph_handoff(self.db,self.user,self.session,self.run,context,
            'system1_middleware' if turn['status']!='requires_model' else 'submitted_context')
        from .eval_capture import capture_context,capture_event
        capture_context(self.user,self.session,self.run,mid,context.get('shared_memory'),
            self.service.memory_gateway.trace_reference.get(),harness_context=context,force=True,delivery='system1_middleware')
        capture_event(self.user,self.run,'system1_middleware',{'message_id':mid,
            'model_required':turn['status']=='requires_model','checkpoint_thread_id':context['checkpoint_thread_id']},force=True)
        if direct is not None:result['jump_to']='end'
        return result

    async def awrap_model_call(self,request,handler):
        if pending(self.db,self.run):raise FollowupPending()
        # Hydrate the closure on resumed graph tasks; state is the source of truth.
        saved=request.state.get('aster_context') or {}
        if not self.context.get('execution_architecture') and saved.get('checkpoint_thread_id')==self.context.get('checkpoint_thread_id'):
            self.context.update(saved)
        decision=self.context.get('system1_gate',{})
        if decision.get('route')!='direct_tool':return await handler(request)
        mid=self.context['current_user_message']['id'];call_id='aster-system1-'+str(mid)
        tool=next((m for m in request.messages if getattr(m,'type',None)=='tool' and m.tool_call_id==call_id),None)
        if tool is None:
            name=decision['tool'];params=decision['parameters']
            native='aggregate_spending' if name=='aggregate_spending' else 'dining_travel_tool'
            args=params if native=='aggregate_spending' else {'name':name,'parameters':params}
            return ModelResponse(result=[AIMessage(id='aster-system1-call-'+str(mid),content='',tool_calls=[
                {'name':native,'args':args,'id':call_id,'type':'tool_call'}])])
        try:result=json.loads(tool.content)
        except (ValueError,TypeError):result={'status':'error'}
        rows=materialize(list(request.state.get('aster_records',{}).values()),request.messages)
        attach(self.context,valid_records(self.db,self.user,self.session,rows,mid))
        if result.get('status') not in {'completed','not_found','needs_input','approval_required','unavailable','not_configured'} or getattr(tool,'status','success')=='error':
            self.context['system1_gate']={**decision,'route':'system2','reason':'The returned tool outcome needs interpretation','deepagent_required':True}
            # Supply the executed result and updated context to reasoning, once.
            messages=[context_message(self.context) if getattr(m,'id',None)=='aster-user-'+str(mid) else m for m in request.messages]
            return await handler(request.override(messages=messages))
        if decision['tool']=='aggregate_spending':
            body='\n'.join('- '+str(r.get('category','total'))+': '+str(r.get('amount_minor',0)/100)+' '+r.get('currency','') for r in result.get('category_totals',[])) or json.dumps(result,ensure_ascii=False)
        else:body=render_result(result)
        return ModelResponse(result=[AIMessage(id='aster-answer-'+str(mid),content=body)])

    async def awrap_tool_call(self,request,handler):
        # Each native tool task receives only this conversation's checkpoint evidence.
        state_context=request.state.get('aster_context') or self.context
        token=current_history.set(tuple(state_context.get('harness_turns',[])))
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
        rows=materialize(list(state.get('aster_records',{}).values()),state.get('messages',[]))
        mid=self.context['current_user_message']['id']
        row=next((r for r in rows if r['source_message_id']==mid),None)
        turn=dict(state.get('aster_turn') or {})
        if row:
            last=next((m for m in reversed(state.get('messages',[])) if getattr(m,'type',None)=='ai' and not getattr(m,'tool_calls',None)),None)
            handled=self.context.get('system1_gate',{}).get('route')!='system2'
            row.update(status='handled_by_system1' if handled else 'requires_deepagent',updated_at=time.time(),
                decision=self.context.get('system1_gate',row['decision']))
            if not handled:turn['status']='requires_model'
            if last and handled:
                row['prepared_response']=last.content
                turn.update(status='handled_by_system1',response=last.content)
            turn['completed_call_ids']=[c['call_id'] for c in row['tool_calls'] if c['status']=='returned']
            for call in row['tool_calls']:
                if call['status']!='returned':continue
                if not self.db.one("SELECT id FROM events WHERE run_id=? AND kind='system1_execution' AND json_extract(payload,'$.call_id')=?",(self.run,call['call_id'])):
                    self.db.event(self.run,'system1_execution',{'call_id':call['call_id'],'tool':call['tool'],
                        'domain':row['resolved_task'].get('domain'),'parameters':call['parameters'],'result':call['result'],
                        'source_message_id':mid,'source_message_ids':row['resolved_task'].get('source_message_ids',[mid]),
                        'context_id':row['resolved_context'].get('context_id'),'executor':'deepagent_tool_node',
                        'deepagent_model_calls':0,'selected_entity':call['parameters'].get('venue') or call['parameters'].get('hotel')})
            audit_record(self.db,self.run,row)
        attach(self.context,rows)
        return {'aster_turn':turn,'aster_records':{str(r['source_message_id']):r for r in rows},'aster_context':self.context}

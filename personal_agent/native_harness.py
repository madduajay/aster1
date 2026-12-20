"""Framework configuration shared by Aster's DeepAgent harnesses.

Domain authorization, provenance and uncertain-side-effect policies stay in
the tools. Planning, tool dispatch, retries and loop limits use the framework.
"""
import json

from langchain.agents.middleware import ModelCallLimitMiddleware,ModelRetryMiddleware,ToolCallLimitMiddleware,ToolRetryMiddleware,TodoListMiddleware
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel,ConfigDict,Field


class AnswerPart(BaseModel):
    model_config=ConfigDict(extra='forbid')
    text:str=Field(description='Requested explanation, comparison or answer. Include requested facts and prices when comparing earlier results. Omit only duplicate fresh inventory tables rendered for this current turn.')
    tool_call_ids:list[str]=Field(description='IDs of actual supporting tool calls, empty for general knowledge or user/memory evidence.')


class AsterAnswer(BaseModel):
    model_config=ConfigDict(extra='forbid')
    parts:list[AnswerPart]=Field(description='All requested answer parts. Return [] only if fresh canonical tool results fully answer this current request. Earlier tool results require the requested comparison or explanation here.')


class CanonicalAnswer(BaseModel):
    """A completed lookup is rendered once from actual provider records."""
    model_config=ConfigDict(extra='forbid')
    parts:list[AnswerPart]=Field(max_length=0,description='Canonical results fully answer this lookup. Return an empty array; do not repeat inventory.')


def native_limits(max_calls=24,max_searches=3):
    # Never retry booking, browser actuation or the multiplexed catalog tool:
    # a lost acknowledgement may represent a completed side effect.
    import httpx
    from openai import APIConnectionError,RateLimitError
    from langchain.agents.structured_output import StructuredOutputValidationError
    transient=(TimeoutError,httpx.ConnectError,httpx.ReadTimeout,APIConnectionError,RateLimitError)
    return [TodoListMiddleware(),ModelCallLimitMiddleware(run_limit=max_calls,exit_behavior='error'),
        ToolCallLimitMiddleware(tool_name='web_search',run_limit=max_searches,exit_behavior='continue'),
        ToolRetryMiddleware(tools=['retrieve_shared_memory'],max_retries=1,retry_on=transient,on_failure='error'),
        ModelRetryMiddleware(max_retries=1,retry_on=(*transient,StructuredOutputValidationError),on_failure='error')]


def pending_read_tool(context,messages):
    """Require native tool selection for an accepted, bounded data request.

    A memory excerpt or an assistant's earlier claim is not a tool result.
    Once this turn has attempted the requested read, its outcome belongs to
    the normal model/tool loop, including clarification and error handling.
    """
    from availability.capabilities import CAPABILITIES
    analysis=context.get('turn_analysis') or {};task=analysis.get('tool_task') or {}
    cap=CAPABILITIES.get(task.get('action'))
    if (not analysis.get('accepted') or context.get('completed_evidence_plan')
        or context.get('application_response') or context.get('travel_date_review')
        or (context.get('session_recall') or {}).get('read_only')):return None
    if (context.get('spending_task') or {}).get('required') and 'spending_aggregation' in (analysis.get('prediction') or {}).get('intents',[]):
        required={'native_tool':'aggregate_spending','action':'aggregate_spending'}
    elif task.get('bounded') and task.get('action_status')=='resolved' and cap and not cap.mutation:
        required={'native_tool':cap.name,'action':cap.name}
    else:return None
    current='aster-user-'+str(context['current_user_message']['id'])
    start=next((i for i in range(len(messages)-1,-1,-1) if getattr(messages[i],'id',None)==current),None)
    if start is None:return None
    returned={m.tool_call_id for m in messages[start+1:] if getattr(m,'type',None)=='tool'}
    for message in messages[start+1:]:
        for call in getattr(message,'tool_calls',[]) or []:
            if (call['name']==required['native_tool'] and call['id'] in returned):return None
    return required


def remote_specialist(role,delegate):
    """Native CompiledSubAgent boundary around the existing HTTP transport.

    Only the task description crosses this boundary. The owned gateway builds
    and validates the cited brief and scoped memory; parent state is not copied
    into the HTTP payload. Separate specialist processes and Temporal survive.
    """
    async def invoke(state):
        message=state['messages'][-1]
        try:
            data=json.loads(message.content)
            if not isinstance(data,dict) or not isinstance(data.get('queries'),list):raise ValueError('Missing queries')
            if set(data)-{'queries','monitor','deadline','watch_policy'}:raise ValueError('Unsupported task fields')
            if not data['queries']:raise ValueError('Empty queries')
            from langgraph.runtime import get_runtime
            result=await delegate(role,data['queries'],data.get('monitor',False),data.get('deadline',''),data.get('watch_policy','normal'),runtime=get_runtime())
        except (ValueError,TypeError,json.JSONDecodeError):
            result=json.dumps({'status':'invalid_task','message':'Send description as a JSON object with queries:[{domain,criteria,research_only(optional)}], monitor(optional), deadline(optional). Preserve all grounded parameters; omit unknown values.'})
        return {'messages':[AIMessage(content=result)]}
    return {'name':role,'mode':'isolated','description':('Own '+role+' research, availability or complex domain planning using local MCP tools. '
        'For simple catalog reads use dining_travel_tool directly. Send description as JSON: '
        '{"queries":[{"domain":"'+('dining' if role=='dining' else 'hotels')+'","criteria":{...},"research_only":true}],"monitor":false}. '
        'Include every known date, location, occupancy and constraint. Only explicitly requested inventory uses research_only=false. '
        'Never books. Gateway supplies the scoped conversation brief and memory; do not duplicate conversation or memory in description.'),
        'runnable':RunnableLambda(invoke,name=role+'_http_adapter')}


def answer_text(value,messages=()):
    if value is None:return None
    parsed=AsterAnswer.model_validate(value)
    actual={m.tool_call_id for m in messages if getattr(m,'type',None)=='tool' and getattr(m,'status','success')!='error'}
    return '\n\n'.join(part.text for part in parsed.parts if part.text.strip() and set(part.tool_call_ids)<=actual)


def local_answer(narrative,outcomes,context):
    """Presentation of actual tool records; no second agent or inference pass."""
    from .response_parts import additional_prose
    from .system1 import render_result
    canonical=[];seen=set();options=[];sources=[]
    for item in outcomes:
        result=item['result'];fresh=[]
        for row in result.get('records',[]):
            key=row.get('id') or json.dumps(row,sort_keys=True)
            if key in seen:continue
            seen.add(key);fresh.append(row)
        if fresh:
            canonical.append(render_result({**result,'records':fresh}));options.extend(fresh)
        elif not result.get('records'):
            canonical.append(render_result(result))
        sources.extend(result.get('sources',[]))
    group={'provenance':'local_catalog','results':[{'domain':'local','status':'completed','options':options}],
        'research':[],'response_sections':[]}
    extra=additional_prose(narrative,[group],keep_analysis=True)
    return '\n\n'.join([part for part in [extra,*canonical] if part])

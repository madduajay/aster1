"""Official LangChain MCP tools with authenticated per-invocation scope."""
import json
from langchain_mcp_adapters.tools import convert_mcp_tool_to_langchain_tool
from mcp.types import Tool
from .capabilities import CAPABILITIES
from .tool_schemas import schema
from .security import Security


def payload(value):
    """Read the adapter's native structured artifact or text content."""
    artifact=getattr(value,'artifact',None)
    if isinstance(artifact,dict) and artifact.get('structured_content') is not None:
        return artifact['structured_content']
    value=getattr(value,'content',value)
    if isinstance(value,list):value=''.join(v.get('text','') for v in value if isinstance(v,dict))
    if isinstance(value,str):
        try:return json.loads(value)
        except ValueError:return {'status':'error','message':value}
    return value if isinstance(value,dict) else {'status':'error'}


def tools(runtime,*,user=None):
    from personal_agent import config
    security=Security(runtime)
    async def authenticate(request,handler):
        scope=user
        if scope is None:
            invocation=getattr(request.runtime,'context',None)
            scope=getattr(invocation,'user_id',None)
        if not scope:raise PermissionError('MCP requires an authenticated invocation')
        arguments={k:v for k,v in request.args.items() if v is not None}
        if CAPABILITIES[request.name].mutation:
            from langgraph.types import interrupt
            invocation=getattr(request.runtime,'context',None)
            if invocation is None:raise PermissionError('Mutations require the approval workflow')
            decision=interrupt({'type':'local_catalog_action','action':{'operation':request.name,
                'summary':'Approve local demonstration '+request.name.replace('_',' '),
                'approval_reason':'Changes local demo records only; no supplier booking or charge.',
                'selected_options':[{'name':k,'value':str(v)} for k,v in arguments.items()]}})
            if decision!='approve':
                from mcp.types import CallToolResult,TextContent
                data={'status':'cancelled','message':'No local record was changed.'}
                return CallToolResult(content=[TextContent(type='text',text=json.dumps(data))],structuredContent=data)
            arguments['approval']=security.action_proof(scope,invocation.run_id,request.name,arguments)
        return await handler(request.override(headers=security.headers(scope),args=arguments))
    connection={'transport':'streamable_http','url':config.DINING_TRAVEL_MCP_URL}
    return [convert_mcp_tool_to_langchain_tool(None,Tool(name=cap.name,
        description=cap.description+' Local demonstration data, not live supplier inventory. Never invent missing criteria.',
        inputSchema=schema(cap.name)),connection=connection,server_name='dining_travel',
        tool_interceptors=[authenticate]) for cap in CAPABILITIES.values()]

"""Dining/Travel discovery and inventory through the unified MCP endpoint."""
import json
from pathlib import Path


from .security import Security


async def call_unified(runtime,user,tool,parameters,approval=None):
    from .execution import step
    with step(tool,'mcp',{'parameters':parameters,'service':'local_dining_travel'}) as observed:
        result=await _call(runtime,user,tool,parameters,approval)
        observed['result']=result
        return result


async def _call(runtime,user,tool,parameters,approval=None):
    from .native_mcp import tools,payload
    if tool=='list_capabilities':
        from .capabilities import CAPABILITIES
        return {'tools':[vars(c) for c in CAPABILITIES.values()],'web_search':False}
    selected=next(t for t in tools(runtime,user=user) if t.name==tool)
    # Approval is application-issued metadata and is never model-visible.
    if approval:
        from .security import Security
        from langchain_mcp_adapters.tools import convert_mcp_tool_to_langchain_tool
        from mcp.types import Tool
        from .tool_schemas import schema
        from personal_agent import config
        async def authorize(request,handler):
            return await handler(request.override(args={**request.args,'approval':approval},headers=Security(runtime).headers(user)))
        selected=convert_mcp_tool_to_langchain_tool(None,Tool(name=tool,description=selected.description,inputSchema=schema(tool)),
            connection={'transport':'streamable_http','url':config.DINING_TRAVEL_MCP_URL},tool_interceptors=[authorize])
    result=await selected.ainvoke({'type':'tool_call','id':'catalog-read','name':tool,'args':parameters})
    return payload(result)


class MCPDiscovery:
    """Compatibility with the specialist's existing structured evidence path."""
    def __init__(self,runtime,user=''):
        self.runtime=Path(runtime);self.user=user

    async def search(self,domain,criteria,focus='options',domains=None,*,user='',preference_context=None):
        tool={'dining':'dining_search_venues','hotels':'travel_search_hotels','flights':'travel_search_flights'}[domain]
        fields={k:v for k,v in criteria.items() if not k.startswith('_')}
        fields['limit']=min(100,criteria.get('_option_limit',100),fields.get('limit',5 if '_option_limit' not in criteria else 100))
        if criteria.get('_required_amenities'):fields['amenities']=criteria['_required_amenities']
        if preference_context:fields['preferences']=[{'text':n['text'],'memory_key':n.get('memory_key')} for n in preference_context.get('preferences',[])]
        if criteria.get('_hotel_anchor'):fields['near']=criteria['_hotel_anchor']
        if criteria.get('_placement'):fields['placement']=criteria['_placement']
        # Filters from memory are supplied as evidence to the provider adapter,
        # not invented as hard constraints or new current-task instructions.
        result=await call_unified(self.runtime,user or self.user,tool,fields)
        return record_evidence(result,domain)

    async def inventory(self,security,domain,arguments,user):
        tool={'dining':'dining_check_availability','hotels':'travel_search_rooms','flights':'travel_search_flights'}[domain]
        result=await call_unified(self.runtime,user,tool,arguments['criteria'])
        return inventory_result(result,domain,arguments['criteria'],arguments['query_id'])


def inventory_result(result,domain,parameters,query_id):
    """One evidence adapter for native main and specialist tool nodes."""
    options=result.get('records',[])
    return {**result,'query_id':query_id,'domain':domain,'criteria':parameters,
        'options':options,'available':result.get('available') if type(result.get('available')) is bool else bool(options),
        'provenance':'Provider '+result.get('provider','unconfigured')}


def record_evidence(result,domain):
    """Adapt original provider records without another extraction or lookup."""
    candidates=[]
    for row in result.get('records',[]):
        name=row.get('carrier') if domain=='flights' else row.get('name') or row.get('hotel') or row.get('venue')
        if not name:continue
        sources=row.get('source_urls',[]) or ([row['url']] if row.get('url') else [])
        candidates.append({**row,'name':name,'source_urls':sources,'provider_record_id':row.get('id'),
            'description':row.get('description',''),'evidence_quote':row.get('description',''),
            'stars':row.get('stars'),'connections':row.get('connections',[]),
            'route_verified':domain=='flights' and bool(row.get('origin_airport') and row.get('destination_airport')),
            **({'pool_status':'confirmed','pool_evidence':'Local catalog record includes swimming_pool.',
                'pool_source_verification':{'verified':True,'data_mode':'local_demo'}} if 'swimming_pool' in row.get('amenities',[]) else {})})
    sources={s['url']:s for s in result.get('sources',[]) if s.get('url')}
    for row in candidates:
        for url in row['source_urls']:sources.setdefault(url,{'url':url,'title':row['name']})
    return {**result,'candidates':candidates,'sources':list(sources.values()),
        'record_generation':{'backend':'provider_mcp','research_calls':0,'post_research_extraction_calls':0},
        'validation_policy':'provider-record-v1'}


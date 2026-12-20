"""Dining/Travel discovery and inventory through the unified MCP endpoint."""
import json
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .security import Security


async def call_unified(runtime,user,tool,parameters,approval=None):
    from .execution import step
    with step(tool,'mcp',{'parameters':parameters,'service':'local_dining_travel'}) as observed:
        result=await _call(runtime,user,tool,parameters,approval)
        observed['result']=result
        return result


async def _call(runtime,user,tool,parameters,approval=None):
    from personal_agent import config
    security=Security(runtime)
    async with httpx.AsyncClient(headers=security.headers(user),timeout=25,trust_env=False) as http:
        async with streamable_http_client(config.DINING_TRAVEL_MCP_URL,http_client=http) as (read,write,_):
            async with ClientSession(read,write) as session:
                arguments={} if tool=='list_capabilities' else {'parameters':parameters}
                if approval:arguments['approval']=approval
                await session.initialize();result=await session.call_tool(tool,arguments)
                if result.isError:raise ValueError('Dining/Travel MCP tool failed')
                return result.structuredContent or json.loads(next(c.text for c in result.content if c.type=='text'))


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
        options=result.get('records',[])
        return {**result,'query_id':arguments['query_id'],'domain':domain,'criteria':arguments['criteria'],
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


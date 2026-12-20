import json
import pytest,httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from availability.unified_mcp import create_app
from availability.local_tools import LocalTools
from availability.local_catalog import LocalCatalog
from availability.catalog_cities import cities
from availability.security import Security


async def test_mcp_lists_and_executes_local_tools_with_authenticated_user_context(tmp_path):
    catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=cities()[:2]);broker=LocalTools(tmp_path,catalog=catalog)
    app=create_app(tmp_path,broker);base='http://127.0.0.1:55475'
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=base) as denied:
            assert (await denied.post('/mcp/',json={})).status_code==401
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),headers=Security(tmp_path).headers('user-one'),base_url=base) as http:
            async with streamable_http_client(base+'/mcp/',http_client=http) as (read,write,_):
                async with ClientSession(read,write) as session:
                    await session.initialize();tools=await session.list_tools()
                    assert len(tools.tools)>=35
                    room=next(t for t in tools.tools if t.name=='travel_search_rooms')
                    assert 'parameters' not in room.inputSchema['properties']
                    assert room.inputSchema['properties']['destination']['type']=='string'
                    assert 'rooms' in room.inputSchema['required']
                    result=await session.call_tool('dining_search_venues',{'location':'New York','cuisine':'Indian'})
                    body=result.structuredContent or json.loads(next(c.text for c in result.content if c.type=='text'))
                    assert not result.isError and body['records'] and body['data_mode']=='local_demo'
                    assert all('Indian' in r['cuisine'] for r in body['records'])
                    result=await session.call_tool('travel_search_rooms',{'destination':'New York'})
                    assert result.isError # Typed MCP contract rejects incomplete room requests before execution.

"""Real MCP SDK over in-process streams, using Aster's actual Company tools.

This checks protocol/tool compatibility; it is not REST auth, remote MCP, or an
end-to-end subagent delegation test.
"""
import asyncio
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from availability.company import Stock,add_tools
from availability.security import Security


async def test_real_company_mcp_schema_execution_and_error(tmp_path):
    stock=Stock(tmp_path/'company.sqlite','dining',Security(tmp_path))
    server=FastMCP('isolated-eval-company');add_tools(server,stock)
    async with asyncio.timeout(10):
        async with create_connected_server_and_client_session(server) as client:
            listing=await client.list_tools()
            assert {'search_dining','watch_dining','cancel_dining'}=={t.name for t in listing.tools}
            response=await client.call_tool('search_dining',{'query_id':'eval-query','criteria':{
                'venue':'Synthetic Bistro','location':'Phoenix','date':'2030-12-20','party_size':2}})
            assert not response.isError
            assert 'Synthetic Bistro' in str(response.content)
            # Persisted state is separate from the MCP response text.
            row=stock.store.one('SELECT result FROM inventory WHERE id=?',('eval-query',))
            assert row and 'Synthetic Bistro' in row['result']
            error=await client.call_tool('search_dining',{'query_id':'bad','criteria':{}})
            assert error.isError

"""Render the proposed Amex MCP memory transport on the system overview."""
import asyncio
import build_aster_target_architecture as architecture

architecture.WIDTH=2400
architecture.HEIGHT=1530
architecture.STEM='aster-system-amex-mcp-memory-4800x3060-v9'

if __name__=='__main__':
    architecture.S.clear()
    asyncio.run(architecture.render(architecture.build(include_details=False,mcp_memory=True)))

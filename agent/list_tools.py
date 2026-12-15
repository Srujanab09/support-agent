import asyncio
import os

from langchain_mcp_adapters.client import MultiServerMCPClient


async def main():
    client = MultiServerMCPClient(
        {'fleet': {'url': os.getenv('MCP_URL', 'http://localhost:8080/mcp'), 'transport': 'streamable_http'}}
    )
    for tool in await client.get_tools():
        print(tool.name, tool.args)


asyncio.run(main())
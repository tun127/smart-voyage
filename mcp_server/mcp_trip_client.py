"""通过 MCP 调用旅游团语义搜索。"""

import asyncio
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    url = "http://127.0.0.1:8003/mcp"
    arguments = {"query_text": "想体验地地道道的老北京风味", "city": "北京"}

    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("query_tour_group", arguments=arguments)
            print(json.dumps(result.structuredContent, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())

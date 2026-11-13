import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


params = {
    "city":'上海',
    'start_date':'2026-11-14',
    'end_date':'2026-11-14'

}
async def main():
    async with streamablehttp_client("http://127.0.0.1:8012/mcp") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("query_weather", arguments=params)
            print(result.structuredContent)


if __name__ == "__main__":
    asyncio.run(main())
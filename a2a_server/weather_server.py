"""通过 A2A 接收天气问题，再由 LangChain Agent 调用天气 MCP。"""

import asyncio
import os
from datetime import datetime, timedelta, timezone

from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from python_a2a import A2AServer, AgentCard, AgentSkill, TaskState, TaskStatus, run_server

from a2a_server.mcp_agent import MCPAgentServer
from config import config
from logger import logger

HOST = "127.0.0.1"
A2A_PORT = 5005
MCP_PORT = int(os.getenv("WEATHER_MCP_PORT", "8012"))
MCP_URL = f"http://{HOST}:{MCP_PORT}/mcp"

agent_card = AgentCard(
    name="WeatherQueryAssistant",
    description="接收自然语言问题并查询城市天气",
    url=f"http://{HOST}:{A2A_PORT}",
    skills=[AgentSkill(
        id="query_weather",
        name="天气查询",
        description="查询指定城市和日期的天气",
        examples=["查北京明天的天气"],
    )],
)


async def query_weather(question: str) -> str:
    client = MultiServerMCPClient({
        "weather": {"url": MCP_URL, "transport": "streamable_http"},
    })
    tools = await client.get_tools()
    model = ChatOpenAI(
        model=config.model_name,
        base_url=config.base_url,
        api_key=config.api_key,
        temperature=0,
        timeout=120,
        max_retries=0,
    )
    today = datetime.now(timezone(timedelta(hours=8))).date()
    agent = create_agent(
        model=model,
        tools=tools,
        system_prompt=(
            f"你是天气助手。今天是北京时间 {today}。"
            "用户给出城市和日期后，调用 query_weather 查询；单日查询的起止日期相同。"
            "缺少城市或日期就请用户补充。只根据工具结果回答，不编造天气。"
        ),
    )
    result = await agent.ainvoke({"messages": [{"role": "user", "content": question}]})
    return MCPAgentServer.extract_answer(result["messages"])


class WeatherQueryServer(A2AServer):
    def __init__(self):
        super().__init__(agent_card=agent_card)

    def handle_task(self, task):
        content = (task.message or {}).get("content", {})
        question = content.get("text", "") if isinstance(content, dict) else ""
        if not isinstance(question, str) or not question.strip():
            task.status = TaskStatus(
                state=TaskState.INPUT_REQUIRED,
                message={"role": "agent", "content": {
                    "type": "text", "text": "请用文字描述你想查询的天气。",
                }},
            )
            return task
        try:
            answer = asyncio.run(query_weather(question.strip()))
        except Exception as exc:
            logger.error("天气 Agent 调用失败：%s", type(exc).__name__)
            task.status = TaskStatus(
                state=TaskState.FAILED,
                message={"role": "agent", "content": {
                    "type": "text", "text": "天气查询失败，请检查模型和天气 MCP 服务。",
                }},
            )
            return task

        task.artifacts = [{"parts": [{"type": "text", "text": answer}]}]
        task.status = TaskStatus(state=TaskState.COMPLETED)
        return task


if __name__ == "__main__":
    run_server(WeatherQueryServer(), host=HOST, port=A2A_PORT)

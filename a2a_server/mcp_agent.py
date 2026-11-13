"""票务、行程和攻略 A2A 服务共用的任务处理。"""

import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from langchain.agents import create_agent
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from python_a2a import A2AServer, TaskState, TaskStatus

from config import config
from logger import logger

HOST = "127.0.0.1"


class MCPAgentServer(A2AServer):
    allowed_tools: set[str] | None = None

    def __init__(self, agent_card, mcp_url, instructions):
        super().__init__(agent_card=agent_card)
        self.mcp_url = mcp_url
        self.instructions = instructions

    async def answer(self, question: str, *, read_only=False) -> str:
        client = MultiServerMCPClient({
            "backend": {"url": self.mcp_url, "transport": "streamable_http"},
        })
        tools = await client.get_tools()
        if self.allowed_tools is not None:
            tools = [tool for tool in tools if tool.name in self.allowed_tools]
        if read_only:
            tools = [tool for tool in tools if tool.name.startswith("query_")]
        local = urlsplit(config.base_url)
        options = {"reasoning_effort": "none"} if local.hostname in {"localhost", "127.0.0.1"} and local.port == 11434 else {}
        model = ChatOpenAI(
            model=config.model_name,
            base_url=config.base_url,
            api_key=config.api_key,
            temperature=0,
            timeout=120,
            max_retries=0,
            **options,
        )
        today = datetime.now(timezone(timedelta(hours=8))).date()
        agent = create_agent(
            model=model,
            tools=tools,
            system_prompt=(
                f"今天是北京时间 {today}。{self.instructions}"
                "缺少工具必填参数时请用户补充；不要编造参数或结果。"
                "只查询时不要调用预订工具。所有预订都只是模拟，不会下单、扣库存或付款。"
                "用户明确要求选择有票车次并模拟预订时，先查询，再根据实际结果选择并调用模拟预订工具。"
                "没有查到可售座席就不要编造车次。只有预订工具返回成功才能声称模拟预订成功。"
                "接口未提供价格不等于无票。当前工具未筛选指定车次时，不得声称已核实该指定车次无票。"
                "结束时必须给出面向用户的文字答复。"
            ),
        )
        result = await agent.ainvoke({"messages": [{"role": "user", "content": question}]})
        return self.extract_answer(result["messages"])

    @staticmethod
    def extract_answer(messages):
        last = messages[-1] if messages else None
        if last is not None and last.type == "ai" and last.text.strip() and not getattr(last, "tool_calls", []):
            return last.text.strip()
        # 不重新执行工具，尤其不能因文字回复为空而重复模拟预订。
        results = [f"工具 {msg.name or 'unknown'} 返回：{msg.text}" for msg in messages
                   if msg.type == "tool" and msg.text.strip()]
        logger.warning("Agent 未生成最终文字；已返回的工具结果数：%s", len(results))
        if results:
            return "Agent 未生成最终说明，以下为已执行工具的原始结果；不得推断未执行的操作已成功。\n" + "\n".join(results)
        raise ValueError("Agent 未返回文字或工具结果")

    def handle_task(self, task):
        content = (task.message or {}).get("content", {})
        question = content.get("text", "") if isinstance(content, dict) else ""
        if not isinstance(question, str) or not question.strip():
            task.status = TaskStatus(
                state=TaskState.INPUT_REQUIRED,
                message={"role": "agent", "content": {"type": "text", "text": "请用文字描述你的需求。"}},
            )
            return task

        try:
            options = {"read_only": True} if (task.metadata or {}).get("read_only") is True else {}
            answer = asyncio.run(self.answer(question.strip(), **options))
            if not answer.strip():
                raise ValueError("Agent 返回空答案")
        except Exception as exc:
            logger.error("%s 调用失败：%s", self.agent_card.name, type(exc).__name__)
            task.status = TaskStatus(
                state=TaskState.FAILED,
                message={"role": "agent", "content": {
                    "type": "text", "text": "处理失败，请检查本地模型和对应的 MCP 服务。",
                }},
            )
            return task

        task.artifacts = [{"parts": [{"type": "text", "text": answer}]}]
        task.status = TaskStatus(state=TaskState.COMPLETED)
        return task

"""通过 A2A 接收票务问题，调用票务 MCP。"""

import os

from python_a2a import AgentCard, AgentSkill, run_server

from a2a_server.mcp_agent import HOST, MCPAgentServer

A2A_PORT = 5006
MCP_PORT = int(os.getenv("TICKET_MCP_PORT", "8001"))
MCP_URL = f"http://{HOST}:{MCP_PORT}/mcp"

agent_card = AgentCard(
    name="TicketAssistant",
    description="查询火车票、机票和演唱会门票，并支持模拟预订",
    url=f"http://{HOST}:{A2A_PORT}",
    skills=[
        AgentSkill(id="query_train", name="查火车票", description="按城市、日期和可选座席查询火车票"),
        AgentSkill(id="query_flight", name="查机票", description="按城市、日期和可选舱位查询机票"),
        AgentSkill(id="query_concert", name="查演唱会票", description="按城市、艺人和日期查询门票"),
        AgentSkill(id="order_train", name="模拟订火车票", description="模拟预订指定车次和座席"),
        AgentSkill(id="order_flight", name="模拟订机票", description="模拟预订指定航班和舱位"),
        AgentSkill(id="order_concert", name="模拟订演唱会票", description="模拟预订指定演唱会门票"),
    ],
)


class TicketQueryServer(MCPAgentServer):
    def __init__(self):
        super().__init__(
            agent_card,
            MCP_URL,
            "你是票务助手。根据用户的需求选择火车票、机票或演唱会工具；根据工具返回解释结果。",
        )


if __name__ == "__main__":
    run_server(TicketQueryServer(), host=HOST, port=A2A_PORT)

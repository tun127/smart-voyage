"""通过 A2A 接收行程问题，调用行程 MCP。"""

import os

from python_a2a import AgentCard, AgentSkill, run_server

from a2a_server.mcp_agent import HOST, MCPAgentServer

A2A_PORT = 5007
MCP_PORT = int(os.getenv("TRIP_MCP_PORT", "8003"))
MCP_URL = f"http://{HOST}:{MCP_PORT}/mcp"

agent_card = AgentCard(
    name="TripAssistant",
    description="查询租车、旅游团和旅行保险，并支持模拟预订",
    url=f"http://{HOST}:{A2A_PORT}",
    skills=[
        AgentSkill(id="query_car_rental", name="查租车", description="按取还车地点和日期查询车型"),
        AgentSkill(id="query_tour_group", name="查旅游团", description="按旅行需求和可选城市搜索旅游团"),
        AgentSkill(id="query_insurance", name="查旅行保险", description="按可选类型查询旅行保险"),
        AgentSkill(id="order_car_rental", name="模拟租车", description="模拟预订指定日期的车辆"),
        AgentSkill(id="order_tour_group", name="模拟报团", description="模拟报名指定的旅游团"),
        AgentSkill(id="order_insurance", name="模拟购买旅行保险", description="模拟购买指定类型的旅行保险"),
    ],
)


class TripQueryServer(MCPAgentServer):
    allowed_tools = {skill.id for skill in agent_card.skills}

    def __init__(self):
        super().__init__(
            agent_card,
            MCP_URL,
            "你是行程助手。根据用户的需求选择租车、旅游团或旅行保险工具。"
            "搜索旅游团时，把用户的偏好交给 query_tour_group，城市没有给出时可以不填。",
        )


if __name__ == "__main__":
    run_server(TripQueryServer(), host=HOST, port=A2A_PORT)

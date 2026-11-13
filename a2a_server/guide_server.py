"""专门生成城市攻略的 A2A 服务。"""

import os

from python_a2a import AgentCard, AgentSkill, run_server

from a2a_server.mcp_agent import HOST, MCPAgentServer

A2A_PORT = 5008
MCP_PORT = int(os.getenv("TRIP_MCP_PORT", "8003"))

agent_card = AgentCard(
    name="GuideAssistant",
    description="读取城市旅游资料，按用户指定天数生成自由行攻略",
    url=f"http://{HOST}:{A2A_PORT}",
    skills=[
        AgentSkill(id="query_travel_guide", name="查城市攻略", description="查询景点、活动和交通资料，并按天安排游玩建议"),
    ],
)


class GuideQueryServer(MCPAgentServer):
    allowed_tools = {"query_travel_guide"}

    def __init__(self):
        super().__init__(
            agent_card,
            f"http://{HOST}:{MCP_PORT}/mcp",
            "你是自由行攻略助手。目的地明确时必须先用 query_travel_guide 查询资料，"
            "city 只传实际城市名称，不带天数或攻略要求。只缺绝对日期时可以直接安排。"
            "用户指定 N 日游时，给出第 1 天到第 N 天的逐日建议，每天列景点和安排理由。"
            "同一天优先安排同一区域的景点；除非用户要求，不额外推荐旅游团、租车或保险。"
            "保留资料来源名称和链接，明确逐日安排是建议。"
            "资料查不到时说明，不能把未核实的票价、开放时间、路程或内容当成已查到的数据。",
        )


if __name__ == "__main__":
    run_server(GuideQueryServer(), host=HOST, port=A2A_PORT)

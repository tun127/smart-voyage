"""固定样例实现；替换模型和远程 Agent，保留真实主控与会话流程。"""

import json

from langchain_core.messages import AIMessage

from chat_service import ChatService


def plan(intent=None, query="", message="", follow=False):
    return AIMessage(content=json.dumps({
        "requests": [{"intent": intent, "query": query}] if intent else [],
        "message": message,
        "continue_after_results": follow,
    }, ensure_ascii=False))


class DemoModel:
    async def ainvoke(self, messages):
        system, question = messages[0][1], messages[-1][1]
        if "回复编辑" in system:
            body = json.loads(question)
            return AIMessage(content="**演示数据**\n\n" + "\n\n".join(body["results"]))
        if "只判断用户明确指定的后续条件" in system:
            body = json.loads(question)
            if any("小雨" in item["result"] for item in body["previous"]):
                return plan("tour_group", "查武汉室内旅游团")
            return plan(message="天气条件未触发，无需查询室内活动。")
        if "天气" in question or (question.strip("？?。 ") in {"后天呢", "明天呢"} and any(
            "天气" in text for _, text in messages[1:-1]
        )):
            day = "后天" if "后天" in question else "明天"
            return plan("weather", f"查武汉{day}天气", follow="下雨" in question and "室内" in question)
        if "火车" in question or "车票" in question or "二等座" in question:
            return plan("train", question)
        if "室内" in question or "旅游团" in question:
            return plan("tour_group", question)
        return plan(message="演示模式支持武汉天气、二等座火车票及武汉室内行程，请试试首页示例。")


class DemoChatService(ChatService):
    def __init__(self):
        super().__init__(model=DemoModel())

    async def _call_agent_intent(self, request, *, read_only=False):
        if request.intent == "weather":
            if "后天" in request.query:
                return "武汉后天晴，气温 15–23°C。"
            return "武汉明天小雨，气温 11–20°C，出门建议带伞。"
        if request.intent == "tour_group":
            return "室内行程示例：湖北省博物馆 → 湖北美术馆。参观安排以场馆实际公告为准。"
        return "火车票样例：示例车次 G89，08:55 出发，二等座有票。演示模式不执行模拟预订。"

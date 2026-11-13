import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from python_a2a import AgentNetwork, Task, TaskState, TaskStatus

from chat_service import ChatService


def route(*requests, message=""):
    return json.dumps({
        "requests": [{"intent": intent, "query": query} for intent, query in requests],
        "message": message,
    }, ensure_ascii=False)


def agent_answer(text, state=TaskState.COMPLETED):
    task = Task(status=TaskStatus(state=state))
    if state == TaskState.COMPLETED:
        task.artifacts = [{"parts": [{"type": "text", "text": text}]}]
    else:
        task.status.message = {"role": "agent", "content": {"type": "text", "text": text}}
    return Mock(send_task_async=AsyncMock(return_value=task))


class TestChatService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.model = Mock(ainvoke=AsyncMock())
        self.network = AgentNetwork(name="test-routing")
        self.service = ChatService(model=self.model, agent_network=self.network)
        self.service.summarize_answer = AsyncMock(side_effect=lambda question, answers: "\n\n".join(answers))

    async def test_routes_two_independent_intents_and_preserves_query(self):
        output = route(("weather", "查成都天气"), ("train", "查北京到成都的二等座"))
        self.model.ainvoke.return_value = AIMessage(content="```json\n" + output + "\n```")
        weather = agent_answer("成都晴")
        ticket = agent_answer("G89 二等座")
        trip = agent_answer("不应被调用")
        self.network.add("WeatherQueryAssistant", weather)
        self.network.add("TicketAssistant", ticket)
        self.network.add("TripAssistant", trip)

        result = await self.service.chat("查成都天气和去成都的火车票")

        self.assertEqual(result, "【天气】成都晴\n\n【火车票】G89 二等座")
        self.model.ainvoke.assert_awaited_once()
        for client, query in [(weather, "查成都天气"), (ticket, "查北京到成都的二等座")]:
            client.send_task_async.assert_awaited_once()
            self.assertEqual(client.send_task_async.await_args.args[0].message["content"]["text"], query)
        trip.send_task_async.assert_not_awaited()

    async def test_city_guide_routes_to_guide_agent_not_general_trip_agent(self):
        self.model.ainvoke.return_value = AIMessage(content=route(("city_guide", "制定北京三日游攻略")))
        guide = agent_answer("北京三日游")
        trip = agent_answer("不应调用")
        self.network.add("GuideAssistant", guide)
        self.network.add("TripAssistant", trip)

        self.assertIn("北京三日游", await self.service.chat("三天怎么玩北京"))
        self.assertEqual(guide.send_task_async.await_args.args[0].message["content"]["text"], "制定北京三日游攻略")
        trip.send_task_async.assert_not_awaited()

    async def test_creates_client_only_for_selected_agent(self):
        self.model.ainvoke.return_value = AIMessage(content=route(("insurance", "查综合型保险")))
        trip = agent_answer("综合型保险 99 元")

        with patch("chat_service.A2AClient", return_value=trip) as factory:
            result = await self.service.chat("查综合型保险")

        self.assertEqual(result, "【保险】综合型保险 99 元")
        factory.assert_called_once_with("http://127.0.0.1:5007", timeout=300)
        self.assertIs(self.network.get_agent("TripAssistant"), trip)

    async def test_clarification_and_bad_routes_do_not_dispatch(self):
        trip = agent_answer("不应被调用")
        self.network.add("TripAssistant", trip)
        cases = [
            (route(message="你想查询哪座城市的天气？"), "你想查询哪座城市的天气？"),
            (route(("unknown", "查其他业务")), "没能识别"),
            (route(("insurance", " ")), "没能识别"),
            (route(("insurance", "查保险"), message="请补充信息"), "没能识别"),
            ("不是 JSON", "没能识别"),
        ]
        with patch("chat_service.A2AClient") as factory:
            for output, expected in cases:
                with self.subTest(output=output):
                    self.model.ainvoke.return_value = AIMessage(content=output)
                    self.assertIn(expected, await self.service.chat("测试请求"))
            factory.assert_not_called()
        trip.send_task_async.assert_not_awaited()

    async def test_offline_agent_does_not_erase_other_results(self):
        self.model.ainvoke.return_value = AIMessage(content=route(
            ("weather", "查北京天气"), ("insurance", "查综合型保险"),
        ))
        weather = Mock(send_task_async=AsyncMock(side_effect=ConnectionError("内部错误")))
        self.network.add("WeatherQueryAssistant", weather)
        self.network.add("TripAssistant", agent_answer("综合型保险 99 元"))

        with self.assertLogs("SmartVoyage", level="WARNING"):
            result = await self.service.chat("查北京天气和综合型保险")

        self.assertIn("【天气】暂时无法连接", result)
        self.assertIn("【保险】综合型保险 99 元", result)
        self.assertNotIn("内部错误", result)

    async def test_preserves_agent_follow_up(self):
        self.model.ainvoke.return_value = AIMessage(content=route(("train", "查火车票")))
        self.network.add("TicketAssistant", agent_answer("请补充出发日期。", TaskState.INPUT_REQUIRED))
        self.assertEqual(await self.service.chat("查火车票"), "【火车票】请补充出发日期。")


class TestSummary(unittest.IsolatedAsyncioTestCase):
    async def test_summary_receives_question_and_all_results(self):
        model = Mock(ainvoke=AsyncMock(return_value=AIMessage(content="武汉明天小雨，11–20℃。")))
        service = ChatService(model=model)
        answers = ["天气：小雨，11–20℃", "车票：G89 100元"]
        result = await service.summarize_answer("天气和车票？", answers)
        self.assertEqual(result, "武汉明天小雨，11–20℃。")
        payload = json.loads(model.ainvoke.await_args.args[0][1][1])
        self.assertEqual(payload, {"question": "天气和车票？", "results": answers})

    async def test_failure_or_empty_reply_preserves_original(self):
        for response in [AIMessage(content=" "), RuntimeError("unavailable")]:
            model = Mock(ainvoke=AsyncMock())
            if isinstance(response, Exception):
                model.ainvoke.side_effect = response
            else:
                model.ainvoke.return_value = response
            self.assertEqual(await ChatService(model=model).summarize_answer("查询", ["无数据", "请补充日期"]), "无数据\n\n请补充日期")

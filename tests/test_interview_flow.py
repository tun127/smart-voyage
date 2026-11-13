import json
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from python_a2a import AgentNetwork, Task, TaskState, TaskStatus
from python_a2a.server.http import create_flask_app

from a2a_server.ticket_server import TicketQueryServer
from api_server import create_app
from chat_service import ChatService
from demo_mode import DemoChatService, plan


class TestConditionalQueries(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_followup_gets_previous_result(self):
        weather = AsyncMock()
        trip = AsyncMock()

        def completed(text):
            return Task(status=TaskStatus(state=TaskState.COMPLETED),
                        artifacts=[{"parts": [{"text": text}]}])

        weather.send_task_async.return_value = completed("武汉明天小雨")
        trip.send_task_async.return_value = completed("博物馆活动")
        network = AgentNetwork(name="test")
        network.add("WeatherQueryAssistant", weather)
        network.add("TripAssistant", trip)
        model = AsyncMock()
        model.ainvoke.side_effect = [
            plan("weather", "查武汉明天天气", follow=True),
            plan("tour_group", "查武汉室内旅游团"),
            AIMessage(content="武汉明天小雨，可以考虑博物馆活动。"),
        ]
        service = ChatService(model=model, agent_network=network)
        answer = await service.chat("武汉明天下雨就查室内旅游团")
        self.assertIn("博物馆", answer)
        self.assertIn("小雨", model.ainvoke.await_args_list[1].args[0][-1][1])
        for agent in (weather, trip):
            agent.send_task_async.assert_awaited_once()
            self.assertIs(agent.send_task_async.await_args.args[0].metadata["read_only"], True)
        self.assertEqual([e["type"] for e in service.memory.entity_history], ["weather", "tour_group"])

    async def test_invalid_continuation_stops_and_keeps_original_result(self):
        model = AsyncMock()
        model.ainvoke.side_effect = [
            plan("weather", "查武汉天气", follow=True),
            plan("weather", "重复查武汉天气", follow=True),
        ]
        service = ChatService(model=model)
        service._call_agent_intent = AsyncMock(return_value="武汉小雨")
        service.summarize_answer = AsyncMock(side_effect=lambda _, results: " / ".join(results))
        self.assertIn("武汉小雨", await service.chat("如果下雨就找团"))
        service._call_agent_intent.assert_awaited_once()

    async def test_greeting_no_model_call_and_format_retry_runs_no_tools(self):
        model = AsyncMock()
        model.ainvoke.side_effect = [AIMessage(content="格式错误"), plan(message="我主要处理旅行相关问题。")]
        service = ChatService(model=model)
        service._call_agent_intent = AsyncMock()
        self.assertIn("你好", await service.chat("你好！"))
        model.ainvoke.assert_not_awaited()
        self.assertIn("旅行", await service.chat("给我写一道数学题"))
        self.assertEqual(model.ainvoke.await_count, 2)
        service._call_agent_intent.assert_not_awaited()

    async def test_read_only_excludes_orders_from_agent_tools(self):
        from types import SimpleNamespace
        server = TicketQueryServer()
        tools = [SimpleNamespace(name=name) for name in ("query_train", "order_train")]
        with patch("a2a_server.mcp_agent.MultiServerMCPClient") as client, patch(
            "a2a_server.mcp_agent.ChatOpenAI"
        ), patch("a2a_server.mcp_agent.create_agent") as create:
            client.return_value.get_tools = AsyncMock(return_value=tools)
            create.return_value.ainvoke = AsyncMock(return_value={"messages": [AIMessage(content="查询完成")]})
            await server.answer("查票", read_only=True)
            self.assertEqual([tool.name for tool in create.call_args.kwargs["tools"]], ["query_train"])


    async def test_guide_only_receives_guide_tool(self):
        from types import SimpleNamespace
        from a2a_server.guide_server import GuideQueryServer

        tools = [SimpleNamespace(name=name) for name in ("query_travel_guide", "query_car_rental", "order_tour_group")]
        with patch("a2a_server.mcp_agent.MultiServerMCPClient") as client, patch(
            "a2a_server.mcp_agent.ChatOpenAI"
        ), patch("a2a_server.mcp_agent.create_agent") as create:
            client.return_value.get_tools = AsyncMock(return_value=tools)
            create.return_value.ainvoke = AsyncMock(return_value={"messages": [AIMessage(content="北京三日游")]})
            self.assertEqual(await GuideQueryServer().answer("制定北京三日游攻略"), "北京三日游")
            self.assertEqual([tool.name for tool in create.call_args.kwargs["tools"]], ["query_travel_guide"])


class TestInterviewDemo(unittest.TestCase):
    def test_read_only_survives_a2a_http(self):
        agent = TicketQueryServer()
        task = Task(message={"role": "user", "content": {"type": "text", "text": "只查票"}},
                    metadata={"read_only": True})
        with patch.object(agent, "answer", new=AsyncMock(return_value="查询完成")) as call:
            response = create_flask_app(agent).test_client().post("/tasks/send", json=task.to_dict())
        self.assertEqual(response.status_code, 200)
        call.assert_awaited_once_with("只查票", read_only=True)

    def test_demo_rain_sun_and_session_isolation(self):
        with TestClient(create_app(DemoChatService(), demo=True), base_url="http://127.0.0.1") as client:
            self.assertTrue(client.get("/api/agents").json()["demo"])
            sid = client.post("/api/sessions").json()["id"]
            for day, include_tour in [("明天", True), ("后天", False)]:
                stream = client.post("/api/chat/stream", json={
                    "session_id": sid, "message": f"查武汉{day}的天气，如果下雨就找室内旅游团",
                }).text
                reply = json.loads(stream.strip().splitlines()[-1][6:])
                self.assertIn("演示数据", reply["message"])
                self.assertEqual("博物馆" in reply["message"], include_tour)
                if include_tour:
                    rainy_places = reply["places"]
                    self.assertEqual([place["name"] for place in rainy_places], ["湖北省博物馆", "湖北美术馆"])
                else:
                    self.assertNotIn("places", reply)
            messages = client.get("/api/memory", params={"session_id": sid}).json()["data"]["messages"]
            self.assertEqual(len(messages), 4)
            self.assertEqual(messages[1]["places"], rainy_places)
            self.assertNotIn("places", messages[0])
            self.assertNotIn("places", messages[3])
            other = client.post("/api/sessions").json()["id"]
            self.assertFalse(client.get("/api/memory", params={"session_id": other}).json()["data"]["messages"])

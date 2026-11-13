import os
import socket
import unittest
from unittest.mock import AsyncMock, patch

from python_a2a import A2AClient, Task, TaskState
from python_a2a.server.http import create_flask_app

from a2a_server import guide_server, ticket_server, trip_server, weather_server


def make_task(text):
    return Task(message={"role": "user", "content": {"type": "text", "text": text}})


class TestA2AServers(unittest.TestCase):
    def test_agent_cards(self):
        cases = [
            (weather_server.WeatherQueryServer, "WeatherQueryAssistant", 5005, [
                "query_weather",
            ]),
            (ticket_server.TicketQueryServer, "TicketAssistant", 5006, [
                "query_train", "query_flight", "query_concert",
                "order_train", "order_flight", "order_concert",
            ]),
            (trip_server.TripQueryServer, "TripAssistant", 5007, [
                "query_car_rental", "query_tour_group", "query_insurance",
                "order_car_rental", "order_tour_group", "order_insurance",
            ]),
            (guide_server.GuideQueryServer, "GuideAssistant", 5008, ["query_travel_guide"]),
        ]
        for server_class, name, port, skills in cases:
            with self.subTest(agent=name):
                client = create_flask_app(server_class()).test_client()
                response = client.get("/.well-known/agent.json")
                self.assertEqual(response.status_code, 200)
                card = response.get_json()
                self.assertEqual(card["name"], name)
                self.assertEqual(card["url"], f"http://127.0.0.1:{port}")
                self.assertCountEqual([skill["id"] for skill in card["skills"]], skills)

    def test_send_task_returns_answer_in_artifacts(self):
        cases = [
            (weather_server.WeatherQueryServer(), weather_server, "query_weather",
             "北京天气怎么样？", "北京天气晴。"),
            (ticket_server.TicketQueryServer(), ticket_server.TicketQueryServer, "answer",
             "查北京到成都的火车票", "北京到成都查到了二等座。"),
            (trip_server.TripQueryServer(), trip_server.TripQueryServer, "answer",
             "查综合型保险", "查到了综合型保险。"),
        ]
        for server, target, method, question, expected in cases:
            with self.subTest(agent=server.agent_card.name):
                client = create_flask_app(server).test_client()
                task = make_task(question)
                # 仅替换下游查询；HTTP 路由和 handle_task 都执行真实代码。
                with patch.object(target, method, new=AsyncMock(return_value=expected)) as answer:
                    response = client.post("/tasks/send", json=task.to_dict())
                self.assertEqual(response.status_code, 200)
                result = response.get_json()
                self.assertEqual(result["id"], task.id)
                self.assertEqual(result["status"]["state"], TaskState.COMPLETED.value)
                self.assertEqual(result["artifacts"][0]["parts"][0]["text"], expected)
                answer.assert_awaited_once_with(question)

    def test_blank_or_non_text_request_needs_input(self):
        weather = weather_server.WeatherQueryServer()
        ticket = ticket_server.TicketQueryServer()
        trip = trip_server.TripQueryServer()
        for server, target, method in [
            (weather, weather_server, "query_weather"), (ticket, ticket, "answer"), (trip, trip, "answer"),
        ]:
            for content in ({}, {"text": "   "}, {"text": 123}, None, "unsupported"):
                with self.subTest(agent=server.agent_card.name, content=content):
                    task = Task(message={"role": "user", "content": content})
                    with patch.object(target, method, new=AsyncMock()) as answer:
                        result = server.handle_task(task)
                    self.assertEqual(result.status.state, TaskState.INPUT_REQUIRED)
                    self.assertTrue(result.status.message["content"]["text"])
                    self.assertFalse(result.artifacts)
                    answer.assert_not_awaited()

    def test_trip_backend_failure_is_reported(self):
        server = trip_server.TripQueryServer()
        with patch.object(server, "answer", new=AsyncMock(side_effect=ConnectionError)):
            with self.assertLogs("SmartVoyage", level="ERROR"):
                result = server.handle_task(make_task("查旅行保险"))
        self.assertEqual(result.status.state, TaskState.FAILED)
        self.assertIn("处理失败", result.status.message["content"]["text"])
        self.assertFalse(result.artifacts)

    def test_weather_backend_failure_is_reported_over_http(self):
        server = weather_server.WeatherQueryServer()
        client = create_flask_app(server).test_client()
        with patch.object(weather_server, "query_weather", new=AsyncMock(
            side_effect=ConnectionError("internal backend details"),
        )), self.assertLogs("SmartVoyage", level="ERROR"):
            response = client.post("/tasks/send", json=make_task("查北京天气").to_dict())
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["status"]["state"], TaskState.FAILED.value)
        message = result["status"]["message"]["content"]["text"]
        self.assertIn("查询失败", message)
        self.assertNotIn("internal backend details", message)
        self.assertFalse(result.get("artifacts"))


@unittest.skipUnless(os.getenv("RUN_A2A_E2E") == "1", "set RUN_A2A_E2E=1 to test live services")
class TestA2ALiveIntegration(unittest.IsolatedAsyncioTestCase):
    async def query(self, port, question):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                pass
        except OSError:
            self.fail(f"A2A 端口 {port} 无法连接；请先运行 scripts\\start_services.ps1。")
        client = A2AClient(f"http://127.0.0.1:{port}", timeout=300)
        result = await client.send_task_async(make_task(question))
        self.assertEqual(result.status.state, TaskState.COMPLETED, result.status.message)
        self.assertTrue(result.artifacts)
        text = result.artifacts[0]["parts"][0]["text"]
        self.assertTrue(text.strip())
        return text

    async def test_ticket_query_against_running_services(self):
        text = await self.query(5006, "查 2026-11-14 北京到成都的火车票，只看二等座，告诉我可选的车次编号。")
        self.assertIn("二等座", text)
        self.assertRegex(text, r"\b[A-Z]\d{1,5}\b", text)

    async def test_trip_query_against_running_services(self):
        text = await self.query(5007, "查综合型旅行保险，列出产品及价格。")
        self.assertIn("综合", text)
        self.assertRegex(text, r"\d+(?:\.\d+)?\s*元|[¥￥]\s*\d+", text)

    async def test_weather_query_against_running_services(self):
        from utils.mcp_helpers import query_rows

        rows = query_rows(
            "SELECT fx_date, temp_max FROM weather_data WHERE city = %s ORDER BY fx_date DESC LIMIT 1",
            ("北京",),
        )
        self.assertTrue(rows, "请先采集北京天气到 MySQL")
        row = rows[0]
        text = await self.query(5005, f"查北京 {row['fx_date']} 的天气，告诉我最高气温。")
        self.assertIn("北京", text)
        self.assertRegex(text, rf"(?<![\d-]){row['temp_max']}\s*(?:°C|℃|度)", text)

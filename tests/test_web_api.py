import json
import unittest
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from api_server import create_app
from chat_service import ChatService


class TestWebAPI(unittest.TestCase):
    def test_stream_chat_restores_history_and_handles_memory_settings(self):
        service = ChatService(model=AsyncMock())

        async def answer(message, *, emit):
            emit("delta", "武汉明天")
            emit("delta", "晴。")
            reply = "武汉明天晴。"
            service.memory.remember_turn(message, reply)
            return reply

        service.chat = AsyncMock(side_effect=answer)
        with TestClient(create_app(service), base_url="http://127.0.0.1:8080") as client:
            self.assertIn("旅行对话", client.get("/").text)
            self.assertEqual(client.get("/static/app.js").status_code, 200)
            response = client.post("/api/chat/stream", json={"message": "  查武汉天气  "})
            self.assertEqual(response.status_code, 200)
            self.assertIn("text/event-stream", response.headers["content-type"])
            packets = response.text.strip().split("\n\n")
            self.assertEqual([p.splitlines()[0] for p in packets], ["event: status", "event: delta", "event: delta", "event: done"])
            self.assertEqual(json.loads(packets[-1].splitlines()[1][6:]), {"message": "武汉明天晴。"})
            self.assertEqual(service.chat.await_args.args, ("查武汉天气",))

            profile = {"departure_city": "武汉", "train_seat_type": "二等座"}
            self.assertEqual(client.post("/api/memory/profile", json={"profile": profile}).status_code, 200)
            memory = client.get("/api/memory").json()["data"]
            self.assertEqual(memory["profile"], profile)
            self.assertEqual(memory["messages"][-1]["content"], "武汉明天晴。")
            self.assertEqual(client.post("/api/memory/clear", json={"confirm": False}).status_code, 422)
            self.assertEqual(client.post("/api/memory/clear", json={"confirm": True}).status_code, 200)
            self.assertFalse(client.get("/api/memory").json()["data"]["messages"])
            self.assertFalse(client.get("/api/memory").json()["data"]["profile"])

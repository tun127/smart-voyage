import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
from api_server import create_app
from chat_service import ChatService


class TestWebSessions(unittest.TestCase):
    def test_isolation_clear_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sessions.sqlite3"
            service = ChatService(model=AsyncMock())
            async def answer(text):
                service.memory.update_task_context(query=text)
                service.memory.remember_turn(text, "答：" + text)
                return "答：" + text
            service.chat = AsyncMock(side_effect=answer)
            with TestClient(create_app(service, path), base_url="http://127.0.0.1") as client:
                first = client.get("/api/sessions").json()["data"][0]["id"]
                second = client.post("/api/sessions").json()["id"]
                for i in range(7):
                    self.assertEqual(client.post("/api/chat", json={"session_id":first,"message":f"武汉天气{i}"}).status_code,200)
                client.post("/api/memory/profile", params={"session_id":first},json={"profile":{"departure_city":"武汉"}})
                self.assertEqual(client.get("/api/memory",params={"session_id":second}).json()["data"]["messages"],[])
                self.assertEqual(client.get("/api/memory",params={"session_id":second}).json()["data"]["profile"],{})
                client.post("/api/chat",json={"session_id":second,"message":"上海车票"})
                self.assertEqual(service.memory.current_task["query"],"上海车票")
                saved=client.get("/api/memory",params={"session_id":first}).json()["data"]
                self.assertEqual(len(saved["messages"]),14)
                self.assertEqual(service.memory.current_task["query"],"武汉天气6")
                self.assertEqual(len(service.memory.short_term_messages),10)
                self.assertEqual(client.get("/api/memory",params={"session_id":"missing"}).status_code,404)
                client.post("/api/memory/clear",params={"session_id":second},json={"confirm":True})
                self.assertEqual(client.get("/api/memory",params={"session_id":first}).json()["data"],saved)
            with TestClient(create_app(ChatService(model=AsyncMock()),path),base_url="http://127.0.0.1") as client:
                self.assertEqual(len(client.get("/api/sessions").json()["data"]),2)
                self.assertEqual(client.get("/api/memory",params={"session_id":first}).json()["data"],saved)

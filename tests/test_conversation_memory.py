import json
import unittest
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage

from chat_service import ChatService
from memory import ConversationMemory


class TestConversationMemory(unittest.IsolatedAsyncioTestCase):
    async def test_follow_up_dispatch_uses_context_from_previous_turn(self):
        model = AsyncMock()
        model.ainvoke.side_effect = [
            AIMessage(content='{"requests":[{"intent":"weather","query":"查武汉明天天气"}],"message":""}'),
            AIMessage(content='{"requests":[{"intent":"weather","query":"查武汉后天天气"}],"message":""}'),
        ]
        service = ChatService(model=model)
        service.summarize_answer = AsyncMock(side_effect=lambda question, answers: "\n\n".join(answers))
        service._call_agent_intent = AsyncMock(side_effect=["武汉明天晴", "武汉后天阴"])

        await service.chat("帮我查武汉明天的天气")
        answer = await service.chat("后天呢？")

        prompt = model.ainvoke.await_args.args[0]
        self.assertIn(("human", "帮我查武汉明天的天气"), prompt)
        self.assertIn(("assistant", "武汉明天晴"), prompt)
        self.assertEqual(prompt[-1], ("human", "后天呢？"))
        self.assertEqual(service._call_agent_intent.await_count, 2)
        self.assertEqual(service._call_agent_intent.await_args.args[0].query, "查武汉后天天气")
        self.assertEqual(answer, "武汉后天阴")
        self.assertEqual([entry["type"] for entry in service.memory.entity_history], ["weather", "weather"])

    async def test_duration_only_guide_reuses_destination_then_honors_city_change(self):
        model = AsyncMock()
        model.ainvoke.side_effect = [
            AIMessage(content='{"requests":[{"intent":"city_guide","query":"查北京旅游攻略"}],"message":""}'),
            AIMessage(content='{"requests":[{"intent":"city_guide","query":"制定成都三日游攻略"}],"message":""}'),
        ]
        service = ChatService(model=model)
        service.summarize_answer = AsyncMock(side_effect=lambda _, answers: " ".join(answers))
        service._call_agent_intent = AsyncMock(return_value="攻略资料")

        await service.chat("给我北京旅游攻略")
        self.assertEqual(await service.chat("我需要一个三日游攻略"), "攻略资料")
        request = service._call_agent_intent.await_args.args[0]
        self.assertEqual(request.intent, "city_guide")
        self.assertIn("北京", request.query)
        self.assertIn("三日游", request.query)

        await service.chat("改成两日游攻略")
        request = service._call_agent_intent.await_args.args[0]
        self.assertIn("北京", request.query)
        self.assertIn("两日游", request.query)
        self.assertNotIn("三日游", request.query)
        self.assertEqual(model.ainvoke.await_count, 1)

        await service.chat("我需要一个成都三日游攻略")
        self.assertEqual(service._call_agent_intent.await_args.args[0].query, "制定成都三日游攻略")
        self.assertEqual(model.ainvoke.await_count, 2)

    async def test_explicit_preference_is_available_on_next_turn(self):
        model = AsyncMock()
        model.ainvoke.side_effect = [
            AIMessage(content=json.dumps({
                "requests": [], "message": "已记住。",
                "profile_update": {"train_seat_type": "二等座"},
            }, ensure_ascii=False)),
            AIMessage(content='{"requests":[],"message":"请告诉我出发城市。"}'),
        ]
        service = ChatService(model=model)
        service.summarize_answer = AsyncMock(side_effect=lambda question, answers: "\n\n".join(answers))
        service._call_agent_intent = AsyncMock()

        await service.chat("以后火车票优先二等座")
        await service.chat("查火车票")

        self.assertEqual(service.memory.user_profile, {"train_seat_type": "二等座"})
        self.assertTrue(any('"train_seat_type": "二等座"' in msg for _, msg in model.ainvoke.await_args.args[0]))
        service._call_agent_intent.assert_not_awaited()

    def test_memory_limits_and_clear(self):
        memory = ConversationMemory()
        for i in range(23):
            memory.remember_turn(f"问题 {i}", f"回复 {i}", [("weather", f"查询 {i}")])
        memory.update_task_context(intent="weather")
        memory.remember_turn("记住二等座", "已记住", profile_update={"train_seat_type": "二等座"})
        self.assertEqual(len(memory.short_term_messages), 10)
        self.assertEqual(memory.short_term_messages[0]["content"], "问题 19")
        self.assertEqual(len(memory.entity_history), 20)
        self.assertEqual(memory.entity_history[0]["query"], "查询 3")
        self.assertTrue(memory.clear())
        self.assertEqual(memory.get_short_term_text(), "")
        self.assertFalse(memory.entity_history or memory.user_profile or memory.current_task)

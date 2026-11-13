"""SmartVoyage 本地对话入口。"""

import asyncio

from chat_service import ChatService
from memory import ConversationMemory, connect_memory_db


async def main():
    memory = ConversationMemory(connect=connect_memory_db)
    await asyncio.to_thread(memory.load)
    service = ChatService(memory=memory)
    print("SmartVoyage 已启动。memory 查看记忆，clear 清除记忆，exit 退出。")
    while True:
        try:
            question = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        command = question.lower()
        if command in {"exit", "quit", "退出"}:
            break
        if command == "memory":
            print("最近对话：", memory.get_short_term_text() or "无", sep="\n")
            print("用户偏好：", memory.get_profile_text())
            print("任务上下文：", memory.current_task or "无")
            print(f"最近查询：{len(memory.entity_history)} 条")
            continue
        if command == "clear":
            if input("清除本地对话、偏好和查询记录？输入 yes 确认：").strip().lower() == "yes":
                cleared = await asyncio.to_thread(memory.clear)
                print("记忆已清除。" if cleared else "内存已清除，但数据库清除失败。")
            continue
        print("助手：", await service.chat(question))


if __name__ == "__main__":
    asyncio.run(main())

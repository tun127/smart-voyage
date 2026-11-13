"""本地网页会话：SQLite 持久保存完整消息及各会话记忆。"""
import json
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

from memory import ConversationMemory


class SessionStore:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, title TEXT, updated TEXT, data TEXT)")
        self.db.commit()

    def list(self):
        return [dict(zip(("id", "title", "updated"), row)) for row in self.db.execute(
            "SELECT id, title, updated FROM sessions ORDER BY updated DESC")]

    def create(self, memory=None, title="新对话"):
        memory = memory or ConversationMemory()
        sid = uuid4().hex
        data = {"messages": list(memory.short_term_messages), "profile": dict(memory.user_profile),
                "current_task": dict(memory.current_task), "history": list(memory.entity_history)}
        self.db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)",
                        (sid, title, datetime.now(timezone.utc).isoformat(), json.dumps(data, ensure_ascii=False, default=str)))
        self.db.commit()
        return sid

    def load(self, sid):
        row = self.db.execute("SELECT data FROM sessions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise KeyError(sid)
        data = json.loads(row[0])
        memory = ConversationMemory()
        memory.short_term_messages = data["messages"][-memory.short_term_limit:]
        memory.user_profile = data["profile"]
        memory.current_task = data["current_task"]
        memory.entity_history = data["history"]
        return data, memory

    def save(self, sid, data, memory):
        data.update(profile=memory.user_profile, current_task=memory.current_task, history=memory.entity_history)
        first = next((m["content"] for m in data["messages"] if m["role"] == "user"), "新对话")
        self.db.execute("UPDATE sessions SET title=?, updated=?, data=? WHERE id=?",
                        (first[:30], datetime.now(timezone.utc).isoformat(), json.dumps(data, ensure_ascii=False, default=str), sid))
        self.db.commit()

    def close(self):
        self.db.close()

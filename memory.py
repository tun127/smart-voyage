"""SmartVoyage 单用户命令行的会话记忆。"""

import json
from datetime import datetime, timedelta, timezone

import pymysql
from pymysql.cursors import DictCursor

from config import config
from logger import logger


BEIJING_TIME = timezone(timedelta(hours=8))
ENTITY_LIMIT = 20


def connect_memory_db():
    return pymysql.connect(
        host=config.host, port=config.port, user=config.user,
        password=config.password, database=config.database, charset="utf8mb4",
        cursorclass=DictCursor, connect_timeout=3, read_timeout=5, write_timeout=5,
    )


class ConversationMemory:
    def __init__(self, short_term_limit=10, connect=None):
        if short_term_limit < 2:
            raise ValueError("至少要保留两条消息")
        self.short_term_limit = short_term_limit
        self.short_term_messages = []
        self.user_profile = {}
        self.current_task = {}
        self.entity_history = []
        self._connect = connect
        self._loaded = connect is None

    def load(self):
        """从 MySQL 恢复最近消息、偏好和最近的查询记录。"""
        if self._connect is None or self._loaded:
            return
        try:
            with self._connect() as conn, conn.cursor() as cursor:
                cursor.execute(
                    "SELECT role, content, message_time AS timestamp FROM short_term_messages "
                    "ORDER BY message_order DESC, id DESC LIMIT %s", (self.short_term_limit,),
                )
                messages = list(reversed(cursor.fetchall()))
                cursor.execute("SELECT profile_key, profile_value FROM user_profiles")
                profile = {row["profile_key"]: row["profile_value"] for row in cursor.fetchall()}
                cursor.execute(
                    "SELECT intent_type AS type, query_content AS query, query_time AS timestamp "
                    "FROM query_history ORDER BY query_time DESC, id DESC LIMIT %s", (ENTITY_LIMIT,),
                )
                history = list(reversed(cursor.fetchall()))
                for entry in history:
                    try:
                        query = json.loads(entry["query"])
                    except ValueError:
                        continue
                    if isinstance(query, str):
                        entry["query"] = query
        except pymysql.MySQLError as exc:
            logger.warning("记忆加载失败，本次会话仅使用内存：%s", type(exc).__name__)
            return
        self.short_term_messages = messages
        self.user_profile = profile
        self.entity_history = history
        self._loaded = True

    def get_short_term_text(self):
        return "\n".join(f"{row['role']}: {row['content']}" for row in self.short_term_messages)

    def get_profile_text(self):
        return json.dumps(self.user_profile, ensure_ascii=False)

    def update_task_context(self, **task):
        self.current_task = task

    @staticmethod
    def _save_profile(cursor, profile):
        for key, value in profile.items():
            cursor.execute(
                "INSERT INTO user_profiles (profile_key, profile_value) VALUES (%s, %s) "
                "ON DUPLICATE KEY UPDATE profile_value = %s",
                (key, value, value),
            )

    def update_profile(self, profile):
        self.user_profile.update(profile)
        if self._connect is None or not self._loaded:
            return False
        try:
            with self._connect() as conn, conn.cursor() as cursor:
                self._save_profile(cursor, profile)
                conn.commit()
        except pymysql.MySQLError as exc:
            logger.warning("偏好写入失败，本次会话仍会使用该偏好：%s", type(exc).__name__)
            return False
        return True

    def remember_turn(self, question, answer, queries=(), profile_update=None):
        """一轮对话完成后更新内存，再用一个事务保存本轮数据。"""
        now = datetime.now(BEIJING_TIME)
        for role, content in (("user", question), ("assistant", answer)):
            self.short_term_messages.append({
                "role": role, "content": content, "timestamp": now.strftime("%H:%M:%S"),
            })
        self.short_term_messages = self.short_term_messages[-self.short_term_limit:]
        self.user_profile.update(profile_update or {})
        entries = [
            {"type": intent, "query": query, "timestamp": now.replace(tzinfo=None)}
            for intent, query in queries
        ]
        self.entity_history = (self.entity_history + entries)[-ENTITY_LIMIT:]
        if self._connect is None or not self._loaded:
            return

        try:
            with self._connect() as conn, conn.cursor() as cursor:
                cursor.execute("DELETE FROM short_term_messages")
                cursor.executemany(
                    "INSERT INTO short_term_messages (role, content, message_time, message_order) "
                    "VALUES (%s, %s, %s, %s)",
                    [(m["role"], m["content"], m["timestamp"], i)
                     for i, m in enumerate(self.short_term_messages)],
                )
                self._save_profile(cursor, self.user_profile)
                if entries:
                    cursor.executemany(
                        "INSERT INTO query_history (intent_type, query_content, query_time) VALUES (%s, %s, %s)",
                        [(e["type"], json.dumps(e["query"], ensure_ascii=False), e["timestamp"]) for e in entries],
                    )
                conn.commit()
        except pymysql.MySQLError as exc:
            logger.warning("记忆写入失败，本轮仍保留在内存中：%s", type(exc).__name__)

    def clear(self):
        """清除本地单用户的记忆；返回数据库是否也已清除。"""
        cleared = True
        if self._connect is not None:
            try:
                with self._connect() as conn, conn.cursor() as cursor:
                    cursor.execute("DELETE FROM short_term_messages")
                    cursor.execute("DELETE FROM query_history")
                    cursor.execute("DELETE FROM user_profiles")
                    conn.commit()
                self._loaded = True
            except pymysql.MySQLError as exc:
                logger.warning("记忆清除未同步到数据库：%s", type(exc).__name__)
                self._loaded = False
                cleared = False
        self.short_term_messages.clear()
        self.user_profile.clear()
        self.current_task.clear()
        self.entity_history.clear()
        return cleared

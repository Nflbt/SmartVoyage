"""会话与记忆模块：基于 MySQL 保存会话、对话历史与查询意图。

数据表（travel_rag 库）：
- sessions：会话列表
- short_term_messages：会话内的对话消息（含 session_id）
- query_history：查询历史（意图 + 查询内容 JSON）
- user_profiles：用户偏好（预留，暂未主动写入）
"""

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

import pymysql
from pymysql.cursors import DictCursor

from config import Config

conf = Config()

# 注入上下文时最多携带的最近对话消息条数
MEMORY_MAX_MESSAGES = 10

# 工具名 -> 意图类型（写入 query_history）
INTENT_MAP = {
    "query_weather": "weather",
    "query_flight": "flight",
    "book_flight": "flight",
    "query_train": "train",
    "book_train": "train",
    "query_concert": "concert",
    "book_concert": "concert",
    "query_car_rental": "car_rental",
    "book_car_rental": "car_rental",
    "query_tour_group": "tour_group",
    "book_tour_group": "tour_group",
    "query_insurance": "insurance",
    "book_insurance": "insurance",
}


def _connect():
    """创建 MySQL 连接（配置来自 config.py）。"""
    return pymysql.connect(
        host=conf.host,
        port=conf.mysql_port,
        user=conf.user,
        password=conf.password,
        database=conf.database,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
    )


# ==================== 会话管理 ====================


def create_session(title: str = "新会话") -> int:
    """创建会话，返回 session_id。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO sessions (session_title) VALUES (%s)", (title,))
        return cur.lastrowid


def list_sessions(limit: int = 50) -> List[Dict[str, Any]]:
    """按最近更新排序返回会话列表。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, session_title, created_at, updated_at "
            "FROM sessions ORDER BY updated_at DESC, id DESC LIMIT %s",
            (limit,),
        )
        return cur.fetchall()


def get_session(session_id: int) -> Optional[Dict[str, Any]]:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, session_title, created_at, updated_at "
            "FROM sessions WHERE id=%s",
            (session_id,),
        )
        return cur.fetchone()


def update_session_title(session_id: int, title: str) -> None:
    """更新会话标题（取用户首条消息前 20 字）。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE sessions SET session_title=%s WHERE id=%s", (title, session_id)
        )


def touch_session(session_id: int) -> None:
    """更新会话的 updated_at（用于列表排序）。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE sessions SET updated_at=NOW() WHERE id=%s", (session_id,))


def delete_session(session_id: int) -> None:
    """删除会话及其全部消息。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM short_term_messages WHERE session_id=%s", (session_id,))
        cur.execute("DELETE FROM sessions WHERE id=%s", (session_id,))


# ==================== 对话消息 ====================


def add_message(session_id: int, role: str, content: str) -> None:
    """向会话写入一条消息（role: user / assistant）。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(MAX(message_order), 0) + 1 AS n "
            "FROM short_term_messages WHERE session_id=%s",
            (session_id,),
        )
        order = cur.fetchone()["n"]
        cur.execute(
            "INSERT INTO short_term_messages "
            "(session_id, role, content, message_time, message_order) "
            "VALUES (%s, %s, %s, %s, %s)",
            (session_id, role, content, datetime.now().strftime("%H:%M:%S"), order),
        )
    touch_session(session_id)


def get_session_messages(session_id: int) -> List[Dict[str, Any]]:
    """返回会话全部消息（按顺序）。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, role, content, message_time, message_order "
            "FROM short_term_messages WHERE session_id=%s "
            "ORDER BY message_order, id",
            (session_id,),
        )
        return cur.fetchall()


def get_recent_messages(session_id: int, max_messages: int = MEMORY_MAX_MESSAGES) -> List[Dict[str, Any]]:
    """返回最近 N 条消息，用于注入上下文。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT role, content FROM ("
            "  SELECT role, content, message_order FROM short_term_messages "
            "  WHERE session_id=%s ORDER BY message_order DESC, id DESC LIMIT %s"
            ") t ORDER BY message_order ASC",
            (session_id, max_messages),
        )
        return cur.fetchall()


def format_history(messages: List[Dict[str, Any]]) -> str:
    """把消息列表格式化为提示词中的对话历史文本。"""
    if not messages:
        return ""
    lines = []
    for m in messages:
        who = "用户" if m["role"] == "user" else "助手"
        lines.append(f"{who}：{m['content']}")
    return "\n".join(lines)


# ==================== 查询历史 / 意图 ====================


def intent_from_tools(tool_names: List[str]) -> str:
    """根据实际调用的工具推断意图类型。"""
    for name in tool_names:
        if name in INTENT_MAP:
            return INTENT_MAP[name]
    return "chat"


def record_query_history(intent_type: str, query_text: str, session_id: Optional[int] = None) -> None:
    """写入 query_history（intent + 查询内容 JSON）。"""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO query_history (intent_type, query_content, query_time) "
            "VALUES (%s, %s, NOW())",
            (
                intent_type,
                json.dumps(
                    {"query": query_text, "session_id": session_id},
                    ensure_ascii=False,
                ),
            ),
        )

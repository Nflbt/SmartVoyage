"""Web 服务：FastAPI + SSE 流式聊天 + 会话管理。

启动时自动拉起 3 个 MCP 服务子进程并等待就绪，关闭时回收。
前端为 static/index.html（单文件）；聊天接口为 GET /api/chat/stream，
会话与对话历史保存在 MySQL（memory 模块），记忆读写失败不影响回答。
"""

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.callbacks import BaseCallbackHandler

from agent import get_agent, run_with_callbacks
from config import Config
import memory

conf = Config()
ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"

# Windows 控制台默认 GBK，统一为 UTF-8 避免中文日志乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

mcp_procs: Dict[str, subprocess.Popen] = {}


def _start_mcp_servers() -> None:
    """启动所有 MCP 服务子进程并等待健康检查通过。"""
    for name, cfg in conf.mcp_servers.items():
        file_path = ROOT / cfg["file"]
        if not file_path.exists():
            raise RuntimeError(f"MCP 服务文件不存在：{file_path}")
        proc = subprocess.Popen(
            [sys.executable, str(file_path)],
            cwd=str(ROOT),
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        mcp_procs[name] = proc

    deadline = time.time() + 30
    for name, cfg in conf.mcp_servers.items():
        url = cfg["url"]
        while time.time() < deadline:
            try:
                resp = requests.get(f"{url}/health", timeout=2)
                if resp.status_code == 200:
                    print(f"[web] MCP 服务 [{name}] 就绪：{url}")
                    break
            except Exception:
                pass
            time.sleep(0.5)
        else:
            raise RuntimeError(
                f"MCP 服务 [{name}] 在 30 秒内未就绪（{url}），"
                "请检查端口是否被占用或服务启动日志。"
            )


def _stop_mcp_servers() -> None:
    """停止所有 MCP 服务子进程。"""
    for name, proc in mcp_procs.items():
        if proc.poll() is None:
            proc.terminate()
    mcp_procs.clear()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        _start_mcp_servers()
        get_agent()  # 预热：加载工具，尽早暴露配置/连接问题
        print(f"[web] 智能体就绪，Web 地址：http://{conf.web_host}:{conf.web_port}")
    except Exception as exc:
        _stop_mcp_servers()
        raise RuntimeError(f"服务启动失败：{exc}") from exc
    yield
    _stop_mcp_servers()


app = FastAPI(title="SmartVoyage 旅游智能体", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class AgentStreamHandler(BaseCallbackHandler):
    """把 LangChain 回调事件推送到 asyncio 队列（供 SSE 使用）。"""

    def __init__(self, queue: "asyncio.Queue", loop: asyncio.AbstractEventLoop):
        super().__init__()
        self.queue = queue
        self.loop = loop

    def _emit(self, event: str, data: Any) -> None:
        self.loop.call_soon_threadsafe(self.queue.put_nowait, (event, data))

    def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        if token:  # 推理模型思考阶段 content 为空，跳过空 token
            self._emit("token", token)

    def on_tool_start(
        self, serialized: Dict[str, Any], input_str: str, **kwargs: Any
    ) -> None:
        name = (
            serialized.get("name", "unknown")
            if isinstance(serialized, dict)
            else str(serialized)
        )
        self._emit("step", {"tool": name, "input": str(input_str)[:500]})

    def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        self._emit("step", {"result": str(output)[:800]})


@app.get("/")
async def index():
    """返回前端页面。"""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def api_health():
    """Web 服务健康检查。"""
    return {"status": "ok"}


# ==================== 会话管理 API ====================


@app.get("/api/sessions")
def list_sessions():
    """会话列表（按最近更新排序）。"""
    try:
        return {"sessions": memory.list_sessions()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=_friendly_error(exc))


@app.post("/api/sessions")
def create_session():
    """新建会话。"""
    try:
        return {"id": memory.create_session()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=_friendly_error(exc))


@app.get("/api/sessions/{session_id}/messages")
def session_messages(session_id: int):
    """获取某会话的全部消息。"""
    try:
        if not memory.get_session(session_id):
            raise HTTPException(status_code=404, detail="会话不存在")
        return {"messages": memory.get_session_messages(session_id)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=_friendly_error(exc))


@app.delete("/api/sessions/{session_id}")
def delete_session_api(session_id: int):
    """删除会话及其消息。"""
    try:
        if not memory.get_session(session_id):
            raise HTTPException(status_code=404, detail="会话不存在")
        memory.delete_session(session_id)
        return {"ok": True}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=_friendly_error(exc))


# ==================== 聊天（SSE） ====================


def _friendly_error(exc: Exception) -> str:
    """把底层异常翻译成面向用户的友好提示，不直接暴露技术细节。"""
    name = type(exc).__name__
    msg = str(exc)

    # 数据库连接失败
    if "Can't connect to MySQL" in msg or "MySQL server" in msg or name == "OperationalError":
        return "数据库连接失败：请确认 MySQL 服务已启动，然后再试一次。"

    # 大模型（OpenAI 兼容 API）错误
    if name in ("APITimeoutError", "TimeoutError", "ReadTimeout", "APIConnectionError"):
        return "模型服务响应超时或网络不稳定，请稍后重试。"
    if name in ("AuthenticationError", "UnauthorizedError"):
        return "模型 API Key 无效或未配置，请在 .env 中检查 DEEPSEEK_API_KEY。"
    if name == "RateLimitError":
        return "请求过于频繁，请稍等片刻再试。"
    if name in ("BadRequestError", "InvalidRequestError"):
        return "请求参数有误或模型暂时不可用，请检查模型配置后重试。"

    # MCP / 网络连接类错误
    if "MCP 服务" in msg or "Connection refused" in msg or "Connect call failed" in msg:
        return "服务暂时不可用，请稍后重试。"

    # 兜底：原始异常打印到日志，用户只看到友好提示
    print(f"[web] 未识别的异常（{name}）：{msg}")
    return "服务开小差了，请稍后重试。"


def _resolve_session(session_id: Optional[int]) -> Tuple[Optional[int], Optional[str]]:
    """确定会话：有 id 且存在则复用，否则新建。

    数据库不可用时降级为临时会话（返回 None），聊天仍可继续，只是不保存历史。
    """
    if session_id is not None:
        try:
            if memory.get_session(session_id):
                return session_id, None
        except Exception:
            pass
    try:
        return memory.create_session(), None
    except Exception as exc:
        print(f"[web] 会话初始化失败，使用临时会话：{exc}")
        return None, "数据库连接失败：本次对话不会保存历史记录，请确认 MySQL 服务已启动。"


@app.get("/api/chat/stream")
async def chat_stream(
    message: str = Query(..., description="用户问题"),
    session_id: Optional[int] = Query(None, description="会话ID，缺省自动新建"),
):
    """SSE 流式聊天接口。

    事件类型：meta（会话信息）、step（工具调用进度）、token（LLM 增量）、
    done（最终答案）、error（异常信息）。
    对话历史自动注入上下文，消息与意图写入数据库（失败不影响回答）。
    """
    sid, db_warning = _resolve_session(session_id)

    # 读取最近对话历史（容错：临时会话/读不到就忽略）
    history_text = ""
    if sid is not None:
        try:
            history_text = memory.format_history(
                memory.get_recent_messages(sid, memory.MEMORY_MAX_MESSAGES)
            )
        except Exception as exc:
            print(f"[web] 读取会话历史失败（忽略）：{exc}")

    queue: "asyncio.Queue[Tuple[str, Any]]" = asyncio.Queue()
    loop = asyncio.get_running_loop()
    handler = AgentStreamHandler(queue, loop)

    def _save_conversation(answer: str, tool_names: list) -> None:
        """保存会话消息与查询意图（失败仅告警，不影响回答）。"""
        if sid is None:  # 临时会话（数据库不可用），不落库
            return
        try:
            if not memory.get_session_messages(sid):  # 首条消息时设置标题
                memory.update_session_title(sid, message[:20])
            memory.add_message(sid, "user", message)
            memory.add_message(sid, "assistant", answer)
            memory.record_query_history(
                memory.intent_from_tools(tool_names), message, sid
            )
        except Exception as exc:
            print(f"[web] 保存会话历史失败（忽略）：{exc}")

    def _run_agent() -> None:
        try:
            answer, tool_names = run_with_callbacks(
                message, [handler], chat_history=history_text
            )
            # 先通知前端完成，落库放到后台线程（避免数据库卡住拖垮前端）
            loop.call_soon_threadsafe(queue.put_nowait, ("done", answer))
            threading.Thread(
                target=_save_conversation, args=(answer, tool_names), daemon=True
            ).start()
        except Exception as exc:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", _friendly_error(exc)))

    thread = threading.Thread(target=_run_agent, daemon=True)
    thread.start()
    started_at = time.time()
    MAX_RESPONSE_SECONDS = 300

    async def event_generator():
        yield (
            'event: meta\n'
            f'data: {json.dumps({"status": "connected", "session_id": sid, "warning": db_warning}, ensure_ascii=False)}\n\n'
        )
        while True:
            try:
                event, payload = await asyncio.wait_for(queue.get(), timeout=30)
            except asyncio.TimeoutError:
                if not thread.is_alive():
                    break
                if time.time() - started_at > MAX_RESPONSE_SECONDS:
                    data = json.dumps("响应超时，请重试。", ensure_ascii=False)
                    yield f"event: error\ndata: {data}\n\n"
                    break
                yield ": keepalive\n\n"  # 保持连接
                continue
            data = json.dumps(payload, ensure_ascii=False)
            yield f"event: {event}\ndata: {data}\n\n"
            if event in ("done", "error"):
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse_error(message: str):
    """生成一个直接返回 error 事件的 SSE 生成器。"""
    async def gen():
        yield 'event: error\n'
        yield f'data: {json.dumps(message, ensure_ascii=False)}\n\n'
    return gen()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=conf.web_host, port=conf.web_port)

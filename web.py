"""Web 服务：FastAPI + SSE 流式聊天。

启动时自动拉起 3 个 MCP 服务子进程并等待就绪，关闭时回收。
前端为 static/index.html（单文件），聊天接口为 GET /api/chat/stream。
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
from typing import Any, Dict, Tuple

import requests
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.callbacks import BaseCallbackHandler

from agent import get_agent, run_with_callbacks
from config import Config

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


@app.get("/api/chat/stream")
async def chat_stream(message: str = Query(..., description="用户问题")):
    """SSE 流式聊天接口。

    事件类型：step（工具调用进度）、token（LLM 增量）、
    done（最终答案）、error（异常信息）。
    """
    queue: "asyncio.Queue[Tuple[str, Any]]" = asyncio.Queue()
    loop = asyncio.get_running_loop()
    handler = AgentStreamHandler(queue, loop)

    def _run_agent() -> None:
        try:
            answer = run_with_callbacks(message, [handler])
            loop.call_soon_threadsafe(queue.put_nowait, ("done", answer))
        except Exception as exc:
            loop.call_soon_threadsafe(
                queue.put_nowait, ("error", f"智能体执行出错：{exc}")
            )

    thread = threading.Thread(target=_run_agent, daemon=True)
    thread.start()

    async def event_generator():
        yield 'event: meta\ndata: {"status": "connected"}\n\n'
        while True:
            try:
                event, payload = await asyncio.wait_for(queue.get(), timeout=30)
            except asyncio.TimeoutError:
                if not thread.is_alive():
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


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=conf.web_host, port=conf.web_port)

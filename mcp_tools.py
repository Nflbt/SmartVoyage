"""MCP 工具桥接：对 python_a2a.langchain.to_langchain_tool 的二次封装修复版。

python_a2a 自带的 to_langchain_tool 会把 MCP 工具包装成单入参 Tool，
但多参数工具在 ReAct 标准格式下传入的是整段 JSON 字符串，原实现会
把该字符串整体塞给第一个参数，导致多参数工具无法调用。

本模块重新实现并修复该问题（Action Input 的 JSON 在 func 内解析后再
调用 MCP 服务），对外保持与原始 to_langchain_tool 一致的接口，方便替换。
"""

import json
from typing import Any, Dict, List, Optional, Union

import requests
from langchain_core.tools import Tool


def _fetch_tool_infos(url: str) -> List[Dict[str, Any]]:
    """从 MCP 服务拉取工具 schema 列表（GET /tools）。"""
    resp = requests.get(f"{url}/tools", timeout=5)
    resp.raise_for_status()
    return resp.json()


def _build_tool(url: str, info: Dict[str, Any]) -> Tool:
    """根据 MCP 工具 schema 构建 LangChain Tool。

    使用单输入 Tool：ReAct 标准格式下 Action Input 是 JSON 字符串，
    func 内自行 json.loads 后调用 MCP 服务，避免 langchain 对
    StructuredTool 字符串输入只按首个参数处理的缺陷。
    参数签名会拼进 description，供 LLM 生成正确参数。
    """
    name = info["name"]
    base_description = info.get("description") or name
    schema = info.get("parameters") or {}
    properties = schema.get("properties", {})
    param_desc = ", ".join(
        f"{p}({meta.get('type', 'string')})" for p, meta in properties.items()
    )
    description = f"{base_description}。参数：{param_desc or '无参数'}"

    def _friendly_tool_error(tool_name: str, exc: Exception) -> str:
        """把工具执行错误翻译成面向 LLM 的友好观察（原始错误打印到日志）。"""
        msg = str(exc)
        if "MySQL" in msg or "OperationalError" in msg or "2003" in msg:
            return f"工具 {tool_name} 执行失败：数据库连接失败，请稍后重试。"
        if "Milvus" in msg or "Fail connecting to server" in msg:
            return f"工具 {tool_name} 执行失败：向量检索服务连接失败，请稍后重试。"
        if "timed out" in msg.lower() or "Timeout" in msg:
            return f"工具 {tool_name} 执行超时，请稍后重试。"
        if "Connection refused" in msg or "Connect call failed" in msg:
            return f"工具 {tool_name} 所在服务暂时不可用，请稍后重试。"
        return f"工具 {tool_name} 执行失败，请稍后重试。"

    def _parse_input(action_input: Any) -> Dict[str, Any]:
        """把 ReAct 传来的 Action Input 统一解析成参数字典。"""
        if isinstance(action_input, dict):
            return action_input
        text = str(action_input).strip()
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
        # 兼容全角标点（模型可能输出 ，： “” 等）
        candidates = [text]
        normalized = (
            text.replace("，", ",")
            .replace("：", ":")
            .replace("“", '"')
            .replace("”", '"')
        )
        if normalized != text:
            candidates.append(normalized)
        for candidate in candidates:
            try:
                params = json.loads(candidate)
                if isinstance(params, dict):
                    return params
            except json.JSONDecodeError:
                continue
        # 兜底：非 JSON 时按单参数处理
        first_param = next(iter(properties), "input")
        return {first_param: text}

    def tool_func(action_input: Any) -> str:
        try:
            params = _parse_input(action_input)
            resp = requests.post(f"{url}/tools/{name}", json=params, timeout=10)
            if resp.status_code != 200:
                return _friendly_tool_error(name, Exception(resp.text[:200]))
            data = resp.json()
            if data.get("is_error") or data.get("isError"):
                return _friendly_tool_error(name, Exception(str(data)[:200]))
            content = data.get("content") or []
            if content and isinstance(content, list):
                first = content[0]
                if "text" in first:
                    return first["text"]
                if "error" in first:
                    return _friendly_tool_error(name, Exception(str(first)[:200]))
            return json.dumps(data, ensure_ascii=False)
        except Exception as exc:  # 工具失败时返回错误文本，交由 LLM 处理
            return _friendly_tool_error(name, exc)

    return Tool(
        name=name,
        description=description,
        func=tool_func,
    )


def to_langchain_tool(
    mcp_url: str, tool_name: Optional[str] = None
) -> Union[Tool, List[Tool]]:
    """将 MCP 服务的工具转换为 LangChain Tool（修复多参数调用问题）。

    Args:
        mcp_url: MCP 服务地址，如 http://127.0.0.1:5001
        tool_name: 可选；指定时只转换该工具并返回单个 Tool，缺省转换全部并返回列表

    Returns:
        LangChain Tool 或 Tool 列表

    Raises:
        RuntimeError: MCP 服务不可达或工具不存在时抛出
    """
    try:
        infos = _fetch_tool_infos(mcp_url)
    except Exception as exc:
        raise RuntimeError(f"MCP 服务连接失败：{mcp_url}。原始错误：{exc}") from exc

    if tool_name is not None:
        infos = [info for info in infos if info["name"] == tool_name]
        if not infos:
            raise RuntimeError(f"MCP 服务 {mcp_url} 上不存在工具 [{tool_name}]")
        return _build_tool(mcp_url, infos[0])

    return [_build_tool(mcp_url, info) for info in infos]


def load_all_mcp_tools(mcp_servers: Dict[str, Dict[str, Any]]) -> List[Tool]:
    """加载多个 MCP 服务的全部工具。

    Args:
        mcp_servers: 形如 {"weather": {"url": "http://127.0.0.1:5001", ...}, ...}

    Returns:
        全部服务的 LangChain Tool 列表
    """
    tools: List[Tool] = []
    for server_name, cfg in mcp_servers.items():
        try:
            tools.extend(to_langchain_tool(cfg["url"]))
        except RuntimeError as exc:
            raise RuntimeError(
                f"MCP 服务 [{server_name}] 工具加载失败：{exc}"
            ) from exc
    return tools

"""Agent 服务：LangChain ReAct 智能体。

职责：
1. 从 config.py 读取大模型与 MCP 服务配置
2. 拉取各 MCP 服务的 /tools schema，自建 LangChain Tool
   （不使用 python_a2a.langchain.to_langchain_tool：其多参数工具桥接有缺陷）
3. 用 ChatDeepSeek + create_react_agent 构建 ReAct 智能体
4. 提供 get_agent() 单例与 run_with_callbacks() 供 Web 服务调用
"""

import json
import re
from functools import lru_cache
from typing import Any, Dict, List

import requests
from langchain.agents import AgentExecutor, create_react_agent
from langchain.agents.output_parsers import ReActSingleInputOutputParser
from langchain_core.agents import AgentFinish
from langchain_core.exceptions import OutputParserException
from langchain_core.prompts import PromptTemplate
from langchain_core.tools import Tool
from langchain_deepseek import ChatDeepSeek

from config import Config

conf = Config()

REACT_PROMPT = """你是一名专业的中文旅游智能助手，帮用户规划行程，查询机票、火车票、演唱会门票、租车、旅游团、保险和天气等信息，并可代为预订。
请严格按以下 ReAct 步骤思考与作答：
Thought: 分析用户需求，决定是否需要调用工具、调用哪个工具
Action: 工具名称（只能是下方给出的工具之一）
Action Input: 工具参数的 JSON 对象，键名必须与工具参数一致
Observation: 工具的返回结果
...（可重复多次，直到信息足够）
Thought: 信息已足够，我准备给出最终回答
Final Answer: 用中文清晰、友好地总结结果。若涉及预订，请说明预订信息与后续步骤。

注意：
- 不要编造工具不存在的参数或结果
- 若用户问题与旅行无关，直接回答，不要调用工具
- 查询与预订是两个步骤：先查询确认，再按用户意图预订
- 已经通过 Observation 获得的信息，禁止再用相同参数调用同一个工具，也不要重复调用已经执行过的动作
- 若用户询问"交通/出行方式"等宽泛需求，请按顺序各调用一次 query_flight、query_train（不要重复），随后立即给出 Final Answer
- 当 Observation 已提供回答所需的信息时，必须立刻输出 Final Answer，不得继续调用工具
- 每一步输出必须以 "Thought:" 开头；最终回答必须严格以 "Final Answer:" 前缀输出正文，禁止直接输出回答文本

可用工具：
{tools}

工具名称列表：
{tool_names}

开始！

问题：{input}
思考过程：
{agent_scratchpad}"""


class LenientReActOutputParser(ReActSingleInputOutputParser):
    """ReAct 解析器兜底：模型偶尔直接输出答案正文（缺少 ReAct 前缀）。

    若文本中完全不包含 Action 语句，则把整段文本当作最终回答，
    避免进入 _Exception 重试；包含 Action 但格式不完整时仍走原重试逻辑。
    """

    def parse(self, text: str) -> Any:
        try:
            return super().parse(text)
        except OutputParserException:
            if re.search(r"Action\s*\d*\s*:", text):
                raise  # 工具调用格式不完整，保留原有错误并让模型重试
            if "Final Answer:" in text:
                cleaned = text.split("Final Answer:", 1)[-1].strip()
            else:
                cleaned = text.strip()
            if cleaned:
                return AgentFinish({"output": cleaned}, text)
            raise


def _fetch_tool_infos(url: str) -> List[Dict[str, Any]]:
    """从 MCP 服务拉取工具 schema 列表。"""
    resp = requests.get(f"{url}/tools", timeout=5)
    resp.raise_for_status()
    return resp.json()


def _build_tool(url: str, info: Dict[str, Any]) -> Tool:
    """根据 MCP 工具 schema 构建 LangChain Tool。

    使用单输入 Tool：ReAct 标准格式下 Action Input 是 JSON 字符串，
    func 内自行 json.loads 后调用 MCP 服务，避免 langchain 对
    StructuredTool 字符串输入只按首个参数处理的缺陷。
    """
    name = info["name"]
    base_description = info.get("description") or name
    schema = info.get("parameters") or {}
    properties = schema.get("properties", {})
    param_desc = ", ".join(
        f"{p}({meta.get('type', 'string')})" for p, meta in properties.items()
    )
    description = f"{base_description}。参数：{param_desc or '无参数'}"

    def _parse_input(action_input: Any) -> Dict[str, Any]:
        """把 ReAct 传来的 Action Input 统一解析成参数字典。"""
        if isinstance(action_input, dict):
            return action_input
        text = str(action_input).strip()
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
        try:
            params = json.loads(text)
            if isinstance(params, dict):
                return params
        except json.JSONDecodeError:
            pass
        # 兜底：非 JSON 时按单参数处理
        first_param = next(iter(properties), "input")
        return {first_param: text}

    def tool_func(action_input: Any) -> str:
        try:
            params = _parse_input(action_input)
            resp = requests.post(f"{url}/tools/{name}", json=params, timeout=10)
            if resp.status_code != 200:
                return f"调用 MCP 工具失败：HTTP {resp.status_code} - {resp.text}"
            data = resp.json()
            if data.get("is_error") or data.get("isError"):
                return f"工具执行出错：{json.dumps(data, ensure_ascii=False)}"
            content = data.get("content") or []
            if content and isinstance(content, list) and "text" in content[0]:
                return content[0]["text"]
            return json.dumps(data, ensure_ascii=False)
        except Exception as exc:  # 工具失败时返回错误文本，交由 LLM 处理
            return f"调用工具 {name} 失败：{exc}"

    return Tool(
        name=name,
        description=description,
        func=tool_func,
    )


def _load_all_tools() -> List[Tool]:
    """加载全部 MCP 服务的工具。"""
    tools: List[Tool] = []
    for server_name, cfg in conf.mcp_servers.items():
        try:
            infos = _fetch_tool_infos(cfg["url"])
        except Exception as exc:
            raise RuntimeError(
                f"MCP 服务 [{server_name}] 连接失败：{cfg['url']}，请确认服务已启动。"
                f"原始错误：{exc}"
            ) from exc
        for info in infos:
            tools.append(_build_tool(cfg["url"], info))
    return tools


@lru_cache(maxsize=1)
def get_agent() -> AgentExecutor:
    """构建（并缓存）ReAct 智能体。"""
    llm = ChatDeepSeek(
        model=conf.model_name,
        api_key=conf.api_key,
        api_base=conf.base_url,
        temperature=conf.temperature,
        streaming=conf.llm_streaming,
    )
    tools = _load_all_tools()
    if not tools:
        raise RuntimeError("未从任何 MCP 服务加载到工具，请检查 MCP 服务配置。")
    prompt = PromptTemplate.from_template(REACT_PROMPT)
    agent = create_react_agent(
        llm=llm,
        tools=tools,
        prompt=prompt,
        output_parser=LenientReActOutputParser(),
    )
    return AgentExecutor(
        agent=agent,
        tools=tools,
        verbose=True,
        handle_parsing_errors=True,
        max_iterations=conf.llm_max_iterations,
    )


def run_with_callbacks(query: str, callbacks: List[Any]) -> str:
    """运行智能体并透传 LangChain callbacks（供 SSE 流式使用）。"""
    result = get_agent().invoke({"input": query}, config={"callbacks": callbacks})
    return result["output"]


if __name__ == "__main__":
    # 自测：加载智能体并打印工具列表
    agent = get_agent()
    print(f"智能体就绪，共 {len(agent.tools)} 个工具：")
    for tool in agent.tools:
        print(f"  - {tool.name}: {tool.description[:40]}")

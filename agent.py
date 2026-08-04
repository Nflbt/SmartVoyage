"""Agent 服务：LangChain ReAct 智能体。

职责：
1. 从 config.py 读取大模型与 MCP 服务配置
2. 通过 mcp_tools.to_langchain_tool（修复封装版）加载 MCP 工具
3. 用 ChatDeepSeek + create_react_agent 构建 ReAct 智能体
4. 提供 get_agent() 单例与 run_with_callbacks() 供 Web 服务调用
"""

import json
import re
from functools import lru_cache
from typing import Any, List

from langchain.agents import AgentExecutor, create_react_agent
from langchain.agents.output_parsers import ReActSingleInputOutputParser
from langchain_core.agents import AgentFinish, AgentStep
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import OutputParserException
from langchain_core.prompts import PromptTemplate
from langchain_deepseek import ChatDeepSeek

from config import Config
from mcp_tools import load_all_mcp_tools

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
- 预订/查询工具返回成功信息（如【模拟预订成功】）后，必须立即输出 Final Answer，禁止再次调用任何工具
- 重复执行完全相同的工具调用是错误的，系统会拦截并提示；看到该提示时必须立即输出 Final Answer

对话历史（可从中推断用户的意图，例如常去城市、出行偏好等；若为空则忽略）：
{chat_history}

可用工具：
{tools}

工具名称列表：
{tool_names}

开始！

问题：{input}
思考过程：
{agent_scratchpad}"""


REPEAT_OBSERVATION = (
    "【重复调用拦截】该工具及参数已执行过（结果见上文），"
    "禁止再次调用；请立即输出 Final Answer。"
)


class LenientReActOutputParser(ReActSingleInputOutputParser):
    """ReAct 解析器兜底：模型偶尔直接输出答案正文（缺少 ReAct 前缀）。

    若文本中完全不包含 Action 语句，则把整段文本当作最终回答，
    避免进入 _Exception 重试；包含 Action 但格式不完整时仍走原重试逻辑。
    """

    def parse(self, text: str) -> Any:
        # 模型偶尔输出全角冒号（Thought：/Action：/Final Answer：），先归一化为 ASCII
        text = text.replace("：", ":")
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


class _ToolCollector(BaseCallbackHandler):
    """收集本次运行中实际调用的工具名（用于意图记录）。"""

    def __init__(self):
        super().__init__()
        self.tool_names: List[str] = []

    def on_tool_start(self, serialized, input_str, **kwargs):
        name = (
            serialized.get("name", "?")
            if isinstance(serialized, dict)
            else str(serialized)
        )
        if name != "_Exception":
            self.tool_names.append(name)


class DedupAgentExecutor(AgentExecutor):
    """ReAct 执行器：拦截完全相同参数的重复工具调用。

    deepseek 推理模型有时会对同一动作重复执行多次；这里对
    （工具名, 归一化参数）与本次运行中已执行过的调用完全相同时，
    不再真正执行工具，而是返回提示观察，
    促使模型尽快输出 Final Answer。
    """

    @staticmethod
    def _normalize(tool_input: Any) -> str:
        """把 Action Input 归一化，便于比对是否重复。"""
        if isinstance(tool_input, str):
            text = tool_input.strip()
            start, end = text.find("{"), text.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    return json.dumps(
                        json.loads(text[start : end + 1]), sort_keys=True
                    )
                except json.JSONDecodeError:
                    pass
            return text
        return str(tool_input)

    def _call(self, inputs, run_manager=None):
        """每次调用开始时清空“已执行工具”记录。"""
        object.__setattr__(self, "_seen_actions", set())
        return super()._call(inputs, run_manager)

    def _perform_agent_action(
        self,
        name_to_tool_map,
        color_mapping,
        agent_action,
        run_manager=None,
    ):
        """在真正执行工具之前拦截完全相同的重复调用。"""
        seen = getattr(self, "_seen_actions", None)
        if seen is None:
            seen = set()
            object.__setattr__(self, "_seen_actions", seen)
        key = (agent_action.tool, self._normalize(agent_action.tool_input))
        if agent_action.tool != "_Exception" and key in seen:
            return AgentStep(action=agent_action, observation=REPEAT_OBSERVATION)
        seen.add(key)
        return super()._perform_agent_action(
            name_to_tool_map,
            color_mapping,
            agent_action,
            run_manager,
        )


@lru_cache(maxsize=1)
def get_agent() -> AgentExecutor:
    """构建（并缓存）ReAct 智能体。"""
    llm = ChatDeepSeek(
        model=conf.model_name,
        api_key=conf.api_key,
        api_base=conf.base_url,
        temperature=conf.temperature,
        streaming=conf.llm_streaming,
        extra_body=conf.llm_extra_body,
        request_timeout=120,
    )
    tools = load_all_mcp_tools(conf.mcp_servers)
    if not tools:
        raise RuntimeError("未从任何 MCP 服务加载到工具，请检查 MCP 服务配置。")
    prompt = PromptTemplate.from_template(REACT_PROMPT)
    agent = create_react_agent(
        llm=llm,
        tools=tools,
        prompt=prompt,
        output_parser=LenientReActOutputParser(),
    )
    return DedupAgentExecutor(
        agent=agent,
        tools=tools,
        verbose=True,
        handle_parsing_errors=True,
        max_iterations=conf.llm_max_iterations,
    )


def run_with_callbacks(
    query: str,
    callbacks: List[Any],
    chat_history: str = "",
) -> tuple:
    """运行智能体并透传 callbacks；返回 (最终回答, 实际调用的工具名列表)。"""
    collector = _ToolCollector()
    merged = [collector] + list(callbacks) if callbacks else [collector]
    result = get_agent().invoke(
        {"input": query, "chat_history": chat_history},
        config={"callbacks": merged},
    )
    return result["output"], collector.tool_names


if __name__ == "__main__":
    # 自测：加载智能体并打印工具列表
    agent = get_agent()
    print(f"智能体就绪，共 {len(agent.tools)} 个工具：")
    for tool in agent.tools:
        print(f"  - {tool.name}: {tool.description[:40]}")

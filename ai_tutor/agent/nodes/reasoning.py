from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage, convert_to_messages
from langchain_core.tools import BaseTool

from ...integrations.llm import ModelGateway


_TOOL_NAMES = {"course_retrieval", "control_math", "memory_recall"}


def _system_prompt(state: dict[str, Any], *, remaining_steps: int) -> str:
    summary = str(state.get("summary", "")) or "无"
    memories = json.dumps(state.get("recalled_memories", []), ensure_ascii=False)[:1500]
    evidence_count = len(state.get("retrieved_chunks", []))
    calculation_count = len(state.get("calculations", []))
    return (
        "你是《自动控制原理》教学 Agent。先判断是否需要白名单工具，再形成可核验回答。\n"
        "只能引用本轮 course_retrieval 返回的资料，引用格式为 [资料#chunk_id]；不得虚构文件名、页码或计算结果。\n"
        "资料不足时允许使用通用专业知识，但必须保持低置信度且 sources 为空。\n"
        "不要输出内部推理过程。\n"
        f"会话摘要：{summary}\n相关记忆：{memories}\n"
        f"已有资料片段：{evidence_count}；已有计算：{calculation_count}；剩余工具步骤：{remaining_steps}"
    )


def build_reasoning_node(
    gateway: ModelGateway,
    tools: list[BaseTool],
    *,
    max_tool_steps: int = 6,
):
    def reasoning_node(state: dict[str, Any]) -> dict[str, Any]:
        remaining = max(0, max_tool_steps - int(state.get("step_count", 0)))
        messages = convert_to_messages(state.get("messages", []))
        response = gateway.invoke(
            [SystemMessage(content=_system_prompt(state, remaining_steps=remaining)), *messages],
            tools,
        )
        return {
            "messages": [response],
            "draft": "" if response.tool_calls else str(response.content),
        }

    return reasoning_node


def _latest_tool_messages(messages: list[Any]) -> list[ToolMessage]:
    latest: list[ToolMessage] = []
    for message in reversed(messages):
        if not isinstance(message, ToolMessage):
            break
        latest.append(message)
    latest.reverse()
    return latest


def collect_tool_evidence(state: dict[str, Any]) -> dict[str, Any]:
    retrieved = list(state.get("retrieved_chunks", []))
    calculations = list(state.get("calculations", []))
    memories = list(state.get("recalled_memories", []))
    errors = list(state.get("errors", []))
    summary = str(state.get("summary", ""))
    tool_messages = _latest_tool_messages(list(state.get("messages", [])))

    for message in tool_messages:
        if message.name not in _TOOL_NAMES:
            errors.append({"type": "tool_not_allowed", "message": str(message.name)})
            continue
        try:
            payload = json.loads(str(message.content))
            if not isinstance(payload, dict):
                raise ValueError("tool output must be an object")
            if message.name == "course_retrieval" and payload.get("kind") == "retrieval":
                retrieved.extend(item for item in payload.get("items", []) if isinstance(item, dict))
            elif message.name == "control_math" and payload.get("kind") == "calculation":
                calculations.append(payload)
            elif message.name == "memory_recall" and payload.get("kind") == "memory":
                memories.extend(item for item in payload.get("items", []) if isinstance(item, dict))
                if payload.get("summary"):
                    summary = str(payload["summary"])
            else:
                raise ValueError("tool output kind does not match tool")
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            errors.append({"type": "tool_output_invalid", "message": str(exc)[:200]})

    return {
        "retrieved_chunks": retrieved,
        "calculations": calculations,
        "recalled_memories": memories,
        "summary": summary,
        "errors": errors,
        "step_count": int(state.get("step_count", 0)) + len(tool_messages),
    }


def reasoning_route(state: dict[str, Any], *, max_tool_steps: int = 6) -> str:
    if int(state.get("step_count", 0)) >= max_tool_steps:
        return "fallback"
    messages = list(state.get("messages", []))
    last = messages[-1] if messages else None
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools"
    return "draft"

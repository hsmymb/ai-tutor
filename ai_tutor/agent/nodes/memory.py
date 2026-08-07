from __future__ import annotations

import math
from typing import Any


def memory_score(
    *,
    similarity: float,
    importance: float,
    age_days: float,
    decay_rate: float,
) -> float:
    return similarity * importance * math.exp(-decay_rate * max(0.0, age_days))


def _conversation_message(message: Any) -> bool:
    if isinstance(message, dict):
        return message.get("role") in {"user", "assistant", "human", "ai"}
    return getattr(message, "type", "") in {"human", "ai"}


def _message_content(message: Any) -> str:
    if isinstance(message, dict):
        content = message.get("content", "")
    else:
        content = getattr(message, "content", "")
    return content if isinstance(content, str) else str(content)


def deterministic_summary(messages: list[Any], *, existing_summary: str = "") -> str:
    lines: list[str] = []
    if existing_summary.strip():
        lines.append(existing_summary.strip())
    for message in messages:
        if not _conversation_message(message):
            continue
        content = " ".join(_message_content(message).split())
        if content:
            lines.append(f"- {content[:240]}")
    return "\n".join(lines)[:2000]


def apply_memory_policy(
    messages: list[Any],
    *,
    existing_summary: str = "",
    recent_turns: int = 8,
    model_gateway: Any = None,
) -> dict[str, Any]:
    conversation = [message for message in messages if _conversation_message(message)]
    window_size = max(1, int(recent_turns)) * 2
    if len(conversation) <= window_size:
        return {
            "summary": existing_summary,
            "messages": conversation,
            "summarized_message_count": 0,
        }

    older = conversation[:-window_size]
    recent = conversation[-window_size:]
    if model_gateway is not None:
        generated = model_gateway.summarize(older)
        summary = deterministic_summary(
            [{"role": "assistant", "content": generated}],
            existing_summary=existing_summary,
        )
    else:
        summary = deterministic_summary(older, existing_summary=existing_summary)
    return {
        "summary": summary,
        "messages": recent,
        "summarized_message_count": len(older),
    }

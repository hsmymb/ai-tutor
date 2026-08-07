from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage

from ...retrieval.chunking import classify_topic


_COURSE_TERMS = (
    "控制",
    "传递函数",
    "根轨迹",
    "稳定性",
    "劳斯",
    "routh",
    "频域",
    "伯德",
    "bode",
    "nyquist",
    "状态空间",
    "可控性",
    "可观性",
    "极点",
    "零点",
    "pid",
)


def normalize_input(state: dict[str, Any]) -> dict[str, Any]:
    question = " ".join(str(state.get("question", "")).split())[:2000]
    if not question:
        return {
            "question": "",
            "answer": "请告诉我你在《自动控制原理》中遇到的具体问题，例如根轨迹、稳定性或频域分析。",
            "confidence": "low",
            "answered_from_materials": False,
            "sources": [],
            "fallback_reason": "empty_question",
        }

    messages = state.get("messages") or []
    last_content = ""
    if messages:
        last = messages[-1]
        last_content = str(last.get("content", "")) if isinstance(last, dict) else str(getattr(last, "content", ""))
    update: dict[str, Any] = {"question": question}
    if last_content.strip() != question:
        update["messages"] = [HumanMessage(content=question)]
    return update


def route_intent(state: dict[str, Any]) -> dict[str, str]:
    question = str(state.get("question", ""))
    topic = classify_topic(question)
    is_course = topic != "其他" or any(term in question.lower() for term in _COURSE_TERMS)
    if not is_course:
        return {"intent": "off_course", "topic": "其他"}
    return {"intent": "course", "topic": topic}

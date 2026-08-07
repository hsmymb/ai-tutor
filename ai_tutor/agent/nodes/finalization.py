from __future__ import annotations

import json
import re
from typing import Any


_CITATION = re.compile(r"\[资料#(\d+)\]")


def _source_metadata(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": item.get("chunk_id"),
        "source_file": item.get("source_file", ""),
        "locator": item.get("locator", ""),
        "title": item.get("title", ""),
        "topic": item.get("topic", "其他"),
        "score": item.get("score", 0.0),
    }


def fallback_answer(state: dict[str, Any]) -> dict[str, Any]:
    topic = str(state.get("topic", "其他"))
    if state.get("intent") == "off_course":
        return {
            "answer": "我只回答《自动控制原理》课程相关问题。你可以问我稳定性、根轨迹、频域分析或状态空间等内容。",
            "topic": "其他",
            "confidence": "low",
            "answered_from_materials": False,
            "sources": [],
            "fallback_reason": state.get("fallback_reason") or "off_course",
        }

    retrieved = list(state.get("retrieved_chunks", []))
    if retrieved:
        item = retrieved[0]
        answer = (
            f"根据现有课程资料，可先确认：{str(item.get('text', ''))[:700]}\n\n"
            f"依据来源：\n- [资料#{item.get('chunk_id')}] "
            f"{item.get('source_file', '')} {item.get('locator', '')}".rstrip()
        )
        return {
            "answer": answer,
            "topic": topic,
            "confidence": "medium",
            "answered_from_materials": True,
            "sources": [_source_metadata(item)],
            "fallback_reason": state.get("fallback_reason") or "bounded_fallback",
        }

    calculations = list(state.get("calculations", []))
    if calculations:
        return {
            "answer": f"可核验的计算结果为：{json.dumps(calculations[-1].get('result'), ensure_ascii=False)}。",
            "topic": topic,
            "confidence": "medium",
            "answered_from_materials": False,
            "sources": [],
            "fallback_reason": state.get("fallback_reason") or "calculation_only",
        }

    question = str(state.get("question", "该问题"))
    return {
        "answer": (
            f"关于“{question}”，当前课程资料中未找到明确依据。"
            "可先从概念定义、典型系统模型和教材例题入手；该回答仅作为通用学习方向，建议教师复核。"
        ),
        "topic": topic,
        "confidence": "low",
        "answered_from_materials": False,
        "sources": [],
        "fallback_reason": state.get("fallback_reason") or "no_grounded_evidence",
    }


def finalize_answer(state: dict[str, Any]) -> dict[str, Any]:
    answer = str(state.get("draft") or state.get("answer") or "").strip()
    if not answer:
        return fallback_answer(state)
    cited_ids = {int(value) for value in _CITATION.findall(answer)}
    retrieved = list(state.get("retrieved_chunks", []))
    sources = [
        _source_metadata(item)
        for item in retrieved
        if int(item.get("chunk_id", -1)) in cited_ids
    ]
    answered_from_materials = bool(sources)
    return {
        "answer": answer,
        "topic": str(state.get("topic", "其他")),
        "confidence": "high" if answered_from_materials else "low",
        "answered_from_materials": answered_from_materials,
        "sources": sources,
    }

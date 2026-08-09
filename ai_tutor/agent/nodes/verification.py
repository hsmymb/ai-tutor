from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from ..tools.control_math import ControlMathInputError, run_control_math


_CITATION = re.compile(r"\[资料#(\d+)\]")
_CALCULATION_RESULT = re.compile(r"计算结果[：:]\s*([^\n。]+)")


def _result_atoms(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [atom for item in value.values() for atom in _result_atoms(item)]
    if isinstance(value, list):
        return [atom for item in value for atom in _result_atoms(item)]
    return [str(value)]


def verify_answer(state: dict[str, Any], model_gateway: Any = None) -> dict[str, Any]:
    draft = str(state.get("draft", "")).strip()
    issues: list[str] = []
    retrieved = list(state.get("retrieved_chunks", []))
    allowed_ids = {int(item["chunk_id"]) for item in retrieved if "chunk_id" in item}
    cited_ids = {int(value) for value in _CITATION.findall(draft)}

    if not draft:
        issues.append("empty_answer")
    for chunk_id in sorted(cited_ids - allowed_ids):
        issues.append(f"invented_citation:{chunk_id}")
    if retrieved and not cited_ids:
        issues.append("missing_citation")

    calculations = list(state.get("calculations", []))
    for calculation in calculations:
        try:
            rerun = run_control_math(
                str(calculation["operation"]),
                dict(calculation["normalized_input"]),
            )
            if rerun.get("result") != calculation.get("result"):
                issues.append("calculation_integrity_mismatch")
        except (KeyError, TypeError, ControlMathInputError):
            issues.append("calculation_invalid")

    result_match = _CALCULATION_RESULT.search(draft)
    if calculations and result_match:
        rendered = result_match.group(1)
        expected_atoms = _result_atoms(calculations[-1].get("result"))
        if not any(atom in rendered for atom in expected_atoms):
            issues.append("formula_result_mismatch")

    if state.get("intent") == "off_course" and "自动控制原理" not in draft:
        issues.append("off_course_guard_missing")
    if state.get("intent") == "course" and state.get("topic") == "其他":
        issues.append("course_relevance_uncertain")

    if model_gateway is not None and draft and not issues:
        model_result = model_gateway.verify(
            str(state.get("question", "")),
            draft,
            {"retrieved_chunks": retrieved, "calculations": calculations},
        )
        for issue in model_result.get("issues", []):
            if issue not in issues:
                issues.append(str(issue))

    verification = {
        "passed": not issues,
        "issues": issues,
        "needs_repair": bool(issues),
        "cited_chunk_ids": sorted(cited_ids & allowed_ids),
    }
    return {"verification": verification}


def repair_answer(state: dict[str, Any], model_gateway: Any) -> dict[str, Any]:
    issues = list(state.get("verification", {}).get("issues", []))
    prompt = (
        "仅修复列出的问题，不得增加未提供的资料来源或计算结果。\n"
        f"问题：{state.get('question', '')}\n原回答：{state.get('draft', '')}\n"
        f"需修复：{json.dumps(issues, ensure_ascii=False)}"
    )
    response = model_gateway.invoke(
        [SystemMessage(content="修复自动控制原理回答。"), HumanMessage(content=prompt)],
        [],
    )
    return {
        "messages": [response],
        "draft": str(response.content),
        "retry_count": int(state.get("retry_count", 0)) + 1,
        "verification": {},
    }


def verification_route(state: dict[str, Any], *, max_repairs: int = 1) -> str:
    if state.get("verification", {}).get("passed"):
        return "finalize"
    if int(state.get("retry_count", 0)) < max_repairs:
        return "repair"
    return "fallback"

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Callable

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from ...persistence.repositories import TutorRepository, user_hash
from ..nodes.memory import memory_score


def _tokens(text: str) -> set[str]:
    lowered = text.lower()
    tokens = set(re.findall(r"[a-z0-9]+", lowered))
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", text))
    tokens.update(chinese[index : index + 2] for index in range(max(0, len(chinese) - 1)))
    return {token for token in tokens if token}


def _similarity(query: str, candidate: str) -> float:
    query_tokens = _tokens(query)
    candidate_tokens = _tokens(candidate)
    if not query_tokens or not candidate_tokens:
        return 0.0
    overlap = len(query_tokens & candidate_tokens)
    return overlap / math_sqrt_product(len(query_tokens), len(candidate_tokens))


def math_sqrt_product(left: int, right: int) -> float:
    return (left * right) ** 0.5 or 1.0


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def build_memory_recall_tool(
    store: TutorRepository,
    *,
    user_id_hash: str,
    thread_id_hash: str,
    decay_rate: float = 0.05,
    now: Callable[[], datetime] | None = None,
):
    clock = now or (lambda: datetime.now(timezone.utc))

    @tool("memory_recall")
    def memory_recall(query: str, limit: int = 5) -> str:
        """Recall the current thread summary and relevant long-term learning entities."""
        current = clock()
        scored: list[dict] = []
        for entity in store.list_entities(user_id_hash):
            candidate = " ".join(
                [
                    entity["entity_key"],
                    entity["entity_type"],
                    json.dumps(entity["value"], ensure_ascii=False, sort_keys=True),
                ]
            )
            age_days = max(0.0, (current - _parse_time(entity["last_seen_at"])).total_seconds() / 86400)
            item = dict(entity)
            item["score"] = round(
                memory_score(
                    similarity=_similarity(query, candidate),
                    importance=float(entity["importance"]),
                    age_days=age_days,
                    decay_rate=decay_rate,
                ),
                6,
            )
            scored.append(item)
        scored.sort(key=lambda item: (-item["score"], item["entity_key"]))
        summary_row = store.get_summary(thread_id_hash)
        payload = {
            "kind": "memory",
            "summary": summary_row["summary"] if summary_row else "",
            "items": scored[: max(1, min(int(limit), 5))],
        }
        return json.dumps(payload, ensure_ascii=False)

    return memory_recall


def build_runtime_memory_recall_tool(
    store: TutorRepository,
    *,
    decay_rate: float = 0.05,
    now: Callable[[], datetime] | None = None,
):
    clock = now or (lambda: datetime.now(timezone.utc))

    @tool("memory_recall")
    def memory_recall(query: str, limit: int = 5, runtime: ToolRuntime = None) -> str:
        """Recall the current thread summary and relevant long-term learning entities."""
        if runtime is None or runtime.context is None:
            return json.dumps({"kind": "memory", "summary": "", "items": []}, ensure_ascii=False)
        context = runtime.context
        bound_tool = build_memory_recall_tool(
            store,
            user_id_hash=context.user_id_hash,
            thread_id_hash=user_hash(context.thread_id),
            decay_rate=decay_rate,
            now=clock,
        )
        return bound_tool.invoke({"query": query, "limit": limit})

    return memory_recall

from __future__ import annotations

import json
import re
from typing import Any

from .persistence.repositories import TutorRepository, user_hash


_SECRET_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9_-]+", re.IGNORECASE),
    re.compile(
        r"\b[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
    ),
)


def sanitized_summary(value: Any, *, max_chars: int = 500) -> str:
    if isinstance(value, str):
        summary = value
    else:
        summary = json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)
    for pattern in _SECRET_PATTERNS:
        summary = pattern.sub("[REDACTED]", summary)
    return summary[:max_chars]


class TelemetryRecorder:
    def __init__(self, store: TutorRepository):
        self.store = store

    def start_run(
        self,
        *,
        run_id: str,
        user_id: str,
        thread_id: str,
        channel: str,
    ) -> None:
        self.store.create_agent_run(
            run_id=run_id,
            user_id_hash=user_hash(user_id),
            thread_id_hash=user_hash(thread_id),
            channel=channel,
        )

    def record_step(
        self,
        *,
        run_id: str,
        node: str,
        attempt: int,
        status: str,
        duration_ms: float,
        input_data: Any,
        output_data: Any,
        error_type: str | None = None,
    ) -> None:
        self.store.add_agent_step(
            run_id=run_id,
            node=node,
            attempt=attempt,
            status=status,
            duration_ms=duration_ms,
            input_summary=sanitized_summary(input_data),
            output_summary=sanitized_summary(output_data),
            error_type=error_type,
        )

    def finish_run(
        self,
        *,
        run_id: str,
        status: str,
        path: list[str] | None = None,
        confidence: str | None = None,
        answered_from_materials: bool | None = None,
        tool_calls: int = 0,
        model_tokens: int = 0,
        duration_ms: float | None = None,
        fallback_reason: str | None = None,
    ) -> None:
        self.store.finish_agent_run(
            run_id=run_id,
            status=status,
            path=path,
            confidence=confidence,
            answered_from_materials=answered_from_materials,
            tool_calls=tool_calls,
            model_tokens=model_tokens,
            duration_ms=duration_ms,
            fallback_reason=fallback_reason,
        )

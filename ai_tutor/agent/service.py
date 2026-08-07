from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import Any

from ..config import Settings
from ..observability import TelemetryRecorder
from ..persistence.repositories import TutorRepository, user_hash
from .nodes.finalization import fallback_answer
from .result import AnswerResult
from .state import RuntimeContext, initial_state


@dataclass
class AgentApplication:
    graph: Any
    store: TutorRepository
    telemetry: TelemetryRecorder
    settings: Settings

    async def answer(
        self,
        question: str,
        *,
        user_id: str,
        thread_id: str | None = None,
        channel: str = "api",
    ) -> AnswerResult:
        stable_thread_id = thread_id or f"{channel}:{uuid.uuid4()}"
        run_id = str(uuid.uuid4())
        user_id_hash = user_hash(user_id)
        context = RuntimeContext(
            user_id_hash=user_id_hash,
            thread_id=stable_thread_id,
            channel=channel,
            repository=self.store,
            telemetry=self.telemetry,
            max_tool_steps=self.settings.max_tool_steps,
            max_repairs=self.settings.max_repairs,
        )
        self.telemetry.start_run(
            run_id=run_id,
            user_id=user_id,
            thread_id=stable_thread_id,
            channel=channel,
        )
        started = time.monotonic()
        state = initial_state(
            question,
            channel=channel,
            request_id=run_id,
            deadline=started + self.settings.graph_timeout_seconds,
        )
        try:
            async with asyncio.timeout(self.settings.graph_timeout_seconds):
                final_state = await self.graph.ainvoke(
                    state,
                    config={"configurable": {"thread_id": stable_thread_id}},
                    context=context,
                )
        except TimeoutError:
            final_state = {
                **state,
                **fallback_answer({**state, "fallback_reason": "graph_timeout"}),
            }
            self.telemetry.finish_run(
                run_id=run_id,
                status="timeout",
                path=list(final_state.get("path", [])),
                confidence="low",
                answered_from_materials=False,
                duration_ms=(time.monotonic() - started) * 1000,
                fallback_reason="graph_timeout",
            )

        return AnswerResult(
            answer=str(final_state.get("answer", "")),
            topic=str(final_state.get("topic", "其他")),
            confidence=str(final_state.get("confidence", "low")),
            answered_from_materials=bool(final_state.get("answered_from_materials", False)),
            sources=list(final_state.get("sources", [])),
            question_id=final_state.get("question_id"),
            similar_questions=final_state.get("similar_questions") or None,
            thread_id=stable_thread_id,
            run_id=run_id,
        )

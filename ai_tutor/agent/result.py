from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AnswerResult:
    answer: str
    topic: str
    confidence: str
    answered_from_materials: bool
    sources: list[Any]
    question_id: int | None = None
    similar_questions: list[dict[str, Any]] | None = None
    thread_id: str | None = None
    run_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        serialized_sources = [
            source.as_source() if hasattr(source, "as_source") else dict(source)
            for source in self.sources
        ]
        result: dict[str, Any] = {
            "answer": self.answer,
            "topic": self.topic,
            "confidence": self.confidence,
            "answered_from_materials": self.answered_from_materials,
            "sources": serialized_sources,
            "question_id": self.question_id,
        }
        if self.similar_questions:
            result["similar_questions"] = self.similar_questions
        if self.thread_id:
            result["thread_id"] = self.thread_id
        if self.run_id:
            result["run_id"] = self.run_id
        return result

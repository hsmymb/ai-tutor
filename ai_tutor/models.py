from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .retrieval.models import RetrievedChunk


@dataclass(frozen=True)
class AnswerResult:
    answer: str
    topic: str
    confidence: str
    answered_from_materials: bool
    sources: list[RetrievedChunk]
    question_id: int | None = None
    similar_questions: list[dict[str, Any]] | None = None

    def as_dict(self) -> dict[str, Any]:
        result = {
            "answer": self.answer,
            "topic": self.topic,
            "confidence": self.confidence,
            "answered_from_materials": self.answered_from_materials,
            "sources": [source.as_source() for source in self.sources],
            "question_id": self.question_id,
        }
        if self.similar_questions:
            result["similar_questions"] = self.similar_questions
        return result

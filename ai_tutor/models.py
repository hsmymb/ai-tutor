from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TextChunk:
    material_id: int
    text: str
    source_file: str
    locator: str
    title: str = ""
    topic: str = "其他"
    chunk_index: int = 0


@dataclass(frozen=True)
class RetrievedChunk(TextChunk):
    id: int = 0
    score: float = 0.0

    def as_source(self) -> dict[str, Any]:
        return {
            "chunk_id": self.id,
            "source_file": self.source_file,
            "locator": self.locator,
            "title": self.title,
            "topic": self.topic,
            "score": round(self.score, 4),
        }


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


@dataclass(frozen=True)
class ExtractedSection:
    text: str
    locator: str
    title: str = ""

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
class ExtractedSection:
    text: str
    locator: str
    title: str = ""

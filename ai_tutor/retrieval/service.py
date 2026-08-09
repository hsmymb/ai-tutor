from __future__ import annotations

from pathlib import Path
from typing import Any

from ..persistence.repositories import TutorRepository
from .embeddings import EmbeddingClient
from .ingestion import ingest_material


class RetrievalService:
    def __init__(
        self,
        *,
        store: TutorRepository,
        embedding_client: EmbeddingClient,
        confidence_threshold: float = 0.18,
        topic_boost: float = 0.08,
    ) -> None:
        self.store = store
        self.embedding_client = embedding_client
        self.confidence_threshold = confidence_threshold
        self.topic_boost = topic_boost

    def search(self, *, query: str, topic: str = "其他", limit: int = 5) -> list[dict[str, Any]]:
        bounded_limit = max(1, min(int(limit), 8))
        query_embedding = self.embedding_client.embed(query)
        chunks = self.store.search_chunks(
            query_embedding,
            topic=topic,
            limit=bounded_limit,
            topic_boost=self.topic_boost,
        )
        return [
            {
                "chunk_id": chunk.id,
                "material_id": chunk.material_id,
                "source_file": chunk.source_file,
                "locator": chunk.locator,
                "title": chunk.title,
                "topic": chunk.topic,
                "score": round(chunk.score, 4),
                "text": chunk.text[:1200],
            }
            for chunk in chunks
            if chunk.score >= self.confidence_threshold
        ]

    def ingest(self, *, path: Path, name: str | None = None) -> dict[str, int | str]:
        return ingest_material(
            store=self.store,
            embedding_client=self.embedding_client,
            path=path,
            name=name,
        )

    def add_teacher_supplement(
        self,
        *,
        question_id: int,
        text: str,
        topic: str,
        teacher: str = "teacher",
    ) -> int:
        return self.store.add_supplement_chunk(
            question_id=question_id,
            text=text,
            topic=topic,
            embedding=self.embedding_client.embed(text),
            teacher=teacher,
        )

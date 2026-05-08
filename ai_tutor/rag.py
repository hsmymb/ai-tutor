from __future__ import annotations

from dataclasses import replace

from .chunking import classify_topic
from .embeddings import EmbeddingClient
from .llm import LLMClient
from .models import AnswerResult, RetrievedChunk
from .storage import SQLiteStore


class RagService:
    def __init__(
        self,
        *,
        store: SQLiteStore,
        embedding_client: EmbeddingClient,
        llm_client: LLMClient,
        retrieval_limit: int = 5,
        confidence_threshold: float = 0.18,
    ):
        self.store = store
        self.embedding_client = embedding_client
        self.llm_client = llm_client
        self.retrieval_limit = retrieval_limit
        self.confidence_threshold = confidence_threshold

    def answer(self, question: str, *, user_id: str = "anonymous") -> AnswerResult:
        clean_question = question.strip()
        topic = classify_topic(clean_question)
        query_embedding = self.embedding_client.embed(clean_question)
        retrieved = self.store.search_chunks(query_embedding, topic=topic, limit=self.retrieval_limit)
        supported = [chunk for chunk in retrieved if chunk.score >= self.confidence_threshold]

        # 混合模式：始终调用 LLM，有资料就用资料辅助，没资料就靠 LLM 自身知识
        answer = self.llm_client.generate_answer(clean_question, supported, topic)

        if supported:
            # 有课程资料依据 → 高/中置信度
            if "依据来源" not in answer:
                answer = answer.rstrip() + "\n\n依据来源：\n" + "\n".join(
                    f"- {chunk.source_file} {chunk.locator} {chunk.title}".strip() for chunk in supported[:3]
                )
            result = AnswerResult(
                answer=answer,
                topic=topic,
                confidence="high" if supported[0].score >= self.confidence_threshold + 0.08 else "medium",
                answered_from_materials=True,
                sources=supported,
            )
        else:
            # 无课程资料 → LLM 基于自身知识回答，标记为低置信度供老师复核
            result = AnswerResult(
                answer=answer,
                topic=topic,
                confidence="low",
                answered_from_materials=False,
                sources=[],
            )
        question_id = self.store.log_question(
            user_id=user_id,
            question=clean_question,
            answer=result.answer,
            topic=result.topic,
            confidence=result.confidence,
            answered_from_materials=result.answered_from_materials,
            sources=[source.as_source() for source in result.sources],
        )
        return replace(result, question_id=question_id)

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ...persistence.analytics import AnalyticsRepository
from ...persistence.repositories import TutorRepository
from ...retrieval.embeddings import EmbeddingClient


def create_review_router(
    *,
    repository: TutorRepository,
    analytics: AnalyticsRepository,
    embedding_client: EmbeddingClient,
    get_current_user: Callable[..., Any],
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/review/unanswered")
    def unanswered(
        user: dict = Depends(get_current_user),
        topic: str | None = Query(default=None),
    ) -> list[dict[str, Any]]:
        return repository.unanswered(topic=topic)

    @router.post("/api/v1/review/batch-dismiss")
    async def batch_dismiss(request: Request, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        ids = (await request.json()).get("question_ids", [])
        if not ids:
            raise HTTPException(status_code=400, detail="缺少 question_ids")
        return {"ok": True, "dismissed": repository.batch_dismiss(ids)}

    @router.get("/api/v1/review/negative-feedback")
    def negative_feedback(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return repository.negative_feedback_questions()

    @router.post("/api/v1/review/feedback-notes")
    async def feedback_notes(request: Request, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        body = await request.json()
        question_id = body.get("question_id")
        if not question_id:
            raise HTTPException(status_code=400, detail="缺少 question_id")
        repository.update_feedback_notes(int(question_id), body.get("notes", ""))
        return {"ok": True}

    @router.get("/api/v1/dashboard/feedback-by-topic")
    def feedback_by_topic(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return analytics.feedback_by_topic()

    @router.post("/api/v1/review/supplement")
    async def supplement(request: Request, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        body = await request.json()
        question_id = body.get("question_id")
        supplement_text = body.get("text", "").strip()
        if not question_id or not supplement_text:
            raise HTTPException(status_code=400, detail="缺少 question_id 或 text")
        topic = repository.get_question_topic(int(question_id))
        if not topic:
            raise HTTPException(status_code=404, detail="问题不存在")
        repository.add_supplement_chunk(
            question_id=int(question_id),
            text=supplement_text,
            topic=topic,
            embedding=embedding_client.embed(supplement_text),
            teacher=user.get("sub", "teacher"),
        )
        repository.mark_reviewed(int(question_id), supplement_text)
        return {"ok": True, "message": "补充内容已入库"}

    return router

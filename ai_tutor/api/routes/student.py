from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ...config import Settings
from ...integrations.miniprogram import MiniProgramClient
from ...persistence.analytics import AnalyticsRepository
from ...persistence.repositories import TutorRepository, user_hash
from ..dependencies import create_access_token


def create_student_router(
    *,
    repository: TutorRepository,
    analytics: AnalyticsRepository,
    settings: Settings,
    miniprogram_client: MiniProgramClient | None,
    get_current_user: Callable[..., Any],
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/similar-questions")
    def similar_questions(question_id: int = Query(...), user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        embedding = repository.get_question_embedding(question_id)
        if not embedding:
            return []
        return repository.similar_questions(embedding, exclude_id=question_id, limit=3)

    @router.post("/api/v1/miniprogram/auth")
    async def miniprogram_auth(request: Request) -> dict[str, Any]:
        if not miniprogram_client:
            raise HTTPException(status_code=503, detail="Mini Program not configured")
        code = (await request.json()).get("code", "")
        if not code:
            raise HTTPException(status_code=400, detail="Missing code parameter")
        try:
            session = miniprogram_client.code_to_session(code)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        openid = session.get("openid")
        if not openid:
            raise HTTPException(status_code=502, detail="Failed to obtain openid")
        token = create_access_token({"sub": openid}, settings.jwt_secret)
        return {"access_token": token, "token_type": "bearer", "openid": openid}

    @router.get("/api/v1/history")
    def history(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: dict = Depends(get_current_user),
    ) -> dict[str, Any]:
        return repository.user_question_history(
            user_hash(user.get("sub", "")), page=page, page_size=page_size
        )

    @router.post("/api/v1/feedback")
    async def feedback(request: Request, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        body = await request.json()
        question_id = body.get("question_id")
        if not question_id:
            raise HTTPException(status_code=400, detail="Missing question_id")
        repository.record_feedback(int(question_id), useful=bool(body.get("useful", True)))
        return {"ok": True}

    @router.get("/api/v1/user/stats")
    def user_stats(user: dict = Depends(get_current_user)) -> dict[str, Any]:
        return analytics.user_stats(user_hash(user.get("sub", "")))

    @router.get("/api/v1/user/streak")
    def user_streak(user: dict = Depends(get_current_user)) -> dict[str, Any]:
        return analytics.user_streak(user_hash(user.get("sub", "")))

    @router.get("/api/v1/suggestions")
    def suggestions(user: dict = Depends(get_current_user)) -> list[dict[str, str]]:
        return analytics.suggestions(user_hash(user.get("sub", "")))

    return router

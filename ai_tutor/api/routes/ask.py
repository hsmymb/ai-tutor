from __future__ import annotations

import logging
from typing import Any, Callable

from fastapi import APIRouter, Depends

from ..dependencies import verify_access_token
from ..schemas import AskRequest


def create_ask_router(
    *,
    get_agent_application: Callable[[], Any],
    oauth2_scheme: Any,
    jwt_secret: str,
    check_rate_limit: Callable[[str], None],
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/v1/ask")
    async def api_ask(
        payload: AskRequest,
        token: str | None = Depends(oauth2_scheme),
    ) -> dict[str, Any]:
        user_id = payload.user_id
        if token:
            try:
                token_data = verify_access_token(token, jwt_secret)
                user_id = token_data.get("sub", payload.user_id)
            except Exception as exc:
                logging.getLogger("ai_tutor.auth").debug(
                    "JWT validation failed; using request user_id: %s", exc
                )
        check_rate_limit(f"ask:{user_id}")
        result = await get_agent_application().answer(
            payload.question,
            user_id=user_id,
            thread_id=payload.thread_id,
            channel="api",
        )
        return result.as_dict()

    return router

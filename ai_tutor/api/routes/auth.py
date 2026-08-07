from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, Request

from ...config import Settings
from ..auth import verify_admin_credentials
from ..dependencies import create_access_token
from ..schemas import LoginRequest


def create_auth_router(settings: Settings, get_current_user: Callable[..., Any]) -> APIRouter:
    router = APIRouter()

    @router.post("/api/auth/login")
    async def template_login(request: Request) -> dict[str, Any]:
        body = await request.json()
        username = body.get("userName", "")
        verify_admin_credentials(username, body.get("password", ""), settings)
        token = create_access_token({"sub": username}, settings.jwt_secret)
        return {"code": 200, "msg": "success", "data": {"token": token, "refreshToken": token}}

    @router.get("/api/user/info")
    async def template_user_info(token_data: dict = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "code": 200,
            "msg": "success",
            "data": {
                "buttons": [],
                "roles": ["R_SUPER"],
                "userId": 1,
                "userName": token_data.get("sub", "admin"),
                "email": "admin@example.com",
                "avatar": "",
            },
        }

    @router.get("/api/v3/system/menus")
    async def template_menus() -> dict[str, Any]:
        return {"code": 200, "msg": "success", "data": []}

    @router.post("/api/v1/auth/login")
    async def api_login(payload: LoginRequest) -> dict[str, Any]:
        verify_admin_credentials(payload.username, payload.password, settings)
        token = create_access_token({"sub": payload.username}, settings.jwt_secret)
        return {"access_token": token, "token_type": "bearer"}

    return router

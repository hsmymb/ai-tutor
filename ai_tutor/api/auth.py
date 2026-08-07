from __future__ import annotations

import base64
import logging
import secrets
from typing import Any, Callable

import bcrypt
from fastapi import Depends, HTTPException, Request, status

from ..config import Settings
from .dependencies import verify_access_token


def verify_admin_credentials(username: str, password: str, settings: Settings) -> None:
    if not settings.admin_password_hash:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Admin auth not configured")
    correct_user = secrets.compare_digest(username, settings.admin_username)
    correct_pass = bcrypt.checkpw(password.encode("utf-8"), settings.admin_password_hash.encode("utf-8"))
    if not (correct_user and correct_pass):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password")


def create_current_user_dependency(settings: Settings, oauth2_scheme: Any) -> Callable[..., Any]:
    async def get_current_user(request: Request, token: str | None = Depends(oauth2_scheme)) -> dict[str, Any]:
        jwt_token = token
        if not jwt_token:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                jwt_token = auth_header[7:]
            elif auth_header:
                jwt_token = auth_header
        if not jwt_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return verify_access_token(jwt_token, settings.jwt_secret)

    return get_current_user


def create_basic_admin_checker(settings: Settings) -> Callable[[Request], None]:
    def check_admin_auth(request: Request) -> None:
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Basic "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Basic"},
            )
        try:
            decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
            username, _, password = decoded.partition(":")
        except Exception as exc:
            logging.getLogger("ai_tutor.auth").debug("Basic Auth decode failed: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
                headers={"WWW-Authenticate": "Basic"},
            ) from exc
        verify_admin_credentials(username, password, settings)

    return check_admin_auth

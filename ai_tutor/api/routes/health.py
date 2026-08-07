from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter

from ...config import Settings
from ...persistence.repositories import TutorRepository


def create_health_router(repository: TutorRepository, settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/health/ready")
    def health_ready() -> dict[str, Any]:
        issues: list[str] = []
        database_error = repository.check_db_connection()
        if database_error:
            issues.append(f"database: {database_error}")
        if not settings.upload_dir.exists():
            issues.append(f"upload_dir not found: {settings.upload_dir}")
        elif not os.access(settings.upload_dir, os.W_OK):
            issues.append(f"upload_dir not writable: {settings.upload_dir}")
        if issues:
            return {"status": "not_ready", "issues": issues}
        return {"status": "ready", "database": "ok", "upload_dir": "ok"}

    return router

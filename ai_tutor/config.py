from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_path: Path = Path("data/ai_tutor.db")
    upload_dir: Path = Path("data/uploads")
    wechat_token: str = "change-me"
    wechat_sync_timeout_seconds: float = 4.2
    wechat_answer_max_chars: int = 580
    admin_username: str = "admin"
    admin_password_hash: str = ""
    jwt_secret: str = "change-me-jwt-secret"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_path=Path(os.getenv("AI_TUTOR_DB", "data/ai_tutor.db")),
            upload_dir=Path(os.getenv("AI_TUTOR_UPLOAD_DIR", "data/uploads")),
            wechat_token=os.getenv("WECHAT_TOKEN", "change-me"),
            wechat_sync_timeout_seconds=float(os.getenv("WECHAT_SYNC_TIMEOUT_SECONDS", "4.2")),
            wechat_answer_max_chars=int(os.getenv("WECHAT_ANSWER_MAX_CHARS", "580")),
            admin_username=os.getenv("ADMIN_USERNAME", "admin"),
            admin_password_hash=os.getenv("ADMIN_PASSWORD_HASH", ""),
            jwt_secret=os.getenv("JWT_SECRET", "change-me-jwt-secret"),
        )

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_path: Path = Path("data/ai_tutor.db")
    upload_dir: Path = Path("data/uploads")
    wechat_token: str = "change-me"
    wechat_encoding_aes_key: str = ""
    wechat_appid: str = ""
    wechat_sync_timeout_seconds: float = 4.2
    wechat_answer_max_chars: int = 580
    admin_username: str = "admin"
    admin_password_hash: str = ""
    admin_frontend_url: str = "/ai-tutor/qa"
    jwt_secret: str = "change-me-jwt-secret"
    cors_origins: str = "http://localhost:5173,http://localhost:5174,http://localhost:5175,http://127.0.0.1:5173"
    miniprogram_appid: str = ""
    miniprogram_secret: str = ""
    max_upload_size: int = 52428800  # 50MB
    confidence_threshold: float = 0.18
    topic_boost: float = 0.08
    thread_pool_workers: int = 4
    rate_limit_max_requests: int = 20
    rate_limit_window_seconds: int = 60
    checkpoint_path: Path = Path("data/langgraph_checkpoints.db")
    max_tool_steps: int = 6
    max_repairs: int = 1
    recent_turns: int = 8
    graph_timeout_seconds: float = 45.0
    memory_decay_rate: float = 0.05
    memory_retention_days: int = 180

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_path=Path(os.getenv("AI_TUTOR_DB", "data/ai_tutor.db")),
            upload_dir=Path(os.getenv("AI_TUTOR_UPLOAD_DIR", "data/uploads")),
            wechat_token=os.getenv("WECHAT_TOKEN", "change-me"),
            wechat_encoding_aes_key=os.getenv("WECHAT_ENCODING_AES_KEY", ""),
            wechat_appid=os.getenv("WECHAT_APPID", ""),
            wechat_sync_timeout_seconds=float(os.getenv("WECHAT_SYNC_TIMEOUT_SECONDS", "4.2")),
            wechat_answer_max_chars=int(os.getenv("WECHAT_ANSWER_MAX_CHARS", "580")),
            admin_username=os.getenv("ADMIN_USERNAME", "admin"),
            admin_password_hash=os.getenv("ADMIN_PASSWORD_HASH", ""),
            admin_frontend_url=os.getenv("ADMIN_FRONTEND_URL", "/ai-tutor/qa"),
            jwt_secret=os.getenv("JWT_SECRET", "change-me-jwt-secret"),
            cors_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:5174,http://localhost:5175,http://127.0.0.1:5173"),
            miniprogram_appid=os.getenv("MINIPROGRAM_APPID", ""),
            miniprogram_secret=os.getenv("MINIPROGRAM_SECRET", ""),
            max_upload_size=int(os.getenv("MAX_UPLOAD_SIZE", "52428800")),
            confidence_threshold=float(os.getenv("CONFIDENCE_THRESHOLD", "0.18")),
            topic_boost=float(os.getenv("TOPIC_BOOST", "0.08")),
            thread_pool_workers=int(os.getenv("THREAD_POOL_WORKERS", "4")),
            rate_limit_max_requests=int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "20")),
            rate_limit_window_seconds=int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
            checkpoint_path=Path(os.getenv("LANGGRAPH_CHECKPOINT_DB", "data/langgraph_checkpoints.db")),
            max_tool_steps=int(os.getenv("AGENT_MAX_TOOL_STEPS", "6")),
            max_repairs=int(os.getenv("AGENT_MAX_REPAIRS", "1")),
            recent_turns=int(os.getenv("AGENT_RECENT_TURNS", "8")),
            graph_timeout_seconds=float(os.getenv("AGENT_GRAPH_TIMEOUT_SECONDS", "45.0")),
            memory_decay_rate=float(os.getenv("AGENT_MEMORY_DECAY_RATE", "0.05")),
            memory_retention_days=int(os.getenv("AGENT_MEMORY_RETENTION_DAYS", "180")),
        )

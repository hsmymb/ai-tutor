from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from fastapi import HTTPException


class SQLiteRateLimiter:
    def __init__(self, path: Path, *, max_requests: int, window_seconds: float):
        self.path = path
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path))
        try:
            connection.execute("CREATE TABLE IF NOT EXISTS rate_limit (key TEXT NOT NULL, ts REAL NOT NULL)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_rl_key_ts ON rate_limit(key, ts)")
            connection.commit()
        finally:
            connection.close()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        connection = sqlite3.connect(str(self.path))
        try:
            connection.execute("DELETE FROM rate_limit WHERE key = ? AND ts < ?", (key, cutoff))
            count = connection.execute(
                "SELECT COUNT(*) FROM rate_limit WHERE key = ?", (key,)
            ).fetchone()[0]
            if count >= self.max_requests:
                raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
            connection.execute("INSERT INTO rate_limit (key, ts) VALUES (?, ?)", (key, now))
            connection.commit()
        finally:
            connection.close()

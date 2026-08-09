from __future__ import annotations

import sqlite3
from pathlib import Path


AGENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL UNIQUE,
    thread_id_hash TEXT NOT NULL,
    user_id_hash TEXT NOT NULL,
    channel TEXT NOT NULL,
    status TEXT NOT NULL,
    path TEXT NOT NULL DEFAULT '[]',
    confidence TEXT,
    answered_from_materials INTEGER,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    model_tokens INTEGER NOT NULL DEFAULT 0,
    duration_ms REAL,
    fallback_reason TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    node TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    status TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    input_summary TEXT NOT NULL,
    output_summary TEXT NOT NULL,
    error_type TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES agent_runs(run_id)
);
CREATE TABLE IF NOT EXISTS conversation_summaries (
    thread_id_hash TEXT PRIMARY KEY,
    summary TEXT NOT NULL,
    through_message_count INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id_hash TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    value_json TEXT NOT NULL,
    importance REAL NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id_hash, entity_key)
);
CREATE INDEX IF NOT EXISTS idx_agent_steps_run ON agent_steps(run_id);
CREATE INDEX IF NOT EXISTS idx_entities_user ON conversation_entities(user_id_hash);
"""


def connect_sqlite(path: str | Path) -> sqlite3.Connection:
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    return connection


def apply_agent_migrations(connection: sqlite3.Connection) -> None:
    connection.executescript(AGENT_SCHEMA)

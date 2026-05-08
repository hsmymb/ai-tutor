from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .embeddings import cosine_similarity
from .models import RetrievedChunk


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def user_hash(user_id: str) -> str:
    return hashlib.sha256((user_id or "anonymous").encode("utf-8")).hexdigest()


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._connection() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS materials (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    source_file TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    material_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    source_file TEXT NOT NULL,
                    locator TEXT NOT NULL,
                    title TEXT,
                    topic TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(material_id) REFERENCES materials(id)
                );
                CREATE TABLE IF NOT EXISTS questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id_hash TEXT NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    answered_from_materials INTEGER NOT NULL,
                    sources TEXT NOT NULL,
                    feedback TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pending_answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id_hash TEXT NOT NULL,
                    question TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    consumed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS wechat_seen (
                    msg_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL
                );
                """
            )

    def add_material(self, name: str, source_file: str, file_type: str) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                "INSERT INTO materials (name, source_file, file_type, uploaded_at) VALUES (?, ?, ?, ?)",
                (name, source_file, file_type, utc_now()),
            )
            return int(cursor.lastrowid)

    def add_chunk(
        self,
        *,
        material_id: int,
        text: str,
        source_file: str,
        locator: str,
        title: str,
        topic: str,
        embedding: list[float],
    ) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO chunks (material_id, text, source_file, locator, title, topic, embedding, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (material_id, text, source_file, locator, title, topic, json.dumps(embedding), utc_now()),
            )
            return int(cursor.lastrowid)

    def search_chunks(
        self,
        query_embedding: list[float],
        *,
        topic: str = "其他",
        limit: int = 5,
    ) -> list[RetrievedChunk]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, material_id, text, source_file, locator, title, topic, embedding
                FROM chunks
                """
            ).fetchall()
        scored: list[RetrievedChunk] = []
        for row in rows:
            embedding = json.loads(row["embedding"])
            score = cosine_similarity(query_embedding, embedding)
            if topic != "其他" and row["topic"] == topic:
                score += 0.08
            scored.append(
                RetrievedChunk(
                    id=int(row["id"]),
                    material_id=int(row["material_id"]),
                    text=row["text"],
                    source_file=row["source_file"],
                    locator=row["locator"],
                    title=row["title"] or "",
                    topic=row["topic"],
                    score=score,
                )
            )
        scored.sort(key=lambda chunk: chunk.score, reverse=True)
        return scored[:limit]

    def log_question(
        self,
        *,
        user_id: str,
        question: str,
        answer: str,
        topic: str,
        confidence: str,
        answered_from_materials: bool,
        sources: list[dict[str, Any]],
    ) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO questions (
                    user_id_hash, question, answer, topic, confidence,
                    answered_from_materials, sources, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_hash(user_id),
                    question,
                    answer,
                    topic,
                    confidence,
                    1 if answered_from_materials else 0,
                    json.dumps(sources, ensure_ascii=False),
                    utc_now(),
                ),
            )
            return int(cursor.lastrowid)

    def get_last_question_id(self, user_id: str) -> int | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT id FROM questions WHERE user_id_hash = ? ORDER BY id DESC LIMIT 1",
                (user_hash(user_id),),
            ).fetchone()
        return int(row["id"]) if row else None

    def record_feedback(self, question_id: int, *, useful: bool) -> None:
        with self._connection() as conn:
            conn.execute(
                "UPDATE questions SET feedback = ? WHERE id = ?",
                ("useful" if useful else "not_useful", question_id),
            )

    def analytics(self, date_from: str | None = None, date_to: str | None = None) -> dict[str, Any]:
        where, params = self._date_filter(date_from, date_to)
        with self._connection() as conn:
            total = conn.execute(f"SELECT COUNT(*) AS n FROM questions {where}", params).fetchone()["n"]
            low = conn.execute(
                f"SELECT COUNT(*) AS n FROM questions {where} {'AND' if where else 'WHERE'} confidence = 'low'",
                params,
            ).fetchone()["n"]
            material_hits = conn.execute(
                f"SELECT COUNT(*) AS n FROM questions {where} {'AND' if where else 'WHERE'} answered_from_materials = 1",
                params,
            ).fetchone()["n"]
            topics = conn.execute(
                f"SELECT topic, COUNT(*) AS n FROM questions {where} GROUP BY topic ORDER BY n DESC",
                params,
            ).fetchall()
            feedback = conn.execute(
                f"SELECT feedback, COUNT(*) AS n FROM questions {where} GROUP BY feedback",
                params,
            ).fetchall()
        feedback_counts = {"useful": 0, "not_useful": 0, "missing": 0}
        for row in feedback:
            key = row["feedback"] or "missing"
            feedback_counts[key] = int(row["n"])
        return {
            "total_questions": int(total),
            "topic_counts": {row["topic"]: int(row["n"]) for row in topics},
            "low_confidence_count": int(low),
            "material_hit_rate": round((int(material_hits) / int(total)) if total else 0.0, 4),
            "feedback": feedback_counts,
        }

    def unanswered(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, question, answer, topic, confidence, sources, feedback, created_at
                FROM questions
                WHERE confidence = 'low' OR feedback = 'not_useful'
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "id": int(row["id"]),
                "question": row["question"],
                "answer": row["answer"],
                "topic": row["topic"],
                "confidence": row["confidence"],
                "sources": json.loads(row["sources"]),
                "feedback": row["feedback"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def cache_pending_answer(self, user_id: str, question: str, payload: dict[str, Any]) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO pending_answers (user_id_hash, question, payload, consumed, created_at)
                VALUES (?, ?, ?, 0, ?)
                """,
                (user_hash(user_id), question, json.dumps(payload, ensure_ascii=False), utc_now()),
            )
            return int(cursor.lastrowid)

    def latest_pending_answer(self, user_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT id, payload FROM pending_answers
                WHERE user_id_hash = ? AND consumed = 0
                ORDER BY id DESC
                LIMIT 1
                """,
                (user_hash(user_id),),
            ).fetchone()
            if not row:
                return None
            conn.execute("UPDATE pending_answers SET consumed = 1 WHERE id = ?", (row["id"],))
        return json.loads(row["payload"])

    def mark_wechat_seen(self, msg_id: str) -> bool:
        if not msg_id:
            return False
        try:
            with self._connection() as conn:
                conn.execute("INSERT INTO wechat_seen (msg_id, created_at) VALUES (?, ?)", (msg_id, utc_now()))
            return False
        except sqlite3.IntegrityError:
            return True

    # ── Student analytics ──────────────────────────────────────────

    def student_overview(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    user_id_hash,
                    COUNT(*) AS total_questions,
                    MIN(created_at) AS first_ask,
                    MAX(created_at) AS last_ask,
                    SUM(CASE WHEN confidence = 'low' THEN 1 ELSE 0 END) AS low_count,
                    SUM(CASE WHEN feedback = 'not_useful' THEN 1 ELSE 0 END) AS bad_feedback
                FROM questions
                GROUP BY user_id_hash
                ORDER BY total_questions DESC
                """
            ).fetchall()
            result = []
            for row in rows:
                topic_row = conn.execute(
                    "SELECT topic, COUNT(*) AS n FROM questions WHERE user_id_hash = ? GROUP BY topic ORDER BY n DESC LIMIT 1",
                    (row["user_id_hash"],),
                ).fetchone()
                result.append({
                    "user_hash": row["user_id_hash"][:12],
                    "total_questions": int(row["total_questions"]),
                    "first_ask": row["first_ask"],
                    "last_ask": row["last_ask"],
                    "low_confidence_pct": round(int(row["low_count"]) / int(row["total_questions"]) * 100, 1),
                    "bad_feedback_pct": round(int(row["bad_feedback"]) / int(row["total_questions"]) * 100, 1),
                    "top_topic": topic_row["topic"] if topic_row else "无",
                })
        return result

    def student_detail(self, user_hash_prefix: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT user_id_hash FROM questions WHERE user_id_hash LIKE ? LIMIT 1",
                (user_hash_prefix + "%",),
            ).fetchone()
            if not row:
                return None
            full_hash = row["user_id_hash"]
            questions = conn.execute(
                "SELECT question, answer, topic, confidence, feedback, created_at FROM questions WHERE user_id_hash = ? ORDER BY created_at DESC",
                (full_hash,),
            ).fetchall()
            topic_dist = conn.execute(
                "SELECT topic, COUNT(*) AS n FROM questions WHERE user_id_hash = ? GROUP BY topic ORDER BY n DESC",
                (full_hash,),
            ).fetchall()
        return {
            "user_hash": full_hash[:12],
            "total_questions": len(questions),
            "topic_distribution": {r["topic"]: int(r["n"]) for r in topic_dist},
            "questions": [
                {
                    "question": q["question"],
                    "topic": q["topic"],
                    "confidence": q["confidence"],
                    "feedback": q["feedback"],
                    "created_at": q["created_at"],
                }
                for q in questions[:50]
            ],
        }

    def daily_trends(self, date_from: str | None = None, date_to: str | None = None) -> list[dict[str, Any]]:
        where, params = self._date_filter(date_from, date_to)
        with self._connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    SUBSTR(created_at, 1, 10) AS day,
                    COUNT(*) AS questions,
                    COUNT(DISTINCT user_id_hash) AS students
                FROM questions {where}
                GROUP BY day ORDER BY day
                """,
                params,
            ).fetchall()
        return [{"day": r["day"], "questions": int(r["questions"]), "students": int(r["students"])} for r in rows]

    def topic_heatmap(self) -> dict[str, Any]:
        with self._connection() as conn:
            students = conn.execute(
                "SELECT DISTINCT user_id_hash FROM questions ORDER BY user_id_hash"
            ).fetchall()
            topics = conn.execute(
                "SELECT DISTINCT topic FROM questions WHERE topic != '其他' ORDER BY topic"
            ).fetchall()
            data = []
            for i, s in enumerate(students[:20]):
                for j, t in enumerate(topics):
                    row = conn.execute(
                        "SELECT COUNT(*) AS n FROM questions WHERE user_id_hash = ? AND topic = ?",
                        (s["user_id_hash"], t["topic"]),
                    ).fetchone()
                    if int(row["n"]) > 0:
                        data.append([j, i, int(row["n"])])
        return {
            "students": [s["user_id_hash"][:8] for s in students[:20]],
            "topics": [t["topic"] for t in topics],
            "data": data,
        }

    def time_distribution(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    CASE
                        WHEN CAST(SUBSTR(created_at, 12, 2) AS INTEGER) BETWEEN 6 AND 11 THEN '上午'
                        WHEN CAST(SUBSTR(created_at, 12, 2) AS INTEGER) BETWEEN 12 AND 17 THEN '下午'
                        WHEN CAST(SUBSTR(created_at, 12, 2) AS INTEGER) BETWEEN 18 AND 23 THEN '晚上'
                        ELSE '深夜'
                    END AS period,
                    COUNT(*) AS n
                FROM questions
                GROUP BY period
                """
            ).fetchall()
        return [{"period": r["period"], "count": int(r["n"])} for r in rows]

    def struggling_students(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    user_id_hash,
                    COUNT(*) AS total,
                    SUM(CASE WHEN confidence = 'low' THEN 1 ELSE 0 END) AS low_count,
                    SUM(CASE WHEN feedback = 'not_useful' THEN 1 ELSE 0 END) AS bad_count
                FROM questions
                GROUP BY user_id_hash
                HAVING (CAST(low_count AS REAL) / total > 0.5 AND total >= 3)
                    OR (CAST(bad_count AS REAL) / total > 0.5 AND total >= 3)
                ORDER BY low_count DESC
                """
            ).fetchall()
        return [
            {
                "user_hash": r["user_id_hash"][:12],
                "total": int(r["total"]),
                "low_confidence": int(r["low_count"]),
                "bad_feedback": int(r["bad_count"]),
                "warning": "高频低置信" if int(r["low_count"]) > int(r["bad_count"]) else "高频负反馈",
            }
            for r in rows
        ]

    # ── Knowledge base management ─────────────────────────────

    def list_materials(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.name, m.source_file, m.file_type, m.uploaded_at,
                       COUNT(c.id) AS chunk_count
                FROM materials m
                LEFT JOIN chunks c ON c.material_id = m.id
                GROUP BY m.id
                ORDER BY m.uploaded_at DESC
                """
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "name": r["name"],
                "source_file": r["source_file"],
                "file_type": r["file_type"],
                "uploaded_at": r["uploaded_at"],
                "chunk_count": int(r["chunk_count"]),
            }
            for r in rows
        ]

    def list_chunks(self, material_id: int) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, text, locator, title, topic, created_at
                FROM chunks
                WHERE material_id = ?
                ORDER BY id
                """,
                (material_id,),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "text": r["text"],
                "locator": r["locator"],
                "title": r["title"] or "",
                "topic": r["topic"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def delete_material(self, material_id: int) -> bool:
        with self._connection() as conn:
            conn.execute("DELETE FROM chunks WHERE material_id = ?", (material_id,))
            cursor = conn.execute("DELETE FROM materials WHERE id = ?", (material_id,))
            return cursor.rowcount > 0

    def _date_filter(self, date_from: str | None, date_to: str | None) -> tuple[str, tuple[str, ...]]:
        clauses: list[str] = []
        params: list[str] = []
        if date_from:
            clauses.append("created_at >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("created_at <= ?")
            params.append(date_to)
        if not clauses:
            return "", tuple()
        return "WHERE " + " AND ".join(clauses), tuple(params)

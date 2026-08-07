from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from ..retrieval.models import RetrievedChunk
from .database import apply_agent_migrations, connect_sqlite


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def user_hash(user_id: str) -> str:
    return hashlib.sha256((user_id or "anonymous").encode("utf-8")).hexdigest()


class TutorRepository:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._local = threading.local()
        self._connections: set[sqlite3.Connection] = set()
        self._connections_lock = threading.Lock()

    def _get_conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = connect_sqlite(self.path)
            self._local.conn = conn
            with self._connections_lock:
                self._connections.add(conn)
        return conn

    @contextmanager
    def _connection(self):
        conn = self._get_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def close(self) -> None:
        with self._connections_lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            conn.close()
        self._local.conn = None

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
                    feedback_notes TEXT,
                    embedding TEXT,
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

                -- 索引：优化 analytics 和检索查询
                CREATE INDEX IF NOT EXISTS idx_questions_user ON questions(user_id_hash);
                CREATE INDEX IF NOT EXISTS idx_questions_created ON questions(created_at);
                CREATE INDEX IF NOT EXISTS idx_questions_confidence ON questions(confidence);
                CREATE INDEX IF NOT EXISTS idx_questions_topic ON questions(topic);
                CREATE INDEX IF NOT EXISTS idx_chunks_material ON chunks(material_id);
                CREATE INDEX IF NOT EXISTS idx_chunks_topic ON chunks(topic);
                """
            )
            # 迁移：为已有 questions 表添加 embedding 列（如果不存在）
            try:
                conn.execute("SELECT embedding FROM questions LIMIT 1")
            except sqlite3.OperationalError:
                conn.execute("ALTER TABLE questions ADD COLUMN embedding TEXT")
            # 迁移：为已有 questions 表添加 feedback_notes 列（如果不存在）
            try:
                conn.execute("SELECT feedback_notes FROM questions LIMIT 1")
            except sqlite3.OperationalError:
                conn.execute("ALTER TABLE questions ADD COLUMN feedback_notes TEXT")
            apply_agent_migrations(conn)

    def create_agent_run(
        self,
        *,
        run_id: str,
        thread_id_hash: str,
        user_id_hash: str,
        channel: str,
        status: str = "running",
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO agent_runs (
                    run_id, thread_id_hash, user_id_hash, channel, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run_id, thread_id_hash, user_id_hash, channel, status, utc_now()),
            )

    def add_agent_step(
        self,
        *,
        run_id: str,
        node: str,
        attempt: int,
        status: str,
        duration_ms: float,
        input_summary: str,
        output_summary: str,
        error_type: str | None = None,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO agent_steps (
                    run_id, node, attempt, status, duration_ms,
                    input_summary, output_summary, error_type, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    node,
                    attempt,
                    status,
                    duration_ms,
                    input_summary,
                    output_summary,
                    error_type,
                    utc_now(),
                ),
            )

    def finish_agent_run(
        self,
        *,
        run_id: str,
        status: str,
        path: list[str] | None = None,
        confidence: str | None = None,
        answered_from_materials: bool | None = None,
        tool_calls: int = 0,
        model_tokens: int = 0,
        duration_ms: float | None = None,
        fallback_reason: str | None = None,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                UPDATE agent_runs
                SET status = ?, path = ?, confidence = ?, answered_from_materials = ?,
                    tool_calls = ?, model_tokens = ?, duration_ms = ?,
                    fallback_reason = ?, finished_at = ?
                WHERE run_id = ?
                """,
                (
                    status,
                    json.dumps(path or [], ensure_ascii=False),
                    confidence,
                    None if answered_from_materials is None else int(answered_from_materials),
                    tool_calls,
                    model_tokens,
                    duration_ms,
                    fallback_reason,
                    utc_now(),
                    run_id,
                ),
            )

    def get_agent_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_agent_steps(self, run_id: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_steps WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def get_summary(self, thread_id_hash: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM conversation_summaries WHERE thread_id_hash = ?",
                (thread_id_hash,),
            ).fetchone()
        return dict(row) if row else None

    def upsert_summary(
        self,
        thread_id_hash: str,
        summary: str,
        *,
        through_message_count: int,
        updated_at: str | None = None,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO conversation_summaries (
                    thread_id_hash, summary, through_message_count, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(thread_id_hash) DO UPDATE SET
                    summary = excluded.summary,
                    through_message_count = excluded.through_message_count,
                    updated_at = excluded.updated_at
                """,
                (thread_id_hash, summary[:4000], through_message_count, updated_at or utc_now()),
            )

    def upsert_entity(
        self,
        *,
        user_id_hash: str,
        entity_key: str,
        entity_type: str,
        value: Any,
        importance: float,
        seen_at: str | None = None,
    ) -> None:
        timestamp = seen_at or utc_now()
        bounded_importance = max(0.0, min(float(importance), 1.0))
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO conversation_entities (
                    user_id_hash, entity_key, entity_type, value_json, importance,
                    first_seen_at, last_seen_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id_hash, entity_key) DO UPDATE SET
                    entity_type = excluded.entity_type,
                    value_json = excluded.value_json,
                    importance = excluded.importance,
                    last_seen_at = excluded.last_seen_at,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id_hash,
                    entity_key,
                    entity_type,
                    json.dumps(value, ensure_ascii=False, sort_keys=True),
                    bounded_importance,
                    timestamp,
                    timestamp,
                    timestamp,
                ),
            )

    def list_entities(self, user_id_hash: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT entity_key, entity_type, value_json, importance,
                       first_seen_at, last_seen_at, updated_at
                FROM conversation_entities
                WHERE user_id_hash = ?
                ORDER BY updated_at DESC, entity_key
                """,
                (user_id_hash,),
            ).fetchall()
        return [
            {
                "entity_key": row["entity_key"],
                "entity_type": row["entity_type"],
                "value": json.loads(row["value_json"]),
                "importance": float(row["importance"]),
                "first_seen_at": row["first_seen_at"],
                "last_seen_at": row["last_seen_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def prune_entities(
        self,
        *,
        retention_days: int,
        now: datetime | None = None,
    ) -> int:
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
        with self._connection() as conn:
            cursor = conn.execute(
                "DELETE FROM conversation_entities WHERE updated_at < ?",
                (cutoff.isoformat(),),
            )
        return int(cursor.rowcount)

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
        topic_boost: float = 0.08,
    ) -> list[RetrievedChunk]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT id, material_id, text, source_file, locator, title, topic, embedding FROM chunks"
            ).fetchall()
        if not rows:
            return []

        embeddings = [json.loads(r["embedding"]) for r in rows]
        query = np.array(query_embedding, dtype=np.float32)
        emb_matrix = np.array(embeddings, dtype=np.float32)  # (N, D)

        # 维度校验：查询向量必须与存储向量维度一致
        stored_dim = emb_matrix.shape[1]
        query_dim = query.shape[0]
        if stored_dim != query_dim:
            raise ValueError(
                f"Embedding 维度不匹配：数据库中存储的向量维度为 {stored_dim}，"
                f"但当前查询向量维度为 {query_dim}。"
                f"可能原因：切换了 embedding 客户端（DashScope vs 本地哈希）。"
                f"请重新导入所有资料以统一向量维度。"
            )

        dots = np.dot(emb_matrix, query)  # (N,)
        query_norm = np.linalg.norm(query)
        emb_norms = np.linalg.norm(emb_matrix, axis=1)  # (N,)
        scores = dots / (query_norm * emb_norms + 1e-10)

        if topic != "其他":
            topic_mask = np.array([float(r["topic"] == topic) for r in rows], dtype=np.float32)
            scores += topic_mask * topic_boost

        top_indices = np.argsort(scores)[-limit:][::-1]

        return [
            RetrievedChunk(
                id=int(rows[idx]["id"]),
                material_id=int(rows[idx]["material_id"]),
                text=rows[idx]["text"],
                source_file=rows[idx]["source_file"],
                locator=rows[idx]["locator"],
                title=rows[idx]["title"] or "",
                topic=rows[idx]["topic"],
                score=float(scores[idx]),
            )
            for idx in top_indices
        ]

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
        embedding: list[float] | None = None,
        user_id_hash_value: str | None = None,
    ) -> int:
        with self._connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO questions (
                    user_id_hash, question, answer, topic, confidence,
                    answered_from_materials, sources, embedding, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id_hash_value or user_hash(user_id),
                    question,
                    answer,
                    topic,
                    confidence,
                    1 if answered_from_materials else 0,
                    json.dumps(sources, ensure_ascii=False),
                    json.dumps(embedding) if embedding else None,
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
                f"SELECT COUNT(*) AS n FROM questions {where} AND confidence = 'low'",
                params,
            ).fetchone()["n"]
            material_hits = conn.execute(
                f"SELECT COUNT(*) AS n FROM questions {where} AND answered_from_materials = 1",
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

    def topic_coverage(self) -> list[dict[str, Any]]:
        """按话题返回覆盖率：每个话题按置信度分层统计。"""
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    topic,
                    COUNT(*) AS total,
                    SUM(CASE WHEN confidence IN ('high', 'medium') AND answered_from_materials = 1 THEN 1 ELSE 0 END) AS from_materials_good,
                    SUM(CASE WHEN confidence = 'low' AND answered_from_materials = 1 THEN 1 ELSE 0 END) AS from_materials_low,
                    SUM(CASE WHEN answered_from_materials = 0 THEN 1 ELSE 0 END) AS no_material
                FROM questions
                GROUP BY topic
                ORDER BY total DESC
                """
            ).fetchall()
        return [
            {
                "topic": r["topic"],
                "total": int(r["total"]),
                "from_materials_good": int(r["from_materials_good"]),
                "from_materials_low": int(r["from_materials_low"]),
                "no_material": int(r["no_material"]),
                "coverage_rate": round(int(r["from_materials_good"]) / int(r["total"]) * 100, 1) if r["total"] else 0.0,
            }
            for r in rows
        ]

    def unanswered(self, limit: int = 50, topic: str | None = None) -> list[dict[str, Any]]:
        where_extra = ""
        params: list[Any] = []
        if topic:
            where_extra = " AND topic = ?"
            params.append(topic)
        params.append(limit)
        with self._connection() as conn:
            rows = conn.execute(
                f"""
                SELECT id, question, answer, topic, confidence, sources, feedback, created_at
                FROM questions
                WHERE (confidence = 'low' OR feedback = 'not_useful'){where_extra}
                ORDER BY id DESC
                LIMIT ?
                """,
                params,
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

    def batch_dismiss(self, question_ids: list[int]) -> int:
        """批量忽略待复核问题（标记为 reviewed）。"""
        if not question_ids:
            return 0
        with self._connection() as conn:
            placeholders = ",".join("?" for _ in question_ids)
            cursor = conn.execute(
                f"UPDATE questions SET confidence = 'reviewed' WHERE id IN ({placeholders})",
                question_ids,
            )
            return cursor.rowcount

    def negative_feedback_questions(self, limit: int = 50) -> list[dict[str, Any]]:
        """获取收到负反馈的问题列表。"""
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, question, answer, topic, confidence, sources, feedback, feedback_notes, created_at
                FROM questions
                WHERE feedback = 'not_useful'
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
                "feedback_notes": row["feedback_notes"] or "",
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def update_feedback_notes(self, question_id: int, notes: str) -> None:
        """更新问题的教师备注。"""
        with self._connection() as conn:
            conn.execute("UPDATE questions SET feedback_notes = ? WHERE id = ?", (notes, question_id))

    def feedback_by_topic(self) -> list[dict[str, Any]]:
        """按话题统计正负反馈数量。"""
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    topic,
                    SUM(CASE WHEN feedback = 'useful' THEN 1 ELSE 0 END) AS useful_count,
                    SUM(CASE WHEN feedback = 'not_useful' THEN 1 ELSE 0 END) AS not_useful_count
                FROM questions
                WHERE feedback IS NOT NULL
                GROUP BY topic
                ORDER BY useful_count + not_useful_count DESC
                """
            ).fetchall()
        return [
            {
                "topic": r["topic"],
                "useful": int(r["useful_count"]),
                "not_useful": int(r["not_useful_count"]),
            }
            for r in rows
        ]

    def teaching_report(self, date_from: str, date_to: str) -> dict[str, Any]:
        """生成教学周报数据。"""
        where, params = self._date_filter(date_from, date_to)
        with self._connection() as conn:
            # 活跃学生数
            students = conn.execute(
                f"SELECT COUNT(DISTINCT user_id_hash) AS n FROM questions {where}", params
            ).fetchone()["n"]
            # 总问题数
            total = conn.execute(
                f"SELECT COUNT(*) AS n FROM questions {where}", params
            ).fetchone()["n"]
            # 话题分布
            topics = conn.execute(
                f"SELECT topic, COUNT(*) AS n FROM questions {where} GROUP BY topic ORDER BY n DESC", params
            ).fetchall()
            # Top10 问题
            top_questions = conn.execute(
                f"SELECT question, COUNT(*) AS n FROM questions {where} GROUP BY question ORDER BY n DESC LIMIT 10", params
            ).fetchall()
            # 资料命中率
            material_hits = conn.execute(
                f"SELECT COUNT(*) AS n FROM questions {where} AND answered_from_materials = 1", params
            ).fetchone()["n"]
            # 反馈汇总
            feedback = conn.execute(
                f"SELECT feedback, COUNT(*) AS n FROM questions {where} GROUP BY feedback", params
            ).fetchall()
            feedback_counts = {"useful": 0, "not_useful": 0, "missing": 0}
            for row in feedback:
                key = row["feedback"] or "missing"
                feedback_counts[key] = int(row["n"])
            # 低置信问题数
            low_conf = conn.execute(
                f"SELECT COUNT(*) AS n FROM questions {where} AND confidence = 'low'", params
            ).fetchone()["n"]

        return {
            "period": {"from": date_from, "to": date_to},
            "active_students": int(students),
            "total_questions": int(total),
            "low_confidence_count": int(low_conf),
            "material_hit_rate": round((int(material_hits) / int(total)) * 100, 1) if total else 0.0,
            "topic_distribution": [{"topic": r["topic"], "count": int(r["n"])} for r in topics],
            "top_questions": [{"question": r["question"], "count": int(r["n"])} for r in top_questions],
            "feedback_summary": feedback_counts,
        }

    def similar_questions(self, query_embedding: list[float], *, exclude_id: int = 0, limit: int = 3) -> list[dict[str, Any]]:
        """根据向量相似度检索相似的历史问题。"""
        import numpy as np

        with self._connection() as conn:
            rows = conn.execute(
                "SELECT id, question, topic, confidence, embedding FROM questions WHERE embedding IS NOT NULL AND id != ?",
                (exclude_id,),
            ).fetchall()
        if not rows:
            return []

        query = np.array(query_embedding, dtype=np.float32)
        results: list[tuple[float, dict]] = []
        for row in rows:
            try:
                emb = np.array(json.loads(row["embedding"]), dtype=np.float32)
                score = float(np.dot(emb, query) / (np.linalg.norm(emb) * np.linalg.norm(query) + 1e-10))
                results.append((score, {
                    "id": int(row["id"]),
                    "question": row["question"],
                    "topic": row["topic"],
                    "confidence": row["confidence"],
                    "score": round(score, 3),
                }))
            except (json.JSONDecodeError, ValueError):
                continue
        results.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in results[:limit]]

    def mark_reviewed(self, question_id: int, supplement: str) -> None:
        """将低置信问题标记为已审核，并将教师补充内容作为新 chunk 入库。"""
        with self._connection() as conn:
            row = conn.execute(
                "SELECT topic FROM questions WHERE id = ?", (question_id,)
            ).fetchone()
            if not row:
                raise ValueError(f"问题 {question_id} 不存在")
            topic = row["topic"]
            # 将教师补充内容作为新的 chunk 存储（embedding 由调用方传入）
            conn.execute(
                "UPDATE questions SET confidence = 'reviewed' WHERE id = ?",
                (question_id,),
            )

    def add_supplement_chunk(
        self,
        *,
        question_id: int,
        text: str,
        topic: str,
        embedding: list[float],
        teacher: str = "teacher",
    ) -> int:
        """将教师补充的知识点作为新 chunk 存入知识库。"""
        with self._connection() as conn:
            # 获取原始问题信息
            q_row = conn.execute(
                "SELECT question FROM questions WHERE id = ?", (question_id,)
            ).fetchone()
            source_label = f"教师补充 (Q{question_id})"
            cursor = conn.execute(
                """
                INSERT INTO chunks (material_id, text, source_file, locator, title, topic, embedding, created_at)
                VALUES (0, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    text,
                    source_label,
                    f"Q{question_id}",
                    q_row["question"] if q_row else "",
                    topic,
                    json.dumps(embedding),
                    utc_now(),
                ),
            )
            return int(cursor.lastrowid)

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

    def latest_pending_answer(self, user_id: str, *, ttl_minutes: int = 10) -> dict[str, Any] | None:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=ttl_minutes)).isoformat()
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT id, payload FROM pending_answers
                WHERE user_id_hash = ? AND consumed = 0 AND created_at >= ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (user_hash(user_id), cutoff),
            ).fetchone()
            if not row:
                return None
        return json.loads(row["payload"])

    def cleanup_expired(self) -> None:
        with self._connection() as conn:
            conn.execute(
                "DELETE FROM pending_answers WHERE created_at < ?",
                ((datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),),
            )
            conn.execute(
                "DELETE FROM wechat_seen WHERE created_at < ?",
                ((datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(),),
            )

    def mark_wechat_seen(self, msg_id: str) -> bool:
        if not msg_id:
            return False
        try:
            with self._connection() as conn:
                conn.execute("INSERT INTO wechat_seen (msg_id, created_at) VALUES (?, ?)", (msg_id, utc_now()))
            return False
        except sqlite3.IntegrityError:
            return True

    def user_stats(self, uid_hash: str) -> dict[str, Any]:
        """返回单个用户的统计数据（供小程序'我的'页面使用）。"""
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_questions,
                    SUM(CASE WHEN feedback = 'useful' THEN 1 ELSE 0 END) AS useful_feedback
                FROM questions
                WHERE user_id_hash = ?
                """,
                (uid_hash,),
            ).fetchone()
            top = conn.execute(
                """
                SELECT topic, COUNT(*) AS n FROM questions
                WHERE user_id_hash = ?
                GROUP BY topic ORDER BY n DESC LIMIT 1
                """,
                (uid_hash,),
            ).fetchone()
        return {
            "total_questions": int(row["total_questions"] or 0),
            "useful_feedback": int(row["useful_feedback"] or 0),
            "top_topic": top["topic"] if top else "",
        }

    def user_streak(self, uid_hash: str) -> dict[str, Any]:
        """计算用户的连续提问天数和本周统计。"""
        from datetime import datetime, timedelta

        with self._connection() as conn:
            # 获取用户所有提问日期（去重）
            rows = conn.execute(
                """
                SELECT DISTINCT SUBSTR(created_at, 1, 10) AS day
                FROM questions
                WHERE user_id_hash = ?
                ORDER BY day DESC
                """,
                (uid_hash,),
            ).fetchall()

        if not rows:
            return {"current_streak": 0, "total_active_days": 0, "this_week_questions": 0, "this_week_topics": 0}

        dates = [datetime.strptime(r["day"], "%Y-%m-%d").date() for r in rows]
        today = datetime.now().date()

        # 计算连续天数
        streak = 0
        check_date = today
        for d in dates:
            if d == check_date:
                streak += 1
                check_date -= timedelta(days=1)
            elif d < check_date:
                break

        # 本周统计（周一到周日）
        weekday = today.weekday()
        week_start = today - timedelta(days=weekday)
        week_dates = [r["day"] for r in rows if r["day"] >= week_start.isoformat()]

        with self._connection() as conn:
            week_questions = conn.execute(
                """
                SELECT COUNT(*) AS n, COUNT(DISTINCT topic) AS topics
                FROM questions
                WHERE user_id_hash = ? AND SUBSTR(created_at, 1, 10) >= ?
                """,
                (uid_hash, week_start.isoformat()),
            ).fetchone()

        return {
            "current_streak": streak,
            "total_active_days": len(dates),
            "this_week_questions": int(week_questions["n"] or 0),
            "this_week_topics": int(week_questions["topics"] or 0),
        }

    def question_suggestions(self, uid_hash: str, limit: int = 4) -> list[dict[str, str]]:
        """基于用户历史推荐薄弱话题的示例问题。"""
        from ..retrieval.chunking import TOPIC_KEYWORDS

        with self._connection() as conn:
            # 找出用户提问较少的话题
            user_topics = conn.execute(
                """
                SELECT topic, COUNT(*) AS n,
                    SUM(CASE WHEN confidence = 'low' THEN 1 ELSE 0 END) AS low_count
                FROM questions
                WHERE user_id_hash = ?
                GROUP BY topic
                """,
                (uid_hash,),
            ).fetchall()

            # 找出用户从未问过的话题
            all_topics = set(TOPIC_KEYWORDS.keys()) - {"其他"}
            asked_topics = {r["topic"] for r in user_topics}
            weak_topics = all_topics - asked_topics

            # 如果用户问过所有话题，找低置信率最高的话题
            if not weak_topics:
                for r in sorted(user_topics, key=lambda x: x["low_count"], reverse=True):
                    if r["topic"] in all_topics:
                        weak_topics.add(r["topic"])
                        if len(weak_topics) >= 3:
                            break

            # 从弱话题中找代表性问题
            suggestions = []
            for topic in list(weak_topics)[:3]:
                row = conn.execute(
                    """
                    SELECT DISTINCT question FROM questions
                    WHERE topic = ? AND confidence IN ('high', 'medium')
                    ORDER BY RANDOM() LIMIT 1
                    """,
                    (topic,),
                ).fetchone()
                if row:
                    suggestions.append({"question": row["question"], "topic": topic, "reason": f"建议复习{topic}"})

            # 补充热门问题
            if len(suggestions) < limit:
                hot = conn.execute(
                    """
                    SELECT question, topic FROM questions
                    WHERE topic != '其他'
                    GROUP BY question ORDER BY COUNT(*) DESC
                    LIMIT ?
                    """,
                    (limit - len(suggestions),),
                ).fetchall()
                for r in hot:
                    if not any(s["question"] == r["question"] for s in suggestions):
                        suggestions.append({"question": r["question"], "topic": r["topic"], "reason": "热门问题"})

        return suggestions[:limit]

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
            # Single query to get topic counts per student
            topic_rows = conn.execute(
                """
                SELECT user_id_hash, topic, COUNT(*) AS n
                FROM questions
                GROUP BY user_id_hash, topic
                """
            ).fetchall()
            # Build top topic map in Python (O(N) instead of O(N*M))
            topic_counts: dict[str, dict[str, int]] = {}
            for r in topic_rows:
                uid = r["user_id_hash"]
                if uid not in topic_counts:
                    topic_counts[uid] = {}
                topic_counts[uid][r["topic"]] = int(r["n"])
            top_topic_map = {
                uid: max(topics, key=topics.get)
                for uid, topics in topic_counts.items()
            }
            result = []
            for row in rows:
                uid = row["user_id_hash"]
                result.append({
                    "user_hash": uid[:12],
                    "total_questions": int(row["total_questions"]),
                    "first_ask": row["first_ask"],
                    "last_ask": row["last_ask"],
                    "low_confidence_pct": round(int(row["low_count"]) / int(row["total_questions"]) * 100, 1),
                    "bad_feedback_pct": round(int(row["bad_feedback"]) / int(row["total_questions"]) * 100, 1),
                    "top_topic": top_topic_map.get(uid, "无"),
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
                    COUNT(*) AS total,
                    SUM(CASE WHEN confidence = 'low' THEN 1 ELSE 0 END) AS low_confidence,
                    COUNT(DISTINCT user_id_hash) AS students
                FROM questions {where}
                GROUP BY day ORDER BY day
                """,
                params,
            ).fetchall()
        return [
            {
                "date": r["day"],
                "total": int(r["total"]),
                "low_confidence": int(r["low_confidence"]),
                "students": int(r["students"]),
            }
            for r in rows
        ]

    def topic_heatmap(self) -> dict[str, Any]:
        with self._connection() as conn:
            students = conn.execute(
                "SELECT DISTINCT user_id_hash FROM questions ORDER BY user_id_hash"
            ).fetchall()
            topics = conn.execute(
                "SELECT DISTINCT topic FROM questions WHERE topic != '其他' ORDER BY topic"
            ).fetchall()
            # Single query to get all counts
            counts = conn.execute(
                """
                SELECT user_id_hash, topic, COUNT(*) AS n
                FROM questions
                WHERE topic != '其他'
                GROUP BY user_id_hash, topic
                """
            ).fetchall()
            # Build lookup in Python
            count_map: dict[tuple[str, str], int] = {}
            for r in counts:
                count_map[(r["user_id_hash"], r["topic"])] = int(r["n"])
            data = []
            topic_index = {t["topic"]: j for j, t in enumerate(topics)}
            for i, s in enumerate(students[:20]):
                for t in topics:
                    n = count_map.get((s["user_id_hash"], t["topic"]), 0)
                    if n > 0:
                        data.append([topic_index[t["topic"]], i, n])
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
                    CAST(SUBSTR(created_at, 12, 2) AS INTEGER) AS hour,
                    COUNT(*) AS n
                FROM questions
                GROUP BY hour
                """
            ).fetchall()
        return [{"hour": int(r["hour"]), "count": int(r["n"])} for r in rows]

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

    def check_db_connection(self) -> str | None:
        try:
            with self._connection() as conn:
                conn.execute("SELECT 1")
            return None
        except Exception as exc:
            return str(exc)

    def get_question_embedding(self, question_id: int) -> list[float] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT embedding FROM questions WHERE id = ?", (question_id,)).fetchone()
        if not row or not row["embedding"]:
            return None
        return json.loads(row["embedding"])

    def get_question_topic(self, question_id: int) -> str | None:
        with self._connection() as conn:
            row = conn.execute("SELECT topic FROM questions WHERE id = ?", (question_id,)).fetchone()
        return row["topic"] if row else None

    def user_question_history(self, uid_hash: str, *, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        with self._connection() as conn:
            total = conn.execute(
                "SELECT COUNT(*) AS n FROM questions WHERE user_id_hash = ?", (uid_hash,)
            ).fetchone()["n"]
            offset = (page - 1) * page_size
            rows = conn.execute(
                """
                SELECT id, question, answer, topic, confidence, feedback, created_at
                FROM questions
                WHERE user_id_hash = ?
                ORDER BY id DESC
                LIMIT ? OFFSET ?
                """,
                (uid_hash, page_size, offset),
            ).fetchall()
        return {
            "items": [
                {
                    "id": int(row["id"]),
                    "question": row["question"],
                    "answer": row["answer"],
                    "topic": row["topic"],
                    "confidence": row["confidence"],
                    "feedback": row["feedback"],
                    "created_at": row["created_at"],
                }
                for row in rows
            ],
            "total": int(total),
        }

    def export_all_questions(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT user_id_hash, question, topic, confidence, feedback, created_at FROM questions ORDER BY created_at DESC"
            ).fetchall()
        return [
            {
                "user_id_hash": r["user_id_hash"],
                "question": r["question"],
                "topic": r["topic"],
                "confidence": r["confidence"],
                "feedback": r["feedback"] or "",
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def _date_filter(self, date_from: str | None, date_to: str | None) -> tuple[str, tuple[str, ...]]:
        clauses: list[str] = ["1=1"]
        params: list[str] = []
        if date_from:
            clauses.append("created_at >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("created_at <= ?")
            params.append(date_to)
        return "WHERE " + " AND ".join(clauses), tuple(params)

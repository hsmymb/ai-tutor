"""Storage 新方法测试 — user_stats、daily_trends、mark_reviewed 等。"""

import tempfile
import unittest
from pathlib import Path


def _make_store():
    from ai_tutor.persistence.repositories import TutorRepository
    tmp = tempfile.mkdtemp()
    store = TutorRepository(Path(tmp) / "test.db")
    store.initialize()
    return store


def _log(store, user_id="u1", question="Q", answer="A", topic="其他", confidence="high", materials=True):
    return store.log_question(
        user_id=user_id, question=question, answer=answer,
        topic=topic, confidence=confidence, answered_from_materials=materials, sources=[],
    )


class UserStatsTests(unittest.TestCase):
    def test_user_stats_empty(self):
        store = _make_store()
        self.addCleanup(store.close)
        stats = store.user_stats("hash-user-1")
        self.assertEqual(stats["total_questions"], 0)
        self.assertEqual(stats["useful_feedback"], 0)
        self.assertEqual(stats["top_topic"], "")

    def test_user_stats_with_questions(self):
        store = _make_store()
        self.addCleanup(store.close)
        _log(store, "user1", "Q1", "A1", "根轨迹")
        _log(store, "user1", "Q2", "A2", "根轨迹", "low", False)
        _log(store, "user1", "Q3", "A3", "频域分析")
        q4 = _log(store, "user1", "Q4", "A4", "根轨迹")
        store.record_feedback(q4, useful=True)

        from ai_tutor.persistence.repositories import user_hash
        stats = store.user_stats(user_hash("user1"))
        self.assertEqual(stats["total_questions"], 4)
        self.assertEqual(stats["useful_feedback"], 1)
        self.assertEqual(stats["top_topic"], "根轨迹")


class DailyTrendsTests(unittest.TestCase):
    def test_trends_returns_date_total_low_confidence(self):
        store = _make_store()
        self.addCleanup(store.close)
        _log(store, "u1", "Q1", "A1", "稳定性")
        _log(store, "u1", "Q2", "A2", "稳定性", "low", False)
        _log(store, "u2", "Q3", "A3", "根轨迹", "low", False)

        trends = store.daily_trends()
        self.assertGreaterEqual(len(trends), 1)
        row = trends[-1]
        self.assertIn("date", row)
        self.assertIn("total", row)
        self.assertIn("low_confidence", row)
        self.assertIn("students", row)
        self.assertEqual(row["total"], 3)
        self.assertEqual(row["low_confidence"], 2)


class ReviewTests(unittest.TestCase):
    def test_unanswered_returns_low_confidence_and_bad_feedback(self):
        store = _make_store()
        self.addCleanup(store.close)
        _log(store, "u1", "Q1", "A1", "其他")
        _log(store, "u1", "Q2", "A2", "其他", "low", False)
        q3 = _log(store, "u1", "Q3", "A3", "其他")
        store.record_feedback(q3, useful=False)

        unanswered = store.unanswered()
        ids = [r["id"] for r in unanswered]
        self.assertIn(2, ids)
        self.assertIn(3, ids)
        self.assertNotIn(1, ids)

    def test_mark_reviewed_updates_confidence(self):
        store = _make_store()
        self.addCleanup(store.close)
        qid = _log(store, "u1", "Q1", "A1", "其他", "low", False)
        store.mark_reviewed(qid, "教师补充内容")

        with store._connection() as conn:
            row = conn.execute("SELECT confidence FROM questions WHERE id = ?", (qid,)).fetchone()
        self.assertEqual(row["confidence"], "reviewed")

    def test_add_supplement_chunk(self):
        store = _make_store()
        self.addCleanup(store.close)
        qid = _log(store, "u1", "什么是根轨迹？", "A1", "根轨迹", "low", False)
        embedding = [0.1] * 64

        chunk_id = store.add_supplement_chunk(
            question_id=qid,
            text="根轨迹是闭环特征根随开环增益变化的轨迹。",
            topic="根轨迹",
            embedding=embedding,
            teacher="teacher1",
        )
        self.assertGreater(chunk_id, 0)

        with store._connection() as conn:
            row = conn.execute("SELECT text, topic, source_file FROM chunks WHERE id = ?", (chunk_id,)).fetchone()
        self.assertIn("根轨迹", row["text"])
        self.assertEqual(row["topic"], "根轨迹")
        self.assertIn("教师补充", row["source_file"])


class StudentOverviewTests(unittest.TestCase):
    def test_student_overview_returns_stats(self):
        store = _make_store()
        self.addCleanup(store.close)
        _log(store, "u1", "Q1", "A1", "根轨迹")
        _log(store, "u1", "Q2", "A2", "频域分析", "low", False)
        _log(store, "u2", "Q3", "A3", "稳定性")

        students = store.student_overview()
        self.assertEqual(len(students), 2)
        for s in students:
            self.assertIn("user_hash", s)
            self.assertIn("total_questions", s)
            self.assertIn("top_topic", s)


class CleanupTests(unittest.TestCase):
    def test_cleanup_expired_removes_old_pending(self):
        store = _make_store()
        self.addCleanup(store.close)
        store.cache_pending_answer("user1", "Q1", {"answer": "A1"})
        store.cleanup_expired()
        pending = store.latest_pending_answer("user1")
        self.assertIsNotNone(pending)


if __name__ == "__main__":
    unittest.main()

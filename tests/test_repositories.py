from __future__ import annotations

import tempfile
import unittest
from pathlib import Path


class RepositoryBoundaryTests(unittest.TestCase):
    def setUp(self):
        from ai_tutor.persistence.analytics import AnalyticsRepository
        from ai_tutor.persistence.repositories import TutorRepository

        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.repository = TutorRepository(Path(self.temporary.name) / "repositories.db")
        self.addCleanup(self.repository.close)
        self.repository.initialize()
        self.analytics = AnalyticsRepository(self.repository)

    def test_tutor_repository_covers_business_and_agent_persistence(self):
        material_id = self.repository.add_material("第一章", "chapter-1.pdf", ".pdf")
        self.repository.add_chunk(
            material_id=material_id,
            text="根轨迹描述闭环极点随增益的变化。",
            source_file="chapter-1.pdf",
            locator="p.1",
            title="根轨迹",
            topic="根轨迹",
            embedding=[1.0, 0.0],
        )
        question_id = self.repository.log_question(
            user_id="student-openid",
            question="什么是根轨迹？",
            answer="课程资料回答",
            topic="根轨迹",
            confidence="high",
            answered_from_materials=True,
            sources=[],
        )
        self.repository.record_feedback(question_id, useful=True)
        self.repository.cache_pending_answer("student-openid", "问题", {"answer": "待取回答"})
        self.repository.create_agent_run(
            run_id="run-repository",
            thread_id_hash="thread-hash",
            user_id_hash="user-hash",
            channel="test",
        )

        self.assertEqual(self.repository.list_materials()[0]["id"], material_id)
        self.assertEqual(self.repository.latest_pending_answer("student-openid")["answer"], "待取回答")
        self.assertEqual(self.repository.get_agent_run("run-repository")["status"], "running")

    def test_analytics_repository_exposes_reporting_surface(self):
        self.repository.log_question(
            user_id="student-1",
            question="稳定性如何判断？",
            answer="回答",
            topic="稳定性",
            confidence="low",
            answered_from_materials=False,
            sources=[],
        )

        self.assertEqual(self.analytics.stats()["total_questions"], 1)
        self.assertEqual(self.analytics.trends()[-1]["total"], 1)
        self.assertTrue(any(row["topic"] == "稳定性" for row in self.analytics.coverage()))
        self.assertEqual(len(self.analytics.student_overview()), 1)
        self.assertIsInstance(self.analytics.warnings(), list)
        self.assertEqual(len(self.analytics.export_questions()), 1)


if __name__ == "__main__":
    unittest.main()

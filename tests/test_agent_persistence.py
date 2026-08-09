from __future__ import annotations

import tempfile
import unittest
from pathlib import Path


class AgentPersistenceTests(unittest.TestCase):
    def make_store(self):
        from ai_tutor.persistence.repositories import TutorRepository

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        store = TutorRepository(Path(self.temp_dir.name) / "agent.db")
        self.addCleanup(store.close)
        return store

    def test_initialize_creates_agent_tables_idempotently(self):
        store = self.make_store()
        store.initialize()
        store.initialize()

        with store._connection() as conn:
            names = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }

        self.assertTrue(
            {
                "agent_runs",
                "agent_steps",
                "conversation_summaries",
                "conversation_entities",
            }.issubset(names)
        )

    def test_telemetry_hashes_identity_and_redacts_bounded_summaries(self):
        from ai_tutor.observability import TelemetryRecorder

        store = self.make_store()
        store.initialize()
        recorder = TelemetryRecorder(store)
        recorder.start_run(
            run_id="run-1",
            user_id="openid-secret",
            thread_id="thread-secret",
            channel="api",
        )
        recorder.record_step(
            run_id="run-1",
            node="reason",
            attempt=1,
            status="ok",
            duration_ms=12.5,
            input_data="Bearer top-secret-token " + "x" * 700,
            output_data="sk-private-token eyJabcdefghij.abcdefghij.abcdefghij",
        )

        run = store.get_agent_run("run-1")
        steps = store.list_agent_steps("run-1")
        persisted = str(run) + str(steps)

        self.assertNotIn("openid-secret", persisted)
        self.assertNotIn("thread-secret", persisted)
        self.assertNotIn("top-secret-token", persisted)
        self.assertNotIn("sk-private-token", persisted)
        self.assertIn("[REDACTED]", persisted)
        self.assertLessEqual(len(steps[0]["input_summary"]), 500)
        self.assertLessEqual(len(steps[0]["output_summary"]), 500)


if __name__ == "__main__":
    unittest.main()

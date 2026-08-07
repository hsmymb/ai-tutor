from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


class AgentMemoryTests(unittest.TestCase):
    def make_store(self):
        from ai_tutor.persistence.repositories import TutorRepository

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        store = TutorRepository(Path(temp_dir.name) / "memory.db")
        self.addCleanup(store.close)
        store.initialize()
        return store

    def test_recent_window_keeps_eight_turns_and_summarizes_the_ninth(self):
        from ai_tutor.agent.nodes.memory import apply_memory_policy

        sixteen = [
            {"role": "user" if index % 2 == 0 else "assistant", "content": f"消息 {index}"}
            for index in range(16)
        ]
        unchanged = apply_memory_policy(sixteen, existing_summary="已有摘要", recent_turns=8)
        self.assertEqual(len(unchanged["messages"]), 16)
        self.assertEqual(unchanged["summary"], "已有摘要")

        eighteen = sixteen + [
            {"role": "user", "content": "第九轮问题"},
            {"role": "assistant", "content": "第九轮回答"},
        ]
        summarized = apply_memory_policy(eighteen, existing_summary="", recent_turns=8)
        self.assertEqual(len(summarized["messages"]), 16)
        self.assertIn("消息 0", summarized["summary"])

    def test_entity_correction_overwrites_value_and_preserves_first_seen(self):
        from ai_tutor.persistence.repositories import user_hash

        store = self.make_store()
        uid_hash = user_hash("openid-secret")
        first_seen = "2026-01-01T00:00:00+00:00"
        corrected_at = "2026-01-02T00:00:00+00:00"
        store.upsert_entity(
            user_id_hash=uid_hash,
            entity_key="plant-transfer",
            entity_type="transfer_function",
            value={"expression": "1/(s+1)"},
            importance=0.9,
            seen_at=first_seen,
        )
        store.upsert_entity(
            user_id_hash=uid_hash,
            entity_key="plant-transfer",
            entity_type="transfer_function",
            value={"expression": "2/(s+1)"},
            importance=1.0,
            seen_at=corrected_at,
        )

        entity = store.list_entities(uid_hash)[0]
        self.assertEqual(entity["value"], {"expression": "2/(s+1)"})
        self.assertEqual(entity["first_seen_at"], first_seen)
        self.assertEqual(entity["last_seen_at"], corrected_at)
        self.assertNotIn("openid-secret", str(entity))

    def test_decay_prefers_fresher_relevant_memory(self):
        from ai_tutor.agent.nodes.memory import memory_score

        old = memory_score(similarity=0.9, importance=1.0, age_days=30, decay_rate=0.05)
        fresh = memory_score(similarity=0.8, importance=1.0, age_days=1, decay_rate=0.05)
        self.assertGreater(fresh, old)

    def test_memory_recall_returns_summary_and_at_most_five_entities(self):
        from ai_tutor.agent.tools.memory import build_memory_recall_tool
        from ai_tutor.persistence.repositories import user_hash

        store = self.make_store()
        uid_hash = user_hash("openid-secret")
        thread_hash = user_hash("thread-1")
        now = datetime(2026, 8, 7, tzinfo=timezone.utc)
        store.upsert_summary(thread_hash, "已讨论根轨迹", through_message_count=18, updated_at=now.isoformat())
        for index in range(7):
            store.upsert_entity(
                user_id_hash=uid_hash,
                entity_key=f"root-locus-{index}",
                entity_type="topic",
                value={"name": f"根轨迹 {index}"},
                importance=1.0,
                seen_at=(now - timedelta(days=index)).isoformat(),
            )

        tool = build_memory_recall_tool(
            store,
            user_id_hash=uid_hash,
            thread_id_hash=thread_hash,
            now=lambda: now,
        )
        payload = json.loads(tool.invoke({"query": "根轨迹", "limit": 8}))

        self.assertEqual(payload["kind"], "memory")
        self.assertEqual(payload["summary"], "已讨论根轨迹")
        self.assertLessEqual(len(payload["items"]), 5)
        self.assertNotIn("openid-secret", str(payload))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class AgentStateTests(unittest.TestCase):
    def test_initial_state_is_json_serializable(self):
        from ai_tutor.agent.state import initial_state

        state = initial_state("根轨迹是什么？", channel="api", request_id="r1")
        json.dumps(state, ensure_ascii=False)
        self.assertEqual(state["step_count"], 0)
        self.assertEqual(state["retry_count"], 0)
        self.assertEqual(state["messages"][0]["content"], "根轨迹是什么？")

    def test_tool_budget_stops_at_six(self):
        from ai_tutor.agent.state import tool_budget_available

        self.assertTrue(tool_budget_available({"step_count": 5}, max_tool_steps=6))
        self.assertFalse(tool_budget_available({"step_count": 6}, max_tool_steps=6))

    def test_agent_settings_have_documented_defaults_and_env_overrides(self):
        from ai_tutor.config import Settings

        settings = Settings()
        self.assertEqual(settings.checkpoint_path, Path("data/langgraph_checkpoints.db"))
        self.assertEqual(settings.max_tool_steps, 6)
        self.assertEqual(settings.max_repairs, 1)
        self.assertEqual(settings.recent_turns, 8)
        self.assertEqual(settings.graph_timeout_seconds, 45.0)
        self.assertEqual(settings.memory_decay_rate, 0.05)
        self.assertEqual(settings.memory_retention_days, 180)

        with patch.dict(os.environ, {"AGENT_MAX_TOOL_STEPS": "4"}):
            self.assertEqual(Settings.from_env().max_tool_steps, 4)


class CheckpointManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_saver_only_exists_inside_lifecycle(self):
        from ai_tutor.persistence.checkpoints import CheckpointManager

        with tempfile.TemporaryDirectory() as tmp:
            manager = CheckpointManager(Path(tmp) / "checkpoints.db")
            with self.assertRaisesRegex(RuntimeError, "checkpoint manager is not started"):
                _ = manager.saver

            async with manager:
                self.assertIsNotNone(manager.saver)

            with self.assertRaisesRegex(RuntimeError, "checkpoint manager is not started"):
                _ = manager.saver


if __name__ == "__main__":
    unittest.main()

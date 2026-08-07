from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from langchain_core.messages import AIMessage


class ScriptedGateway:
    def __init__(self, responses):
        self.responses = list(responses)

    def invoke(self, messages, tools):
        if not self.responses:
            raise AssertionError("scripted gateway ran out of responses")
        return self.responses.pop(0)

    def summarize(self, messages):
        return "摘要"

    def verify(self, question, answer, evidence):
        return {"passed": True, "issues": [], "needs_repair": False}


class RepeatingRetrievalGateway(ScriptedGateway):
    def __init__(self):
        super().__init__([])
        self.index = 0

    def invoke(self, messages, tools):
        self.index += 1
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "course_retrieval",
                    "args": {"query": "根轨迹", "topic": "根轨迹", "limit": 1},
                    "id": f"repeat-{self.index}",
                    "type": "tool_call",
                }
            ],
        )


class AgentGraphTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from ai_tutor.config import Settings
        from ai_tutor.observability import TelemetryRecorder
        from ai_tutor.persistence.checkpoints import CheckpointManager
        from ai_tutor.persistence.repositories import TutorRepository
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient

        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.store = TutorRepository(root / "business.db")
        self.store.initialize()
        self.embedding = HashingEmbeddingClient(dimensions=64)
        material_id = self.store.add_material("课件", "lecture.pptx", "pptx")
        text = "根轨迹描述闭环极点随开环增益变化形成的轨迹。"
        self.store.add_chunk(
            material_id=material_id,
            text=text,
            source_file="lecture.pptx",
            locator="slide 5",
            title="根轨迹",
            topic="根轨迹",
            embedding=self.embedding.embed(text),
        )
        self.settings = Settings(
            database_path=root / "business.db",
            upload_dir=root / "uploads",
            checkpoint_path=root / "checkpoints.db",
            graph_timeout_seconds=10,
            max_tool_steps=6,
        )
        self.telemetry = TelemetryRecorder(self.store)
        self.checkpoints = CheckpointManager(self.settings.checkpoint_path)
        await self.checkpoints.__aenter__()

    async def asyncTearDown(self):
        await self.checkpoints.__aexit__(None, None, None)
        self.store.close()
        self.temp_dir.cleanup()

    def make_application(self, gateway, *, max_tool_steps=6):
        from ai_tutor.agent.graph import build_agent_graph
        from ai_tutor.agent.service import AgentApplication
        from ai_tutor.agent.tools.control_math import control_math
        from ai_tutor.agent.tools.memory import build_runtime_memory_recall_tool
        from ai_tutor.agent.tools.retrieval import build_course_retrieval_tool
        from ai_tutor.retrieval.service import RetrievalService

        retrieval_service = RetrievalService(
            store=self.store,
            embedding_client=self.embedding,
            confidence_threshold=0.0,
        )
        tools = [
            build_course_retrieval_tool(retrieval_service),
            control_math,
            build_runtime_memory_recall_tool(self.store),
        ]
        graph = build_agent_graph(
            model_gateway=gateway,
            tools=tools,
            store=self.store,
            embedding_client=self.embedding,
            checkpointer=self.checkpoints.saver,
            max_tool_steps=max_tool_steps,
        )
        settings = self.settings
        if max_tool_steps != settings.max_tool_steps:
            from dataclasses import replace

            settings = replace(settings, max_tool_steps=max_tool_steps)
        return AgentApplication(graph, self.store, self.telemetry, settings), graph

    async def test_retrieval_answer_and_checkpoint_resume(self):
        from ai_tutor.integrations.llm import DeterministicModelGateway

        application, graph = self.make_application(DeterministicModelGateway())
        first = await application.answer(
            "根轨迹是什么？", user_id="openid-secret", thread_id="thread-1"
        )
        second = await application.answer(
            "根轨迹有什么作用？", user_id="openid-secret", thread_id="thread-1"
        )
        snapshot = await graph.aget_state({"configurable": {"thread_id": "thread-1"}})

        self.assertTrue(first.answered_from_materials)
        self.assertEqual(first.sources[0]["source_file"], "lecture.pptx")
        self.assertEqual(second.thread_id, "thread-1")
        self.assertGreaterEqual(len(snapshot.values["messages"]), 4)
        self.assertNotIn("openid-secret", str(self.store.get_agent_run(first.run_id)))

    async def test_off_course_path_is_guarded_without_model(self):
        application, _ = self.make_application(ScriptedGateway([]))
        result = await application.answer("食堂吃什么？", user_id="u1", thread_id="off-1")
        self.assertIn("自动控制原理", result.answer)
        self.assertFalse(result.answered_from_materials)

    async def test_retrieval_math_answer_path(self):
        responses = [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "course_retrieval",
                        "args": {"query": "根轨迹", "topic": "根轨迹", "limit": 1},
                        "id": "retrieve-1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "control_math",
                        "args": {
                            "operation": "poles_zeros",
                            "arguments": {"numerator": [1], "denominator": [1, 3, 2]},
                        },
                        "id": "math-1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content='计算结果：["-2", "-1"]，并参考根轨迹资料。[资料#1]'),
        ]
        application, _ = self.make_application(ScriptedGateway(responses))
        result = await application.answer("计算根轨迹极点", user_id="u2", thread_id="math-1")
        self.assertTrue(result.answered_from_materials)
        self.assertIn("-2", result.answer)

    async def test_tool_budget_exhaustion_reaches_fallback(self):
        application, _ = self.make_application(RepeatingRetrievalGateway(), max_tool_steps=2)
        result = await application.answer("根轨迹是什么？", user_id="u3", thread_id="budget-1")
        run = self.store.get_agent_run(result.run_id)
        self.assertEqual(run["tool_calls"], 2)
        self.assertIn("fallback", run["path"])

    async def test_verification_repairs_once_then_passes(self):
        responses = [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "course_retrieval",
                        "args": {"query": "根轨迹", "topic": "根轨迹", "limit": 1},
                        "id": "repair-retrieve",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="错误引用 [资料#999]"),
            AIMessage(content="修复后的根轨迹回答 [资料#1]"),
        ]
        application, _ = self.make_application(ScriptedGateway(responses))
        result = await application.answer("根轨迹是什么？", user_id="u4", thread_id="repair-1")
        run = self.store.get_agent_run(result.run_id)
        self.assertTrue(result.answered_from_materials)
        self.assertIn("repair", run["path"])
        self.assertNotIn("fallback", run["path"])

    async def test_second_verification_failure_falls_back(self):
        responses = [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "course_retrieval",
                        "args": {"query": "根轨迹", "topic": "根轨迹", "limit": 1},
                        "id": "fallback-retrieve",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="错误引用 [资料#999]"),
            AIMessage(content="仍然错误 [资料#998]"),
        ]
        application, _ = self.make_application(ScriptedGateway(responses))
        result = await application.answer("根轨迹是什么？", user_id="u5", thread_id="fallback-1")
        run = self.store.get_agent_run(result.run_id)
        self.assertTrue(result.answered_from_materials)
        self.assertIn("repair", run["path"])
        self.assertIn("fallback", run["path"])


if __name__ == "__main__":
    unittest.main()

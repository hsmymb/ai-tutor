from __future__ import annotations

import tempfile
import unittest
from pathlib import Path


class PersistedPrivacyAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_raw_openid_is_absent_from_business_telemetry_and_checkpoints(self):
        from ai_tutor.agent.graph import build_agent_graph
        from ai_tutor.agent.service import AgentApplication
        from ai_tutor.agent.tools import build_course_retrieval_tool, build_runtime_memory_recall_tool, control_math
        from ai_tutor.config import Settings
        from ai_tutor.integrations.llm import DeterministicModelGateway
        from ai_tutor.observability import TelemetryRecorder
        from ai_tutor.persistence.analytics import AnalyticsRepository
        from ai_tutor.persistence.checkpoints import CheckpointManager
        from ai_tutor.persistence.repositories import TutorRepository, user_hash
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.retrieval.service import RetrievalService

        raw_openid = "oRAW-privacy-audit-student-2026"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            business_path = root / "business.db"
            checkpoint_path = root / "checkpoints.db"
            repository = TutorRepository(business_path)
            repository.initialize()
            embedding = HashingEmbeddingClient(dimensions=64)
            retrieval = RetrievalService(store=repository, embedding_client=embedding)
            settings = Settings(
                database_path=business_path,
                checkpoint_path=checkpoint_path,
                upload_dir=root / "uploads",
                graph_timeout_seconds=10,
            )
            telemetry = TelemetryRecorder(repository)

            async with CheckpointManager(checkpoint_path) as checkpoint_manager:
                graph = build_agent_graph(
                    model_gateway=DeterministicModelGateway(),
                    tools=[
                        build_course_retrieval_tool(retrieval),
                        control_math,
                        build_runtime_memory_recall_tool(repository),
                    ],
                    store=repository,
                    embedding_client=embedding,
                    checkpointer=checkpoint_manager.saver,
                )
                application = AgentApplication(graph, repository, telemetry, settings)
                result = await application.answer(
                    "根轨迹是什么？",
                    user_id=raw_openid,
                    thread_id=f"wechat:{user_hash(raw_openid)}",
                    channel="wechat",
                )

            exported = AnalyticsRepository(repository).export_questions()
            run = repository.get_agent_run(result.run_id)
            steps = repository.list_agent_steps(result.run_id)
            repository.close()

            self.assertNotIn(raw_openid, str(exported))
            self.assertNotIn(raw_openid, str(run))
            self.assertNotIn(raw_openid, str(steps))
            for database_file in root.glob("*.db*"):
                self.assertNotIn(raw_openid.encode("utf-8"), database_file.read_bytes())


if __name__ == "__main__":
    unittest.main()

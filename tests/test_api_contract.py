from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient


class FakeAgentApplication:
    def __init__(self):
        self.calls = []

    async def answer(self, question, *, user_id, thread_id=None, channel="api"):
        from ai_tutor.agent.result import AnswerResult

        self.calls.append(
            {
                "question": question,
                "user_id": user_id,
                "thread_id": thread_id,
                "channel": channel,
            }
        )
        return AnswerResult(
            answer="测试回答",
            topic="根轨迹",
            confidence="low",
            answered_from_materials=False,
            sources=[],
            question_id=3,
            thread_id=thread_id or "generated-thread",
            run_id="run-1",
        )


class AskApiContractTests(unittest.TestCase):
    def setUp(self):
        from ai_tutor.app import create_access_token, create_app
        from ai_tutor.config import Settings
        from ai_tutor.persistence.repositories import TutorRepository
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        self.store = TutorRepository(root / "api.db")
        self.addCleanup(self.store.close)
        self.store.initialize()
        self.settings = Settings(
            database_path=root / "api.db",
            upload_dir=root / "uploads",
            jwt_secret="contract-secret",
            admin_password_hash="$2b$12$nYfdUIl9tdWy0OB23.Kv8.14269jUCmgHM3QsLAkjzQfyfWLrbk8q",
        )
        self.agent = FakeAgentApplication()
        app = create_app(
            settings=self.settings,
            store=self.store,
            embedding_client=HashingEmbeddingClient(dimensions=64),
            agent_application=self.agent,
        )
        self.client = TestClient(app)
        token = create_access_token({"sub": "jwt-student"}, self.settings.jwt_secret)
        self.client.headers["Authorization"] = f"Bearer {token}"

    def test_ask_wrapper_and_response_contract(self):
        response = self.client.post(
            "/api/v1/ask",
            json={
                "question": "根轨迹是什么？",
                "user_id": "payload-user",
                "thread_id": "thread-42",
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(set(body), {"code", "msg", "data"})
        required = {
            "answer",
            "topic",
            "confidence",
            "answered_from_materials",
            "sources",
            "question_id",
            "thread_id",
            "run_id",
        }
        self.assertTrue(required.issubset(body["data"]))
        self.assertEqual(
            self.agent.calls[0],
            {
                "question": "根轨迹是什么？",
                "user_id": "jwt-student",
                "thread_id": "thread-42",
                "channel": "api",
            },
        )

    def test_old_client_can_omit_thread_id(self):
        response = self.client.post(
            "/api/v1/ask",
            json={"question": "稳定性怎么判断？", "user_id": "legacy-user"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.agent.calls[0]["thread_id"])

    def test_admin_redirects_to_vue_dashboard_without_basic_auth(self):
        response = self.client.get("/admin", follow_redirects=False)
        self.assertIn(response.status_code, {302, 307})
        self.assertEqual(response.headers["location"], "/ai-tutor/qa")
        self.assertNotIn("www-authenticate", response.headers)


if __name__ == "__main__":
    unittest.main()

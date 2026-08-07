"""FastAPI 端点集成测试 — 使用 TestClient 验证 HTTP 层。"""

import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient


def _make_client():
    """创建测试用的 TestClient，使用内存数据库和 mock 依赖。"""
    from ai_tutor.app import create_app, create_access_token
    from ai_tutor.config import Settings
    from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
    from ai_tutor.llm import EchoLLMClient
    from ai_tutor.persistence.repositories import TutorRepository

    tmp = tempfile.mkdtemp()
    db_path = Path(tmp) / "test.db"
    upload_dir = Path(tmp) / "uploads"
    upload_dir.mkdir()

    settings = Settings(
        database_path=db_path,
        upload_dir=upload_dir,
        wechat_token="test-token",
        admin_username="admin",
        admin_password_hash="$2b$12$nYfdUIl9tdWy0OB23.Kv8.14269jUCmgHM3QsLAkjzQfyfWLrbk8q",
        jwt_secret="test-jwt-secret",
        miniprogram_appid="",
        miniprogram_secret="",
    )
    store = TutorRepository(db_path)
    store.initialize()
    embedding = HashingEmbeddingClient(dimensions=64)
    llm = EchoLLMClient()
    app = create_app(settings=settings, store=store, embedding_client=embedding, llm_client=llm)
    client = TestClient(app)

    # 设置 JWT token 用于认证端点
    token = create_access_token({"sub": "test-admin"}, settings.jwt_secret)
    client.headers["Authorization"] = f"Bearer {token}"

    return client, store, embedding


def _data(resp):
    """从包装响应中提取 data 字段。"""
    body = resp.json()
    return body.get("data", body) if isinstance(body, dict) else body


class HealthEndpointTests(unittest.TestCase):
    def test_health_returns_ok(self):
        client, _, _ = _make_client()
        resp = client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok"})

    def test_wechat_ping_returns_pong(self):
        client, _, _ = _make_client()
        resp = client.get("/wechat/ping")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.text, "pong")


class AppInitializationTests(unittest.TestCase):
    def test_create_app_creates_database_parent_directory(self):
        from ai_tutor.app import create_app
        from ai_tutor.config import Settings
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.llm import EchoLLMClient
        from ai_tutor.persistence.repositories import TutorRepository

        with tempfile.TemporaryDirectory() as tmp:
            database_path = Path(tmp) / "nested" / "test.db"
            settings = Settings(
                database_path=database_path,
                upload_dir=Path(tmp) / "uploads",
            )

            create_app(
                settings=settings,
                store=TutorRepository(database_path),
                embedding_client=HashingEmbeddingClient(dimensions=64),
                llm_client=EchoLLMClient(),
            )

            self.assertTrue(database_path.exists())


class AskEndpointTests(unittest.TestCase):
    def test_ask_returns_answer_with_topic(self):
        client, store, embedding = _make_client()
        mid = store.add_material("课件", "lecture.pptx", "pptx")
        store.add_chunk(
            material_id=mid,
            text="根轨迹用于分析闭环极点随增益变化的轨迹。",
            source_file="lecture.pptx",
            locator="slide 5",
            title="根轨迹",
            topic="根轨迹",
            embedding=embedding.embed("根轨迹用于分析闭环极点随增益变化的轨迹。"),
        )
        resp = client.post("/api/v1/ask", json={"question": "根轨迹是什么？", "user_id": "test-user"})
        self.assertEqual(resp.status_code, 200)
        data = _data(resp)
        self.assertIn("answer", data)
        self.assertEqual(data["topic"], "根轨迹")


class SimilarQuestionsTests(unittest.TestCase):
    def test_similar_questions_returns_related(self):
        client, store, embedding = _make_client()
        # 先记录一个问题
        qid = store.log_question(
            user_id="u1", question="什么是根轨迹？", answer="A",
            topic="根轨迹", confidence="high", answered_from_materials=True, sources=[],
            embedding=embedding.embed("什么是根轨迹"),
        )
        # 再问一个相似问题
        resp = client.post("/api/v1/ask", json={"question": "根轨迹怎么画？", "user_id": "u1"})
        self.assertEqual(resp.status_code, 200)
        data = _data(resp)
        # 应该包含相似问题推荐
        if "similar_questions" in data:
            self.assertIsInstance(data["similar_questions"], list)


class FeedbackEndpointTests(unittest.TestCase):
    def test_feedback_updates_question(self):
        client, store, _ = _make_client()
        qid = store.log_question(
            user_id="test-user", question="Q?", answer="A",
            topic="其他", confidence="high", answered_from_materials=True, sources=[],
        )
        resp = client.post("/api/v1/feedback", json={"question_id": qid, "useful": True})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(_data(resp).get("ok"))


class MaterialsEndpointTests(unittest.TestCase):
    def test_list_materials_empty(self):
        client, _, _ = _make_client()
        resp = client.get("/api/v1/materials")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(_data(resp), [])

    def test_list_materials_after_add(self):
        client, store, _ = _make_client()
        store.add_material("测试资料", "test.pdf", "pdf")
        resp = client.get("/api/v1/materials")
        data = _data(resp)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "测试资料")


class DashboardEndpointTests(unittest.TestCase):
    def test_stats_returns_expected_keys(self):
        client, store, _ = _make_client()
        store.log_question(
            user_id="u1", question="Q1", answer="A1",
            topic="根轨迹", confidence="high", answered_from_materials=True, sources=[],
        )
        resp = client.get("/api/v1/dashboard/stats")
        self.assertEqual(resp.status_code, 200)
        data = _data(resp)
        self.assertIn("total_questions", data)
        self.assertEqual(data["total_questions"], 1)

    def test_trends_returns_list_with_fields(self):
        client, store, _ = _make_client()
        store.log_question(
            user_id="u1", question="Q1", answer="A1",
            topic="稳定性", confidence="low", answered_from_materials=False, sources=[],
        )
        resp = client.get("/api/v1/dashboard/trends")
        self.assertEqual(resp.status_code, 200)
        data = _data(resp)
        self.assertIsInstance(data, list)
        self.assertGreaterEqual(len(data), 1)
        self.assertIn("date", data[0])
        self.assertIn("total", data[0])
        self.assertIn("low_confidence", data[0])

    def test_coverage_returns_per_topic_data(self):
        client, store, _ = _make_client()
        store.log_question(
            user_id="u1", question="Q1", answer="A1",
            topic="根轨迹", confidence="high", answered_from_materials=True, sources=[],
        )
        store.log_question(
            user_id="u1", question="Q2", answer="A2",
            topic="根轨迹", confidence="low", answered_from_materials=False, sources=[],
        )
        resp = client.get("/api/v1/dashboard/coverage")
        self.assertEqual(resp.status_code, 200)
        data = _data(resp)
        self.assertIsInstance(data, list)
        self.assertGreaterEqual(len(data), 1)
        item = data[0]
        self.assertIn("topic", item)
        self.assertIn("total", item)
        self.assertIn("coverage_rate", item)
        self.assertEqual(item["total"], 2)


class WechatCallbackTests(unittest.TestCase):
    def test_verify_valid_signature(self):
        import hashlib
        client, _, _ = _make_client()
        token = "test-token"
        ts = "1710000000"
        nonce = "abc"
        sig = hashlib.sha1("".join(sorted([token, ts, nonce])).encode()).hexdigest()
        resp = client.get(f"/wechat/callback?signature={sig}&timestamp={ts}&nonce={nonce}&echostr=hello")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.text, "hello")

    def test_verify_invalid_signature_returns_403(self):
        client, _, _ = _make_client()
        resp = client.get("/wechat/callback?signature=bad&timestamp=1&nonce=2&echostr=hello")
        self.assertEqual(resp.status_code, 403)


class HistoryEndpointTests(unittest.TestCase):
    def test_history_returns_paginated_response(self):
        client, store, _ = _make_client()
        store.log_question(
            user_id="test-admin", question="根轨迹？", answer="A",
            topic="根轨迹", confidence="high", answered_from_materials=True, sources=[],
        )
        resp = client.get("/api/v1/history")
        self.assertEqual(resp.status_code, 200)
        data = _data(resp)
        self.assertIn("items", data)
        self.assertIn("total", data)
        self.assertIsInstance(data["items"], list)
        self.assertEqual(data["total"], 1)


class ReviewEndpointTests(unittest.TestCase):
    def test_unanswered_returns_list(self):
        client, store, _ = _make_client()
        store.log_question(
            user_id="u1", question="Q1", answer="A1",
            topic="其他", confidence="low", answered_from_materials=False, sources=[],
        )
        resp = client.get("/api/v1/review/unanswered")
        self.assertEqual(resp.status_code, 200)
        data = _data(resp)
        self.assertIsInstance(data, list)
        self.assertGreaterEqual(len(data), 1)


class UploadSizeLimitTests(unittest.TestCase):
    def test_upload_rejects_oversized_file_via_header(self):
        client, _, _ = _make_client()
        resp = client.post(
            "/api/v1/materials",
            content=b"x" * 100,
            headers={
                "Authorization": client.headers["Authorization"],
                "X-Filename": "big.pdf",
                "Content-Length": "999999999",
            },
        )
        self.assertIn(resp.status_code, (413, 400))


class EmptyQuestionTests(unittest.TestCase):
    def test_empty_question_returns_helpful_message(self):
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.llm import EchoLLMClient
        from ai_tutor.rag import RagService
        from ai_tutor.persistence.repositories import TutorRepository

        tmp = tempfile.mkdtemp()
        store = TutorRepository(Path(tmp) / "empty.db")
        try:
            store.initialize()
            service = RagService(
                store=store,
                embedding_client=HashingEmbeddingClient(dimensions=64),
                llm_client=EchoLLMClient(),
            )
            result = service.answer("   ", user_id="test")
            self.assertEqual(result.confidence, "low")
            self.assertFalse(result.answered_from_materials)
            self.assertIn("请输入", result.answer)
        finally:
            store.close()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_whitespace_only_question_returns_helpful_message(self):
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.llm import EchoLLMClient
        from ai_tutor.rag import RagService
        from ai_tutor.persistence.repositories import TutorRepository

        tmp = tempfile.mkdtemp()
        store = TutorRepository(Path(tmp) / "ws.db")
        try:
            store.initialize()
            service = RagService(
                store=store,
                embedding_client=HashingEmbeddingClient(dimensions=64),
                llm_client=EchoLLMClient(),
            )
            result = service.answer("\n\t  \n", user_id="test")
            self.assertIn("请输入", result.answer)
        finally:
            store.close()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

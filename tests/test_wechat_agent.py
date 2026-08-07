from __future__ import annotations

import asyncio
import base64
import tempfile
import time
import unittest
from pathlib import Path

from starlette.testclient import TestClient


def _text_message(*, content: str, msg_id: str, openid: str = "student-openid") -> str:
    return f"""<xml>
<ToUserName><![CDATA[teacher-account]]></ToUserName>
<FromUserName><![CDATA[{openid}]]></FromUserName>
<CreateTime>1710000000</CreateTime>
<MsgType><![CDATA[text]]></MsgType>
<Content><![CDATA[{content}]]></Content>
<MsgId>{msg_id}</MsgId>
</xml>"""


class DelayedAgentApplication:
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.calls: list[dict[str, str]] = []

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
        await asyncio.sleep(0.04)
        if self.fail:
            raise RuntimeError("simulated model failure")
        return AnswerResult(
            answer="后台完成的稳定性回答",
            topic="稳定性",
            confidence="high",
            answered_from_materials=True,
            sources=[],
            thread_id=thread_id,
            run_id="wechat-run",
        )


class WeChatAgentTests(unittest.TestCase):
    def _build(self, agent):
        from ai_tutor.app import create_app
        from ai_tutor.config import Settings
        from ai_tutor.persistence.repositories import TutorRepository
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient

        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        store = TutorRepository(root / "wechat.db")
        store.initialize()
        settings = Settings(
            database_path=root / "wechat.db",
            upload_dir=root / "uploads",
            wechat_token="test-token",
            wechat_sync_timeout_seconds=0.005,
            jwt_secret="wechat-secret",
            admin_password_hash="$2b$12$nYfdUIl9tdWy0OB23.Kv8.14269jUCmgHM3QsLAkjzQfyfWLrbk8q",
        )
        app = create_app(
            settings=settings,
            store=store,
            embedding_client=HashingEmbeddingClient(dimensions=64),
            agent_application=agent,
        )
        return temporary, app

    def test_timeout_finishes_in_background_and_continue_returns_answer(self):
        agent = DelayedAgentApplication()
        temporary, app = self._build(agent)
        try:
            with TestClient(app) as client:
                first = client.post(
                    "/wechat/callback",
                    content=_text_message(content="如何判断系统稳定？", msg_id="1001"),
                    headers={"content-type": "application/xml"},
                )
                self.assertEqual(first.status_code, 200)
                self.assertIn("继续", first.text)

                time.sleep(0.08)
                continued = client.post(
                    "/wechat/callback",
                    content=_text_message(content="继续", msg_id="1002"),
                    headers={"content-type": "application/xml"},
                )
                self.assertIn("后台完成的稳定性回答", continued.text)
        finally:
            temporary.cleanup()

        self.assertEqual(agent.calls[0]["channel"], "wechat")
        self.assertTrue(agent.calls[0]["thread_id"].startswith("wechat:"))
        self.assertNotIn("student-openid", agent.calls[0]["thread_id"])

    def test_background_failure_is_cached_as_friendly_message(self):
        temporary, app = self._build(DelayedAgentApplication(fail=True))
        try:
            with TestClient(app) as client:
                first = client.post(
                    "/wechat/callback",
                    content=_text_message(content="求传递函数", msg_id="2001"),
                    headers={"content-type": "application/xml"},
                )
                self.assertEqual(first.status_code, 200)
                self.assertIn("继续", first.text)

                time.sleep(0.08)
                continued = client.post(
                    "/wechat/callback",
                    content=_text_message(content="继续", msg_id="2002"),
                    headers={"content-type": "application/xml"},
                )
                self.assertIn("暂时无法完成", continued.text)
                self.assertNotIn("simulated model failure", continued.text)
        finally:
            temporary.cleanup()

    def test_encrypted_callback_decrypts_request_and_encrypts_reply(self):
        from ai_tutor.app import create_app
        from ai_tutor.config import Settings
        from ai_tutor.integrations.wechat import WeChatCrypto
        from ai_tutor.persistence.repositories import TutorRepository
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            encoded_key = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("utf-8")[:43]
            settings = Settings(
                database_path=root / "secure-wechat.db",
                upload_dir=root / "uploads",
                wechat_token="secure-token",
                wechat_encoding_aes_key=encoded_key,
                wechat_appid="wx-secure-test",
                jwt_secret="secure-secret",
                admin_password_hash="$2b$12$nYfdUIl9tdWy0OB23.Kv8.14269jUCmgHM3QsLAkjzQfyfWLrbk8q",
            )
            repository = TutorRepository(settings.database_path)
            repository.initialize()
            app = create_app(
                settings=settings,
                store=repository,
                embedding_client=HashingEmbeddingClient(dimensions=64),
                agent_application=DelayedAgentApplication(),
            )
            crypto = WeChatCrypto("secure-token", encoded_key, "wx-secure-test")
            encrypted_request = crypto.encrypt(
                _text_message(content="帮助", msg_id="secure-1"),
                "1710000000",
                "secure-nonce",
            )

            with TestClient(app) as client:
                response = client.post(
                    "/wechat/callback?timestamp=1710000000&nonce=secure-nonce",
                    content=encrypted_request,
                    headers={"content-type": "application/xml"},
                )

            self.assertEqual(response.status_code, 200)
            decrypted_reply = crypto.decrypt(response.text, "1710000000", "secure-nonce")
            self.assertIn("AI智控", decrypted_reply)


if __name__ == "__main__":
    unittest.main()

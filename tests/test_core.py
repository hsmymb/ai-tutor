import tempfile
import unittest
from pathlib import Path


class ChunkingTests(unittest.TestCase):
    def test_chunks_keep_source_metadata_and_classify_control_topics(self):
        from ai_tutor.retrieval.chunking import chunk_text, classify_topic

        text = (
            "第一章 自动控制系统概述。反馈控制通过比较输出量和给定量形成偏差。"
            "第二章 根轨迹法。根轨迹用于分析闭环极点随增益变化的规律。"
        )

        chunks = chunk_text(
            text,
            material_id=7,
            source_file="lecture1.pptx",
            locator="slide 3",
            title="根轨迹法",
            max_chars=42,
            overlap=8,
        )

        self.assertGreaterEqual(len(chunks), 2)
        self.assertTrue(all(chunk.material_id == 7 for chunk in chunks))
        self.assertTrue(all(chunk.source_file == "lecture1.pptx" for chunk in chunks))
        self.assertEqual(chunks[0].locator, "slide 3")
        self.assertEqual(classify_topic("如何用根轨迹判断闭环系统稳定性？"), "根轨迹")
        self.assertEqual(classify_topic("状态空间模型怎么写？"), "状态空间")


class WeChatTests(unittest.TestCase):
    def test_signature_message_parsing_and_text_response(self):
        from ai_tutor.integrations.wechat import parse_message, render_text_response, verify_signature

        self.assertTrue(
            verify_signature(
                token="token123",
                timestamp="1710000000",
                nonce="abc",
                signature="cbffd7794e72af474ce3d9be7a2ccb57e6a8037d",
            )
        )

        xml = """
        <xml>
          <ToUserName><![CDATA[gh_test]]></ToUserName>
          <FromUserName><![CDATA[student_openid]]></FromUserName>
          <CreateTime>1710000001</CreateTime>
          <MsgType><![CDATA[text]]></MsgType>
          <Content><![CDATA[反馈 有用]]></Content>
          <MsgId>42</MsgId>
        </xml>
        """
        message = parse_message(xml)
        self.assertEqual(message.from_user, "student_openid")
        self.assertEqual(message.content, "反馈 有用")
        response = render_text_response(message, "收到反馈，谢谢。")
        self.assertIn("<ToUserName><![CDATA[student_openid]]></ToUserName>", response)
        self.assertIn("<Content><![CDATA[收到反馈，谢谢。]]></Content>", response)


class AnalyticsTests(unittest.TestCase):
    def test_analytics_are_overall_not_personal_profiles(self):
        from ai_tutor.persistence.repositories import TutorRepository

        tmp = tempfile.mkdtemp()
        store = TutorRepository(Path(tmp) / "analytics.db")
        try:
            store.initialize()
            q1 = store.log_question(
                user_id="openid-a",
                question="根轨迹怎么画？",
                answer="answer",
                topic="根轨迹",
                confidence="high",
                answered_from_materials=True,
                sources=[{"source_file": "lecture.pptx", "locator": "slide 8"}],
            )
            store.log_question(
                user_id="openid-b",
                question="频域裕度是什么？",
                answer="answer",
                topic="频域分析",
                confidence="low",
                answered_from_materials=False,
                sources=[],
            )
            store.record_feedback(q1, useful=True)

            summary = store.analytics()

            self.assertEqual(summary["total_questions"], 2)
            self.assertEqual(summary["topic_counts"]["根轨迹"], 1)
            self.assertEqual(summary["low_confidence_count"], 1)
            self.assertEqual(summary["feedback"]["useful"], 1)
            self.assertNotIn("openid-a", str(summary))
        finally:
            store.close()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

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


class RagTests(unittest.TestCase):
    def test_answers_with_sources_when_course_material_matches(self):
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.llm import EchoLLMClient
        from ai_tutor.rag import RagService
        from ai_tutor.persistence.repositories import TutorRepository

        tmp = tempfile.mkdtemp()
        store = TutorRepository(Path(tmp) / "rag.db")
        try:
            store.initialize()
            embedding = HashingEmbeddingClient(dimensions=64)
            llm = EchoLLMClient()
            service = RagService(store=store, embedding_client=embedding, llm_client=llm)

            material_id = store.add_material("自动控制原理课件", "lecture1.pptx", "pptx")
            text = "根轨迹用于描述闭环特征根随开环增益变化的轨迹，可用于分析系统稳定性。"
            vector = embedding.embed(text)
            store.add_chunk(
                material_id=material_id,
                text=text,
                source_file="lecture1.pptx",
                locator="slide 8",
                title="根轨迹",
                topic="根轨迹",
                embedding=vector,
            )

            result = service.answer("根轨迹是什么？", user_id="openid-1")

            self.assertEqual(result.confidence, "high")
            self.assertTrue(result.answered_from_materials)
            self.assertIn("依据来源", result.answer)
            self.assertEqual(result.sources[0].source_file, "lecture1.pptx")
            self.assertEqual(result.topic, "根轨迹")
        finally:
            store.close()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_refuses_when_materials_do_not_support_question(self):
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.llm import EchoLLMClient
        from ai_tutor.rag import RagService
        from ai_tutor.persistence.repositories import TutorRepository

        tmp = tempfile.mkdtemp()
        store = TutorRepository(Path(tmp) / "rag.db")
        try:
            store.initialize()
            embedding = HashingEmbeddingClient(dimensions=64)
            service = RagService(store=store, embedding_client=embedding, llm_client=EchoLLMClient())

            material_id = store.add_material("自动控制原理课件", "lecture1.pptx", "pptx")
            store.add_chunk(
                material_id=material_id,
                text="劳斯判据用于判断线性定常系统的稳定性。",
                source_file="lecture1.pptx",
                locator="slide 12",
                title="稳定性",
                topic="稳定性",
                embedding=embedding.embed("劳斯判据用于判断线性定常系统的稳定性。"),
            )

            result = service.answer("学校食堂几点开门？", user_id="openid-1")

            self.assertEqual(result.confidence, "low")
            self.assertFalse(result.answered_from_materials)
            # 混合模式：无课程资料匹配时，回答应明确说明资料未覆盖
            self.assertIn("课程资料中暂未找到", result.answer)
        finally:
            store.close()
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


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

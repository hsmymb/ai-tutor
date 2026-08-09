from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class RetrievalToolTests(unittest.TestCase):
    def make_service(self):
        from ai_tutor.persistence.repositories import TutorRepository
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.retrieval.service import RetrievalService

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        store = TutorRepository(Path(temp_dir.name) / "retrieval.db")
        self.addCleanup(store.close)
        store.initialize()
        embedding = HashingEmbeddingClient(dimensions=64)
        service = RetrievalService(
            store=store,
            embedding_client=embedding,
            confidence_threshold=0.0,
        )
        return service, store, embedding

    def test_course_retrieval_returns_bounded_source_metadata(self):
        from ai_tutor.agent.tools.retrieval import build_course_retrieval_tool

        service, store, embedding = self.make_service()
        material_id = store.add_material("根轨迹课件", "lecture.pptx", "pptx")
        text = "根轨迹表示闭环极点随开环增益变化形成的轨迹。" + "补充" * 700
        chunk_id = store.add_chunk(
            material_id=material_id,
            text=text,
            source_file="lecture.pptx",
            locator="slide 5",
            title="根轨迹",
            topic="根轨迹",
            embedding=embedding.embed(text),
        )

        tool = build_course_retrieval_tool(service)
        payload = json.loads(
            tool.invoke({"query": "根轨迹是什么", "topic": "根轨迹", "limit": 50})
        )

        self.assertEqual(payload["kind"], "retrieval")
        self.assertEqual(payload["items"][0]["source_file"], "lecture.pptx")
        self.assertEqual(payload["items"][0]["chunk_id"], chunk_id)
        self.assertLessEqual(len(payload["items"]), 8)
        self.assertLessEqual(len(payload["items"][0]["text"]), 1200)

    def test_course_retrieval_returns_empty_items_for_empty_database(self):
        from ai_tutor.agent.tools.retrieval import build_course_retrieval_tool

        service, _, _ = self.make_service()
        tool = build_course_retrieval_tool(service)
        payload = json.loads(tool.invoke({"query": "根轨迹", "topic": "根轨迹"}))

        self.assertEqual(payload, {"kind": "retrieval", "items": []})


if __name__ == "__main__":
    unittest.main()

import unittest


class PackageBoundaryTests(unittest.TestCase):
    def test_retrieval_and_integration_public_imports(self):
        from ai_tutor.integrations.wechat import verify_signature
        from ai_tutor.retrieval.chunking import classify_topic
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient

        self.assertEqual(classify_topic("根轨迹怎么画"), "根轨迹")
        self.assertEqual(len(HashingEmbeddingClient(dimensions=8).embed("根轨迹")), 8)
        self.assertTrue(callable(verify_signature))


if __name__ == "__main__":
    unittest.main()

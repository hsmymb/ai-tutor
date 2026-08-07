from __future__ import annotations

import unittest

from langchain_core.messages import AIMessage


class RepairGateway:
    def invoke(self, messages, tools):
        return AIMessage(content="修复后的回答 [资料#1]")


class AgentVerificationTests(unittest.TestCase):
    def base_state(self):
        return {
            "question": "根轨迹是什么？",
            "intent": "course",
            "topic": "根轨迹",
            "retrieved_chunks": [
                {
                    "chunk_id": 1,
                    "source_file": "lecture.pptx",
                    "locator": "slide 5",
                    "title": "根轨迹",
                    "topic": "根轨迹",
                    "score": 0.9,
                    "text": "根轨迹描述闭环极点随增益变化的轨迹。",
                }
            ],
            "calculations": [],
            "retry_count": 0,
        }

    def test_valid_citation_passes_and_invented_source_fails(self):
        from ai_tutor.agent.nodes.verification import verify_answer

        state = self.base_state()
        valid = verify_answer({**state, "draft": "根轨迹描述闭环极点变化。[资料#1]"})
        invented = verify_answer({**state, "draft": "错误引用。[资料#999]"})

        self.assertTrue(valid["verification"]["passed"])
        self.assertFalse(invented["verification"]["passed"])
        self.assertIn("invented_citation:999", invented["verification"]["issues"])

    def test_formula_result_mismatch_is_rejected(self):
        from ai_tutor.agent.nodes.verification import verify_answer

        state = self.base_state()
        state["retrieved_chunks"] = []
        state["calculations"] = [
            {
                "kind": "calculation",
                "operation": "solve",
                "normalized_input": {"expression": "s**2 + 3*s + 2", "symbol": "s"},
                "result": ["-2", "-1"],
            }
        ]
        result = verify_answer({**state, "draft": "计算结果：3"})
        self.assertIn("formula_result_mismatch", result["verification"]["issues"])

    def test_repair_is_limited_to_one_then_routes_fallback(self):
        from ai_tutor.agent.nodes.verification import repair_answer, verification_route

        state = self.base_state()
        state.update(
            {
                "draft": "错误引用 [资料#2]",
                "verification": {"passed": False, "issues": ["invented_citation:2"]},
            }
        )
        repaired = repair_answer(state, RepairGateway())
        self.assertEqual(repaired["retry_count"], 1)
        self.assertEqual(verification_route({"verification": {"passed": False}, "retry_count": 1}), "fallback")

    def test_off_course_and_no_material_fallback_contracts(self):
        from ai_tutor.agent.nodes.finalization import fallback_answer

        off_course = fallback_answer(
            {"question": "食堂吃什么？", "intent": "off_course", "topic": "其他"}
        )
        no_material = fallback_answer(
            {"question": "根轨迹是什么？", "intent": "course", "topic": "根轨迹"}
        )

        self.assertIn("自动控制原理", off_course["answer"])
        self.assertEqual(off_course["sources"], [])
        self.assertEqual(no_material["confidence"], "low")
        self.assertFalse(no_material["answered_from_materials"])
        self.assertEqual(no_material["sources"], [])

    def test_finalize_and_answer_result_keep_api_contract(self):
        from ai_tutor.agent.nodes.finalization import finalize_answer
        from ai_tutor.agent.result import AnswerResult

        state = self.base_state()
        finalized = finalize_answer({**state, "draft": "有依据的回答。[资料#1]"})
        result = AnswerResult(
            answer=finalized["answer"],
            topic=finalized["topic"],
            confidence=finalized["confidence"],
            answered_from_materials=finalized["answered_from_materials"],
            sources=finalized["sources"],
            thread_id="thread-1",
            run_id="run-1",
        ).as_dict()

        self.assertEqual(result["sources"][0]["chunk_id"], 1)
        self.assertEqual(result["thread_id"], "thread-1")
        self.assertEqual(result["run_id"], "run-1")


if __name__ == "__main__":
    unittest.main()

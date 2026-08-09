from __future__ import annotations

import json
import unittest

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


class ScriptedGateway:
    def __init__(self, response):
        self.response = response
        self.messages = None
        self.tools = None

    def invoke(self, messages, tools):
        self.messages = messages
        self.tools = tools
        return self.response


class RoutingNodeTests(unittest.TestCase):
    def test_normalize_whitespace_returns_helpful_answer(self):
        from ai_tutor.agent.nodes.routing import normalize_input

        result = normalize_input({"question": "   ", "messages": []})
        self.assertEqual(result["question"], "")
        self.assertIn("问题", result["answer"])

    def test_routes_off_course_and_control_topics(self):
        from ai_tutor.agent.nodes.routing import route_intent

        off_course = route_intent({"question": "今天食堂吃什么？"})
        root_locus = route_intent({"question": "根轨迹怎么画？"})
        state_space = route_intent({"question": "状态空间的可控性如何判断？"})

        self.assertEqual(off_course["intent"], "off_course")
        self.assertEqual(root_locus, {"intent": "course", "topic": "根轨迹"})
        self.assertEqual(state_space, {"intent": "course", "topic": "状态空间"})


class ReasoningNodeTests(unittest.TestCase):
    def test_reasoning_invokes_gateway_with_rules_and_tools(self):
        from ai_tutor.agent.nodes.reasoning import build_reasoning_node

        response = AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "course_retrieval",
                    "args": {"query": "根轨迹", "topic": "根轨迹"},
                    "id": "call-1",
                    "type": "tool_call",
                }
            ],
        )
        gateway = ScriptedGateway(response)
        fake_tool = type("FakeTool", (), {"name": "course_retrieval"})()
        node = build_reasoning_node(gateway, [fake_tool], max_tool_steps=6)
        result = node(
            {
                "question": "根轨迹是什么？",
                "messages": [HumanMessage(content="根轨迹是什么？")],
                "summary": "此前讨论稳定性",
                "recalled_memories": [],
                "step_count": 1,
            }
        )

        self.assertEqual(result["messages"][0], response)
        self.assertEqual(result["draft"], "")
        self.assertIn("剩余工具步骤：5", gateway.messages[0].content)
        self.assertEqual(gateway.tools[0].name, "course_retrieval")

    def test_collects_whitelisted_tool_evidence_and_counts_each_call(self):
        from ai_tutor.agent.nodes.reasoning import collect_tool_evidence

        messages = [
            HumanMessage(content="问题"),
            ToolMessage(
                name="course_retrieval",
                tool_call_id="r1",
                content=json.dumps({"kind": "retrieval", "items": [{"chunk_id": 7}]}),
            ),
            ToolMessage(
                name="control_math",
                tool_call_id="m1",
                content=json.dumps({"kind": "calculation", "result": 2}),
            ),
            ToolMessage(
                name="memory_recall",
                tool_call_id="x1",
                content=json.dumps({"kind": "memory", "summary": "摘要", "items": [{"entity_key": "plant"}]}),
            ),
        ]
        result = collect_tool_evidence({"messages": messages, "step_count": 2})

        self.assertEqual(result["step_count"], 5)
        self.assertEqual(result["retrieved_chunks"][0]["chunk_id"], 7)
        self.assertEqual(result["calculations"][0]["result"], 2)
        self.assertEqual(result["recalled_memories"][0]["entity_key"], "plant")
        self.assertEqual(result["summary"], "摘要")

    def test_invalid_tool_output_records_error_and_budget_exhaustion_routes_fallback(self):
        from ai_tutor.agent.nodes.reasoning import collect_tool_evidence, reasoning_route

        result = collect_tool_evidence(
            {
                "messages": [
                    ToolMessage(name="course_retrieval", tool_call_id="bad", content="not-json")
                ],
                "step_count": 5,
            }
        )
        self.assertEqual(result["errors"][0]["type"], "tool_output_invalid")
        self.assertEqual(reasoning_route({"step_count": 6}, max_tool_steps=6), "fallback")


if __name__ == "__main__":
    unittest.main()

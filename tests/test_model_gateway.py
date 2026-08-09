from __future__ import annotations

import json
import unittest

import httpx
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool


@tool("course_retrieval")
def sample_retrieval(query: str, topic: str = "其他") -> str:
    """Retrieve course evidence."""
    return "{}"


class ModelGatewayTests(unittest.TestCase):
    def test_deepseek_serializes_tools_and_converts_tool_calls(self):
        from ai_tutor.integrations.llm import DeepSeekModelGateway

        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured.update(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call-1",
                                        "type": "function",
                                        "function": {
                                            "name": "course_retrieval",
                                            "arguments": json.dumps(
                                                {"query": "根轨迹", "topic": "根轨迹"}
                                            ),
                                        },
                                    }
                                ],
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        gateway = DeepSeekModelGateway(
            api_key="test-key",
            model="deepseek-chat-test",
            client=client,
            max_retries=1,
        )
        response = gateway.invoke([HumanMessage(content="根轨迹是什么？")], [sample_retrieval])

        self.assertIsInstance(response, AIMessage)
        self.assertEqual(response.tool_calls[0]["name"], "course_retrieval")
        self.assertEqual(response.tool_calls[0]["args"]["topic"], "根轨迹")
        self.assertEqual(captured["model"], "deepseek-chat-test")
        self.assertEqual(captured["tool_choice"], "auto")
        self.assertEqual(captured["temperature"], 0.2)
        self.assertEqual(captured["messages"][0]["role"], "user")
        self.assertEqual(captured["tools"][0]["function"]["name"], "course_retrieval")
        self.assertIn("properties", captured["tools"][0]["function"]["parameters"])
        self.assertEqual(response.response_metadata["token_usage"]["total_tokens"], 14)

    def test_503_retry_exhaustion_uses_deterministic_gateway(self):
        from ai_tutor.integrations.llm import DeepSeekModelGateway

        attempts = 0

        def handler(_: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(503, json={"error": "busy"})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        gateway = DeepSeekModelGateway(
            api_key="test-key",
            client=client,
            max_retries=2,
            retry_backoff=0,
        )
        response = gateway.invoke([HumanMessage(content="根轨迹是什么？")], [sample_retrieval])

        self.assertEqual(attempts, 2)
        self.assertEqual(response.tool_calls[0]["name"], "course_retrieval")
        self.assertEqual(response.response_metadata["provider"], "deterministic-local")


if __name__ == "__main__":
    unittest.main()

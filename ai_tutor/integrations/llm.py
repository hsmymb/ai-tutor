from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

from ..retrieval.chunking import classify_topic
from ..retrieval.models import RetrievedChunk

_DISCLAIMER_RE = re.compile(
    r"\n*\s*以上内容基于通用知识[，,]课程资料中暂未覆盖此部分[。.]?\s*$"
)


def _strip_disclaimer(text: str) -> str:
    return _DISCLAIMER_RE.sub("", text).rstrip()


class LLMClient(Protocol):
    def generate_answer(self, question: str, context_chunks: list[RetrievedChunk], topic: str) -> str:
        ...


def build_prompt(question: str, context_chunks: list[RetrievedChunk], topic: str) -> list[dict[str, str]]:
    if context_chunks:
        context = "\n\n".join(
            f"[{index + 1}] {chunk.source_file} {chunk.locator} {chunk.title}\n{chunk.text}"
            for index, chunk in enumerate(context_chunks)
        )
        material_section = f"===课程资料开始===\n{context}\n===课程资料结束==="
    else:
        material_section = "（暂无课程资料，直接运用你的专业知识回答）"

    system = (
        "你是《自动控制原理》课程的AI教学助手，面向本科生。你的目标是'启发诱导'而非直接给出答案。\n\n"

        "## 回答规则\n"
        "1. 优先从课程资料中寻找答案。如果课程资料中有相关内容，以课程资料为准，引用具体来源。\n"
        "2. 如果课程资料中没有直接相关内容，但问题属于自动控制原理学科基础知识，运用你的专业知识回答。\n"
        "3. 绝对不回答与自动控制原理课程完全无关的问题（如闲聊、其他学科等）。\n"
        "4. 回答风格：先给结论或要点，再给必要的推导或学习提示，引导学生思考而不是直接填鸭。\n"
        "5. 如果学生问的是具体的作业题答案，给思路和提示，不要直接给出完整解答。\n\n"

        "## 输出格式\n"
        "- 用通俗易懂的语言，避免过于学术化的表述\n"
        "- 公式用 LaTeX 格式，如 $G(s) = \\frac{1}{s+1}$\n"
        "- 如果引用了课程资料，在末尾列出依据来源\n"
        "- 不要在回答末尾添加任何免责声明或提示语（如「以上内容基于通用知识」等）"
    )
    user = f"知识点分类：{topic}\n\n{material_section}\n\n学生问题：{question}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


@dataclass
class EchoLLMClient:
    """Local deterministic answerer for demos and tests when no API key is configured."""

    max_context_chars: int = 360

    def generate_answer(self, question: str, context_chunks: list[RetrievedChunk], topic: str) -> str:
        if not context_chunks:
            return (
                f"课程资料中暂未找到与「{question}」（知识点：{topic}）直接相关的内容。\n\n"
                f"学习建议：建议从定义出发，结合传递函数框图和典型系统（如一阶/二阶系统）来理解该知识点。"
            )
        summary = context_chunks[0].text[: self.max_context_chars]
        source_lines = "\n".join(
            f"- {chunk.source_file} {chunk.locator} {chunk.title}".strip()
            for chunk in context_chunks[:3]
        )
        return (
            f"关于「{question}」，课程资料中与「{topic}」最相关的内容是：{summary}\n\n"
            f"学习提示：先确认概念定义，再结合典型例题或系统框图理解它在稳定性、动态性能分析中的作用。\n\n"
            f"依据来源：\n{source_lines}"
        )


@dataclass
class DeepSeekClient:
    api_key: str
    model: str = "deepseek-chat"
    base_url: str = "https://api.deepseek.com"
    timeout: float = 60.0
    max_retries: int = 3

    @classmethod
    def from_env(cls) -> "DeepSeekClient | None":
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            return None
        return cls(
            api_key=api_key,
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        )

    def generate_answer(self, question: str, context_chunks: list[RetrievedChunk], topic: str) -> str:
        import time

        endpoint = self.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.model,
            "messages": build_prompt(question, context_chunks, topic),
            "temperature": 0.2,
            "stream": False,
            "thinking": {"type": "disabled"},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(endpoint, json=payload, headers=headers)
                    response.raise_for_status()
                    data = response.json()
                return _strip_disclaimer(str(data["choices"][0]["message"]["content"]).strip())
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if exc.response.status_code == 503 and attempt < self.max_retries:
                    time.sleep(2 * attempt)
                    continue
                raise RuntimeError(
                    f"DeepSeek API 返回错误 {exc.response.status_code}: 服务繁忙，请稍后再试"
                ) from exc
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(2 * attempt)
                    continue
                raise RuntimeError(f"DeepSeek API 请求失败: {exc}") from exc
        raise RuntimeError(f"DeepSeek API 请求失败（重试 {self.max_retries} 次）: {last_exc}") from last_exc


def default_llm_client() -> LLMClient:
    deepseek = DeepSeekClient.from_env()
    if not deepseek:
        return EchoLLMClient()
    return _FallbackLLMClient(primary=deepseek, fallback=EchoLLMClient())


@dataclass
class _FallbackLLMClient:
    """Wraps a primary LLM with automatic fallback on failure."""

    primary: LLMClient
    fallback: LLMClient

    def generate_answer(self, question: str, context_chunks: list[RetrievedChunk], topic: str) -> str:
        try:
            return _strip_disclaimer(self.primary.generate_answer(question, context_chunks, topic))
        except Exception as exc:
            logging.getLogger("ai_tutor.integrations.llm").warning(
                "主 LLM 调用失败，降级到备用: %s", exc
            )
            return _strip_disclaimer(self.fallback.generate_answer(question, context_chunks, topic))


class ModelGateway(Protocol):
    def invoke(self, messages: list[BaseMessage], tools: list[BaseTool]) -> AIMessage:
        ...

    def summarize(self, messages: list[BaseMessage]) -> str:
        ...

    def verify(self, question: str, answer: str, evidence: dict[str, Any]) -> dict[str, Any]:
        ...


def _serialize_message(message: BaseMessage) -> dict[str, Any]:
    if isinstance(message, SystemMessage):
        return {"role": "system", "content": message.content}
    if isinstance(message, HumanMessage):
        return {"role": "user", "content": message.content}
    if isinstance(message, ToolMessage):
        return {
            "role": "tool",
            "content": message.content,
            "tool_call_id": message.tool_call_id,
        }
    if isinstance(message, AIMessage):
        serialized: dict[str, Any] = {"role": "assistant", "content": message.content or ""}
        if message.tool_calls:
            serialized["tool_calls"] = [
                {
                    "id": call["id"],
                    "type": "function",
                    "function": {
                        "name": call["name"],
                        "arguments": json.dumps(call["args"], ensure_ascii=False),
                    },
                }
                for call in message.tool_calls
            ]
        return serialized
    return {"role": "user", "content": str(message.content)}


def _serialize_tool(base_tool: BaseTool) -> dict[str, Any]:
    args_schema = base_tool.args_schema or base_tool.get_input_schema()
    parameters = args_schema.model_json_schema()
    return {
        "type": "function",
        "function": {
            "name": base_tool.name,
            "description": base_tool.description,
            "parameters": parameters,
        },
    }


@dataclass
class DeterministicModelGateway:
    """Offline model substitute that makes bounded, evidence-aware decisions."""

    max_excerpt_chars: int = 520

    def invoke(self, messages: list[BaseMessage], tools: list[BaseTool]) -> AIMessage:
        tool_names = {base_tool.name for base_tool in tools}
        question = next(
            (
                str(message.content)
                for message in reversed(messages)
                if isinstance(message, HumanMessage)
            ),
            "",
        )
        tool_payloads: list[dict[str, Any]] = []
        for message in messages:
            if not isinstance(message, ToolMessage):
                continue
            try:
                payload = json.loads(str(message.content))
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                tool_payloads.append(payload)

        calculation = next(
            (payload for payload in reversed(tool_payloads) if payload.get("kind") == "calculation"),
            None,
        )
        retrieval = next(
            (payload for payload in reversed(tool_payloads) if payload.get("kind") == "retrieval"),
            None,
        )
        if calculation:
            result = calculation.get("result", "")
            return AIMessage(
                content=f"计算结果：{json.dumps(result, ensure_ascii=False)}",
                response_metadata={"provider": "deterministic-local"},
            )
        if retrieval and retrieval.get("items"):
            item = retrieval["items"][0]
            source = f"{item.get('source_file', '')} {item.get('locator', '')}".strip()
            answer = str(item.get("text", ""))[: self.max_excerpt_chars]
            return AIMessage(
                content=f"根据课程资料，{answer}\n\n依据来源：\n- [资料#{item.get('chunk_id')}] {source}",
                response_metadata={"provider": "deterministic-local"},
            )

        solve_match = re.search(r"([A-Za-z]\s*\*\*\s*\d[^=，。]*)", question)
        if solve_match and "control_math" in tool_names and any(word in question for word in ("求解", "计算")):
            expression = solve_match.group(1).strip()
            symbol_match = re.search(r"[A-Za-z]", expression)
            symbol = symbol_match.group(0) if symbol_match else "s"
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "control_math",
                        "args": {
                            "operation": "solve",
                            "arguments": {"expression": expression, "symbol": symbol},
                        },
                        "id": "local-control-math-1",
                        "type": "tool_call",
                    }
                ],
                response_metadata={"provider": "deterministic-local"},
            )
        if classify_topic(question) != "其他" and "course_retrieval" in tool_names:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "course_retrieval",
                        "args": {"query": question, "topic": classify_topic(question), "limit": 5},
                        "id": "local-course-retrieval-1",
                        "type": "tool_call",
                    }
                ],
                response_metadata={"provider": "deterministic-local"},
            )
        return AIMessage(
            content="当前没有足够的课程资料依据。建议先从定义、典型系统模型和教材例题入手分析。",
            response_metadata={"provider": "deterministic-local", "confidence": "low"},
        )

    def summarize(self, messages: list[BaseMessage]) -> str:
        lines = []
        for message in messages:
            if isinstance(message, (HumanMessage, AIMessage)) and message.content:
                lines.append(f"- {' '.join(str(message.content).split())[:240]}")
        return "\n".join(lines)[:2000]

    def verify(self, question: str, answer: str, evidence: dict[str, Any]) -> dict[str, Any]:
        issues = [] if answer.strip() else ["empty_answer"]
        return {"passed": not issues, "issues": issues, "needs_repair": bool(issues)}


@dataclass
class DeepSeekModelGateway:
    api_key: str
    model: str = "deepseek-chat"
    base_url: str = "https://api.deepseek.com"
    timeout: float = 60.0
    max_retries: int = 3
    retry_backoff: float = 0.5
    client: httpx.Client | None = None
    fallback: ModelGateway | None = None

    @classmethod
    def from_env(cls) -> "DeepSeekModelGateway | None":
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            return None
        return cls(
            api_key=api_key,
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        )

    def invoke(self, messages: list[BaseMessage], tools: list[BaseTool]) -> AIMessage:
        endpoint = self.base_url.rstrip("/") + "/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_serialize_message(message) for message in messages],
            "temperature": 0.2,
            "stream": False,
            "tool_choice": "auto",
        }
        if tools:
            payload["tools"] = [_serialize_tool(base_tool) for base_tool in tools]
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last_error: Exception | None = None

        for attempt in range(self.max_retries):
            try:
                if self.client is None:
                    with httpx.Client(timeout=self.timeout) as client:
                        response = client.post(endpoint, json=payload, headers=headers)
                else:
                    response = self.client.post(endpoint, json=payload, headers=headers, timeout=self.timeout)
                response.raise_for_status()
                return self._to_ai_message(response.json())
            except (httpx.HTTPError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                retryable = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code in {
                    429,
                    500,
                    502,
                    503,
                    504,
                }
                if retryable and attempt + 1 < self.max_retries:
                    if self.retry_backoff:
                        time.sleep(self.retry_backoff * (attempt + 1))
                    continue
                break

        logging.getLogger("ai_tutor.integrations.llm").warning(
            "DeepSeek gateway fallback: %s", last_error
        )
        fallback = self.fallback or DeterministicModelGateway()
        return fallback.invoke(messages, tools)

    def _to_ai_message(self, data: dict[str, Any]) -> AIMessage:
        message = data["choices"][0]["message"]
        tool_calls = []
        for raw_call in message.get("tool_calls", []):
            arguments = json.loads(raw_call["function"].get("arguments") or "{}")
            if not isinstance(arguments, dict):
                raise ValueError("tool arguments must be a JSON object")
            tool_calls.append(
                {
                    "name": raw_call["function"]["name"],
                    "args": arguments,
                    "id": raw_call["id"],
                    "type": "tool_call",
                }
            )
        return AIMessage(
            content=message.get("content") or "",
            tool_calls=tool_calls,
            response_metadata={
                "provider": "deepseek",
                "model": self.model,
                "token_usage": data.get("usage", {}),
            },
        )

    def summarize(self, messages: list[BaseMessage]) -> str:
        response = self.invoke(
            [SystemMessage(content="Summarize confirmed course context without chain-of-thought."), *messages],
            [],
        )
        return str(response.content)[:2000]

    def verify(self, question: str, answer: str, evidence: dict[str, Any]) -> dict[str, Any]:
        prompt = (
            "Return JSON with passed, issues, and needs_repair.\n"
            f"Question: {question}\nAnswer: {answer}\nEvidence: {json.dumps(evidence, ensure_ascii=False)}"
        )
        response = self.invoke([SystemMessage(content="Verify a grounded control-theory answer."), HumanMessage(content=prompt)], [])
        try:
            result = json.loads(str(response.content))
            return result if isinstance(result, dict) else {"passed": True, "issues": []}
        except json.JSONDecodeError:
            return DeterministicModelGateway().verify(question, answer, evidence)


def default_model_gateway() -> ModelGateway:
    return DeepSeekModelGateway.from_env() or DeterministicModelGateway()

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from .models import RetrievedChunk


import re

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
                f"关于「{question}」（知识点：{topic}），这是一个该领域的基础概念。\n\n"
                f"学习提示：建议从定义出发，结合传递函数框图和典型系统（如一阶/二阶系统）来理解。\n\n"
                f"以上内容基于通用知识，课程资料中暂未覆盖此部分。"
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
    model: str = "deepseek-v4-pro"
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
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro"),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        )

    def generate_answer(self, question: str, context_chunks: list[RetrievedChunk], topic: str) -> str:
        import time

        endpoint = self.base_url.rstrip("/") + "/chat/completions"
        payload = json.dumps(
            {
                "model": self.model,
                "messages": build_prompt(question, context_chunks, topic),
                "temperature": 0.2,
                "stream": False,
                "thinking": {"type": "disabled"},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            endpoint,
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    data = json.loads(response.read().decode("utf-8"))
                return _strip_disclaimer(str(data["choices"][0]["message"]["content"]).strip())
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code == 503 and attempt < self.max_retries:
                    time.sleep(2 * attempt)
                    continue
                raise RuntimeError(
                    f"DeepSeek API 返回错误 {exc.code}: 服务繁忙，请稍后再试"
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
        except Exception:
            return _strip_disclaimer(self.fallback.generate_answer(question, context_chunks, topic))

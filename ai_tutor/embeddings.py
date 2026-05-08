from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from .chunking import TOPIC_KEYWORDS


class EmbeddingClient(Protocol):
    def embed(self, text: str) -> list[float]:
        ...


def _tokens(text: str) -> list[str]:
    lowered = (text or "").lower()
    tokens: list[str] = []
    for topic, keywords in TOPIC_KEYWORDS.items():
        for keyword in keywords:
            if keyword.lower() in lowered:
                tokens.append(keyword.lower())
        if topic in text:
            tokens.append(topic)
    tokens.extend(re.findall(r"[a-zA-Z0-9_]+", lowered))
    cjk = re.findall(r"[\u4e00-\u9fff]+", text or "")
    for segment in cjk:
        tokens.extend(segment[index : index + 2] for index in range(max(0, len(segment) - 1)))
    return tokens


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


@dataclass
class HashingEmbeddingClient:
    dimensions: int = 384

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in _tokens(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += 1.0
        norm = math.sqrt(sum(value * value for value in vector))
        if norm:
            vector = [value / norm for value in vector]
        return vector


@dataclass
class DashScopeEmbeddingClient:
    api_key: str
    model: str = "text-embedding-v4"
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    timeout: float = 20.0

    @classmethod
    def from_env(cls) -> "DashScopeEmbeddingClient | None":
        api_key = os.getenv("DASHSCOPE_API_KEY")
        if not api_key:
            return None
        return cls(
            api_key=api_key,
            model=os.getenv("DASHSCOPE_EMBEDDING_MODEL", "text-embedding-v4"),
            base_url=os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
        )

    def embed(self, text: str) -> list[float]:
        endpoint = self.base_url.rstrip("/") + "/embeddings"
        payload = json.dumps({"model": self.model, "input": text}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            endpoint,
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(f"DashScope embedding request failed: {exc}") from exc
        return [float(value) for value in data["data"][0]["embedding"]]


def default_embedding_client() -> EmbeddingClient:
    return DashScopeEmbeddingClient.from_env() or HashingEmbeddingClient()

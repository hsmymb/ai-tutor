from __future__ import annotations

import re

from .models import TextChunk


TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "自动控制系统概述": ("自动控制", "反馈控制", "开环", "闭环", "控制系统"),
    "数学模型": ("传递函数", "微分方程", "方块图", "信号流图", "梅森公式", "数学模型"),
    "时域分析": ("时域", "阶跃响应", "超调", "调节时间", "稳态误差", "一阶系统", "二阶系统"),
    "稳定性": ("稳定性", "劳斯", "赫尔维茨", "routh", "hurwitz"),
    "根轨迹": ("根轨迹", "闭环极点", "开环增益", "根轨迹法"),
    "频域分析": ("频域", "奈奎斯特", "伯德", "bode", "nyquist", "相位裕度", "幅值裕度"),
    "校正设计": ("校正", "超前", "滞后", "pid", "串联校正", "控制器设计"),
    "状态空间": ("状态空间", "状态方程", "可控性", "能控性", "可观性", "状态反馈"),
}


def normalize_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "")
    return text.strip()


def classify_topic(text: str) -> str:
    normalized = normalize_text(text).lower()
    scores: dict[str, int] = {}
    positions: dict[str, int] = {}
    for topic, keywords in TOPIC_KEYWORDS.items():
        score = 0
        first_position = len(normalized) + 1
        if topic.lower() in normalized:
            score += 4
            first_position = min(first_position, normalized.find(topic.lower()))
        for keyword in keywords:
            keyword_lower = keyword.lower()
            if keyword_lower in normalized:
                score += 2 if len(keyword) >= 3 else 1
                first_position = min(first_position, normalized.find(keyword_lower))
        if score:
            scores[topic] = score
            positions[topic] = first_position
    if not scores:
        return "其他"
    return sorted(scores, key=lambda topic: (-scores[topic], positions[topic]))[0]


def chunk_text(
    text: str,
    *,
    material_id: int,
    source_file: str,
    locator: str,
    title: str = "",
    max_chars: int = 720,
    overlap: int = 80,
) -> list[TextChunk]:
    normalized = normalize_text(text)
    if not normalized:
        return []
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must be non-negative and smaller than max_chars")

    chunks: list[TextChunk] = []
    start = 0
    index = 0
    while start < len(normalized):
        end = min(start + max_chars, len(normalized))
        if end < len(normalized):
            punctuation = max(
                normalized.rfind("。", start, end),
                normalized.rfind("；", start, end),
                normalized.rfind(";", start, end),
                normalized.rfind(".", start, end),
            )
            if punctuation > start + max_chars // 2:
                end = punctuation + 1
        chunk_body = normalized[start:end].strip()
        if chunk_body:
            chunks.append(
                TextChunk(
                    material_id=material_id,
                    text=chunk_body,
                    source_file=source_file,
                    locator=locator,
                    title=title,
                    topic=classify_topic(f"{title} {chunk_body}"),
                    chunk_index=index,
                )
            )
            index += 1
        if end >= len(normalized):
            break
        start = max(0, end - overlap)
    return chunks

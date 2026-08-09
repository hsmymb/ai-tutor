from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.graph import MessagesState


class VerificationResult(TypedDict, total=False):
    passed: bool
    issues: list[str]
    needs_repair: bool
    confidence: str


class AgentState(MessagesState, total=False):
    question: str
    channel: str
    request_id: str
    intent: str
    topic: str
    entities: list[dict[str, Any]]
    summary: str
    retrieved_chunks: list[dict[str, Any]]
    calculations: list[dict[str, Any]]
    recalled_memories: list[dict[str, Any]]
    step_count: int
    retry_count: int
    deadline: float
    draft: str
    verification: dict[str, Any]
    answer: str
    sources: list[dict[str, Any]]
    confidence: str
    answered_from_materials: bool
    errors: list[dict[str, str]]
    fallback_reason: str
    path: list[str]
    question_id: int
    similar_questions: list[dict[str, Any]]


@dataclass(frozen=True)
class RuntimeContext:
    user_id_hash: str
    thread_id: str
    channel: str
    repository: Any = None
    retrieval_service: Any = None
    memory_service: Any = None
    model_gateway: Any = None
    telemetry: Any = None
    max_tool_steps: int = 6
    max_repairs: int = 1


def initial_state(
    question: str,
    *,
    channel: str,
    request_id: str,
    deadline: float = 0.0,
) -> AgentState:
    return {
        "messages": [{"role": "user", "content": question}],
        "question": question,
        "channel": channel,
        "request_id": request_id,
        "intent": "",
        "topic": "其他",
        "entities": [],
        "summary": "",
        "retrieved_chunks": [],
        "calculations": [],
        "recalled_memories": [],
        "step_count": 0,
        "retry_count": 0,
        "deadline": deadline,
        "draft": "",
        "verification": {},
        "answer": "",
        "sources": [],
        "confidence": "low",
        "answered_from_materials": False,
        "errors": [],
        "fallback_reason": "",
        "path": [],
        "similar_questions": [],
    }


def tool_budget_available(state: AgentState, *, max_tool_steps: int = 6) -> bool:
    return int(state.get("step_count", 0)) < max_tool_steps

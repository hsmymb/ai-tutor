from __future__ import annotations

import inspect
import time
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime

from ..integrations.llm import ModelGateway
from ..persistence.repositories import TutorRepository, user_hash
from ..retrieval.embeddings import EmbeddingClient
from .nodes.finalization import fallback_answer, finalize_answer
from .nodes.memory import apply_memory_policy
from .nodes.reasoning import build_reasoning_node, collect_tool_evidence, reasoning_route
from .nodes.routing import normalize_input, route_intent
from .nodes.verification import repair_answer, verification_route, verify_answer
from .state import AgentState, RuntimeContext


def _wrap_node(name: str, node: Callable[..., dict[str, Any]]):
    accepts_runtime = len(inspect.signature(node).parameters) > 1

    def wrapped(state: AgentState, runtime: Runtime[RuntimeContext]) -> dict[str, Any]:
        started = time.perf_counter()
        telemetry = runtime.context.telemetry if runtime.context else None
        try:
            update = node(state, runtime) if accepts_runtime else node(state)
            update = dict(update or {})
            update["path"] = [*state.get("path", []), name]
            if telemetry:
                telemetry.record_step(
                    run_id=state.get("request_id", ""),
                    node=name,
                    attempt=int(state.get("retry_count", 0)) + 1,
                    status="ok",
                    duration_ms=(time.perf_counter() - started) * 1000,
                    input_data={"question": state.get("question", ""), "step_count": state.get("step_count", 0)},
                    output_data={key: value for key, value in update.items() if key != "messages"},
                )
            return update
        except Exception as exc:
            if telemetry:
                telemetry.record_step(
                    run_id=state.get("request_id", ""),
                    node=name,
                    attempt=int(state.get("retry_count", 0)) + 1,
                    status="error",
                    duration_ms=(time.perf_counter() - started) * 1000,
                    input_data={"question": state.get("question", "")},
                    output_data={},
                    error_type=type(exc).__name__,
                )
            raise

    wrapped.__name__ = f"telemetry_{name}"
    return wrapped


def build_agent_graph(
    *,
    model_gateway: ModelGateway,
    tools: list[Any],
    store: TutorRepository,
    embedding_client: EmbeddingClient,
    checkpointer: Any = None,
    max_tool_steps: int = 6,
    max_repairs: int = 1,
    recent_turns: int = 8,
):
    reasoning_node = build_reasoning_node(
        model_gateway,
        tools,
        max_tool_steps=max_tool_steps,
    )

    def load_context_node(state: AgentState, runtime: Runtime[RuntimeContext]) -> dict[str, Any]:
        if runtime.context is None:
            return {}
        summary = store.get_summary(user_hash(runtime.context.thread_id))
        return {"summary": summary["summary"] if summary else ""}

    def update_memory_node(state: AgentState, runtime: Runtime[RuntimeContext]) -> dict[str, Any]:
        if runtime.context is None:
            return {}
        existing = store.get_summary(user_hash(runtime.context.thread_id))
        policy = apply_memory_policy(
            list(state.get("messages", [])),
            existing_summary=existing["summary"] if existing else "",
            recent_turns=recent_turns,
            model_gateway=model_gateway,
        )
        if policy["summarized_message_count"]:
            previous_count = int(existing["through_message_count"]) if existing else 0
            store.upsert_summary(
                user_hash(runtime.context.thread_id),
                policy["summary"],
                through_message_count=previous_count + policy["summarized_message_count"],
            )
        return {"summary": policy["summary"]}

    def persist_node(state: AgentState, runtime: Runtime[RuntimeContext]) -> dict[str, Any]:
        errors = list(state.get("errors", []))
        update: dict[str, Any] = {"errors": errors}
        telemetry = runtime.context.telemetry if runtime.context else None
        try:
            embedding = embedding_client.embed(str(state.get("question", "")))
            question_id = store.log_question(
                user_id="",
                user_id_hash_value=runtime.context.user_id_hash if runtime.context else user_hash("anonymous"),
                question=str(state.get("question", "")),
                answer=str(state.get("answer", "")),
                topic=str(state.get("topic", "其他")),
                confidence=str(state.get("confidence", "low")),
                answered_from_materials=bool(state.get("answered_from_materials", False)),
                sources=list(state.get("sources", [])),
                embedding=embedding,
            )
            update["question_id"] = question_id
            update["similar_questions"] = store.similar_questions(
                embedding,
                exclude_id=question_id,
                limit=3,
            )
            status = "complete"
        except Exception as exc:
            errors.append({"type": "question_log_failed", "message": str(exc)[:200]})
            status = "infrastructure_failure"
        if telemetry:
            telemetry.finish_run(
                run_id=str(state.get("request_id", "")),
                status=status,
                path=[*state.get("path", []), "persist"],
                confidence=str(state.get("confidence", "low")),
                answered_from_materials=bool(state.get("answered_from_materials", False)),
                tool_calls=int(state.get("step_count", 0)),
                fallback_reason=str(state.get("fallback_reason", "")) or None,
            )
        return update

    builder = StateGraph(AgentState, context_schema=RuntimeContext)
    builder.add_node("normalize", _wrap_node("normalize", normalize_input))
    builder.add_node("load_context", _wrap_node("load_context", load_context_node))
    builder.add_node("route_intent", _wrap_node("route_intent", route_intent))
    builder.add_node("agent", _wrap_node("agent", reasoning_node))
    builder.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    builder.add_node("collect_evidence", _wrap_node("collect_evidence", collect_tool_evidence))
    builder.add_node("draft", _wrap_node("draft", lambda state: {}))
    builder.add_node("verify", _wrap_node("verify", lambda state: verify_answer(state, model_gateway)))
    builder.add_node("repair", _wrap_node("repair", lambda state: repair_answer(state, model_gateway)))
    builder.add_node("fallback", _wrap_node("fallback", fallback_answer))
    builder.add_node("guarded", _wrap_node("guarded", fallback_answer))
    builder.add_node("finalize", _wrap_node("finalize", finalize_answer))
    builder.add_node("update_memory", _wrap_node("update_memory", update_memory_node))
    builder.add_node("persist", _wrap_node("persist", persist_node))

    builder.add_edge(START, "normalize")
    builder.add_conditional_edges(
        "normalize",
        lambda state: "finalize" if not state.get("question") else "load_context",
        {"finalize": "finalize", "load_context": "load_context"},
    )
    builder.add_edge("load_context", "route_intent")
    builder.add_conditional_edges(
        "route_intent",
        lambda state: "guarded" if state.get("intent") == "off_course" else "agent",
        {"guarded": "guarded", "agent": "agent"},
    )
    builder.add_conditional_edges(
        "agent",
        lambda state: reasoning_route(state, max_tool_steps=max_tool_steps),
        {"tools": "tools", "draft": "draft", "fallback": "fallback"},
    )
    builder.add_edge("tools", "collect_evidence")
    builder.add_conditional_edges(
        "collect_evidence",
        lambda state: "fallback" if int(state.get("step_count", 0)) >= max_tool_steps else "agent",
        {"fallback": "fallback", "agent": "agent"},
    )
    builder.add_edge("draft", "verify")
    builder.add_conditional_edges(
        "verify",
        lambda state: verification_route(state, max_repairs=max_repairs),
        {"finalize": "finalize", "repair": "repair", "fallback": "fallback"},
    )
    builder.add_edge("repair", "verify")
    for terminal_node in ("guarded", "fallback", "finalize"):
        builder.add_edge(terminal_node, "update_memory")
    builder.add_edge("update_memory", "persist")
    builder.add_edge("persist", END)
    return builder.compile(checkpointer=checkpointer, name="ai_tutor_agent")

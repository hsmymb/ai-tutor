# LangGraph Teaching Agent Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the monolithic RAG answer path with a LangGraph-based teaching agent that has bounded ReAct tools, control-theory calculation, answer verification, three-level memory, checkpoint recovery, telemetry, channel compatibility, and verified removal of obsolete files.

**Architecture:** Keep FastAPI, WeChat, Mini Program, Vue, and the existing SQLite business data as external contracts while replacing the internal answer engine. A custom `StateGraph` owns routing, tool use, verification, repair, fallback, memory, and persistence; focused retrieval, persistence, and integration packages replace the current top-level modules in verified stages.

**Tech Stack:** Python 3.11, FastAPI, LangGraph, LangChain Core, langgraph-checkpoint-sqlite, aiosqlite, SymPy, SQLite, NumPy, httpx, unittest, Vue 3, TypeScript, Vite.

---

## Current Baseline

- Backend command: `conda run -n ass python -m unittest discover -s tests -v`
- Backend result on 2026-08-07: `Ran 56 tests ... OK`.
- Frontend command: `npm run build` in `frontend/`.
- Frontend result on 2026-08-07: fails at `src/views/ai-tutor/materials/index.vue(132,28)` because `UploadRawFile` is passed to `uploadMaterial(formData: FormData)`.
- Missing from `ass`: `langgraph`, `langchain_core`, `sympy`, `aiosqlite`.
- Present in `ass` but missing from `requirements.txt`: `python-dotenv`.
- The current worktree contains authoritative, uncommitted feature work. Every commit below stages exact paths only; never reset or checkout unrelated paths.

## Locked File Map

### New Agent Core

- `ai_tutor/agent/state.py`: serializable `AgentState`, `VerificationResult`, and runtime configuration.
- `ai_tutor/agent/graph.py`: StateGraph builder, ToolNode loop, conditional edges, and compilation.
- `ai_tutor/agent/service.py`: channel-neutral `AgentApplication` interface and `AnswerResult` conversion.
- `ai_tutor/agent/nodes/routing.py`: input normalization, course boundary, and topic routing.
- `ai_tutor/agent/nodes/reasoning.py`: model invocation, tool-loop budget, and draft extraction.
- `ai_tutor/agent/nodes/verification.py`: citation, formula, relevance, and repair decisions.
- `ai_tutor/agent/nodes/finalization.py`: fallback and final response creation.
- `ai_tutor/agent/nodes/memory.py`: context loading, summarization, entity extraction, and persistence.
- `ai_tutor/agent/tools/retrieval.py`: `course_retrieval` tool.
- `ai_tutor/agent/tools/control_math.py`: safe SymPy control-theory tool.
- `ai_tutor/agent/tools/memory.py`: `memory_recall` tool.

### Relocated and Split Infrastructure

- `ai_tutor/retrieval/models.py`: `TextChunk`, `RetrievedChunk`, and `ExtractedSection`.
- `ai_tutor/retrieval/embeddings.py`: DashScope and hashing embedding clients.
- `ai_tutor/retrieval/chunking.py`: normalization, chunking, and topic classification.
- `ai_tutor/retrieval/extractors.py`: PDF/PPTX extraction.
- `ai_tutor/retrieval/ingestion.py`: ingestion orchestration.
- `ai_tutor/retrieval/service.py`: stable search and supplement interface used by tools and admin routes.
- `ai_tutor/persistence/database.py`: SQLite connection factory and idempotent migrations.
- `ai_tutor/persistence/repositories.py`: material, chunk, question, feedback, memory, and run repositories.
- `ai_tutor/persistence/analytics.py`: dashboard and export queries.
- `ai_tutor/persistence/checkpoints.py`: AsyncSqliteSaver lifecycle.
- `ai_tutor/integrations/llm.py`: DeepSeek tool-calling gateway and deterministic local fallback.
- `ai_tutor/integrations/wechat.py`: existing WeChat protocol implementation.
- `ai_tutor/integrations/miniprogram.py`: existing Mini Program client.
- `ai_tutor/observability.py`: run/step timing and sanitized telemetry writes.

### API Split

- `ai_tutor/api/schemas.py`: HTTP Pydantic schemas.
- `ai_tutor/api/dependencies.py`: JWT, admin authentication, and rate limiting.
- `ai_tutor/api/routes/ask.py`: ask, history, feedback, user stats, and suggestions.
- `ai_tutor/api/routes/materials.py`: upload, list, chunks, and delete.
- `ai_tutor/api/routes/review.py`: unanswered, negative feedback, notes, supplement, and dismiss.
- `ai_tutor/api/routes/analytics.py`: dashboard and export routes.
- `ai_tutor/app.py`: app factory, middleware, lifespan, health, channel router registration.

## Task 1: Restore a Green Baseline and Formalize Dependencies

**Files:**
- Modify: `requirements.txt`
- Modify: `ai_tutor/__main__.py`
- Modify: `frontend/src/views/ai-tutor/materials/index.vue`
- Modify: `frontend/src/api/ai-tutor/index.ts`
- Test: `tests/test_api.py`
- Delete after verification: `.claude/settings.local.json`
- Delete after verification: `scripts/section4_draft.md`
- Delete generated paths: `.pytest_cache/`, `.playwright-mcp/`, root/`ai_tutor`/`tests` `__pycache__/`

- [ ] **Step 1: Align the frontend upload client with the backend's existing raw-body contract**

Keep `handleUpload` passing `options.file`, and change the API client to accept a `File` and send the headers already supported by `_handle_upload`:

```ts
export function uploadMaterial(file: File) {
  return request.post<IngestResult>({
    url: '/api/v1/materials',
    data: file,
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-Filename': encodeURIComponent(file.name),
      'X-Material-Name': encodeURIComponent(file.name.replace(/\.[^.]+$/, ''))
    }
  })
}
```

- [ ] **Step 2: Run the frontend build and verify the original type error is gone**

Run: `npm run build` from `frontend/`.

Expected: `vue-tsc --noEmit` succeeds and Vite produces `frontend/dist`; no `TS2345` at `materials/index.vue`.

- [ ] **Step 3: Add formal Python dependencies and remove the vendored dotenv path mutation**

Append these compatible major-version ranges to `requirements.txt`:

```text
langgraph>=1,<2
langgraph-checkpoint-sqlite>=3,<4
langchain-core>=1,<2
aiosqlite>=0.20,<1
sympy>=1.13,<2
python-dotenv>=1,<2
```

Replace the `.codex_deps` block in `ai_tutor/__main__.py` with:

```python
from dotenv import load_dotenv

load_dotenv()
```

- [ ] **Step 4: Install and import-check the new stack in `ass`**

Run: `conda run -n ass python -m pip install -r requirements.txt`.

Run:

```powershell
conda run -n ass python -c "import langgraph, langchain_core, sympy, aiosqlite, dotenv; print('agent-deps-ok')"
```

Expected: `agent-deps-ok`.

- [ ] **Step 5: Prove the explicit cleanup targets are outside the application dependency graph**

Run:

```powershell
rg -n "section4_draft|\.claude|\.playwright-mcp|\.codex_deps" ai_tutor tests frontend miniprogram README.md Dockerfile docker-compose.yml deploy scripts
```

Expected: only the temporary `.codex_deps` logic already removed from `__main__.py`, ignore rules, or the candidate files themselves; no runtime import or deployment reference.

- [ ] **Step 6: Remove only the approved first-wave paths**

Resolve each directory with `Resolve-Path` and confirm it is below the repository root. Then remove `.pytest_cache`, `.playwright-mcp`, and every `__pycache__` below the repository using native PowerShell `Remove-Item -LiteralPath`. Delete `.claude/settings.local.json` and `scripts/section4_draft.md` with `apply_patch`. Do not delete `.codex_deps` until Step 7 proves startup no longer uses it.

- [ ] **Step 7: Verify backend, frontend, and startup imports**

Run:

```powershell
conda run -n ass python -m unittest discover -s tests -v
conda run -n ass python -c "from ai_tutor.__main__ import main; from ai_tutor.app import app; print(app.title)"
```

Run `npm run build` in `frontend/`.

Expected: 56 backend tests pass, app title prints, and frontend build succeeds.

- [ ] **Step 8: Remove `.codex_deps` after import proof**

Resolve `.codex_deps` and the repository root, verify the former is a direct child of the latter, and delete only `.codex_deps`. Re-run the import command from Step 7.

- [ ] **Step 9: Commit the baseline**

```powershell
git add requirements.txt ai_tutor/__main__.py frontend/src/views/ai-tutor/materials/index.vue
git add -u -- .claude/settings.local.json scripts/section4_draft.md
git commit -m "build: establish LangGraph refactor baseline"
```

## Task 2: Relocate Existing Components Behind Stable Package Boundaries

**Files:**
- Create: `ai_tutor/retrieval/__init__.py`
- Create: `ai_tutor/persistence/__init__.py`
- Create: `ai_tutor/integrations/__init__.py`
- Move: `ai_tutor/chunking.py` → `ai_tutor/retrieval/chunking.py`
- Move: `ai_tutor/extractors.py` → `ai_tutor/retrieval/extractors.py`
- Move: `ai_tutor/ingestion.py` → `ai_tutor/retrieval/ingestion.py`
- Move: `ai_tutor/embeddings.py` → `ai_tutor/retrieval/embeddings.py`
- Move: `ai_tutor/wechat.py` → `ai_tutor/integrations/wechat.py`
- Move: `ai_tutor/wx_miniprogram.py` → `ai_tutor/integrations/miniprogram.py`
- Create: `ai_tutor/retrieval/models.py`
- Modify: imports in `ai_tutor/app.py`, `ai_tutor/llm.py`, `ai_tutor/rag.py`, `ai_tutor/storage.py`, tests

- [ ] **Step 1: Add import-boundary tests before moving files**

Create `tests/test_package_boundaries.py`:

```python
import unittest


class PackageBoundaryTests(unittest.TestCase):
    def test_retrieval_and_integration_public_imports(self):
        from ai_tutor.retrieval.chunking import classify_topic
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient
        from ai_tutor.integrations.wechat import verify_signature

        self.assertEqual(classify_topic("根轨迹怎么画"), "根轨迹")
        self.assertEqual(len(HashingEmbeddingClient(dimensions=8).embed("根轨迹")), 8)
        self.assertTrue(callable(verify_signature))
```

- [ ] **Step 2: Run the new test and verify missing packages fail**

Run: `conda run -n ass python -m unittest tests.test_package_boundaries -v`.

Expected: FAIL with `ModuleNotFoundError` for `ai_tutor.retrieval` or `ai_tutor.integrations`.

- [ ] **Step 3: Move files with `git mv` and update relative imports**

Use exact `git mv` commands for tracked files. `ai_tutor/wx_miniprogram.py` is currently untracked, so stage that exact file before moving it with `git mv`. Move `TextChunk`, `RetrievedChunk`, and `ExtractedSection` from `ai_tutor/models.py` into `ai_tutor/retrieval/models.py`; keep `AnswerResult` temporarily in `ai_tutor/models.py` until Task 10.

The retrieval package exports:

```python
from .embeddings import EmbeddingClient, HashingEmbeddingClient, default_embedding_client
from .models import ExtractedSection, RetrievedChunk, TextChunk

__all__ = [
    "EmbeddingClient",
    "HashingEmbeddingClient",
    "default_embedding_client",
    "ExtractedSection",
    "RetrievedChunk",
    "TextChunk",
]
```

- [ ] **Step 4: Update every import and verify no old import remains**

Run:

```powershell
rg -n "from ai_tutor\.(chunking|embeddings|extractors|ingestion|wechat|wx_miniprogram)|from \.(chunking|embeddings|extractors|ingestion|wechat|wx_miniprogram)" ai_tutor tests
```

Expected: no matches.

- [ ] **Step 5: Run the full backend suite**

Run: `conda run -n ass python -m unittest discover -s tests -v`.

Expected: 57 tests pass.

- [ ] **Step 6: Commit the package relocation**

Stage only `ai_tutor/retrieval`, `ai_tutor/integrations`, updated imports, and `tests/test_package_boundaries.py`.

Commit: `refactor: establish retrieval and integration packages`.

## Task 3: Introduce Persistence Migrations and Sanitized Telemetry

**Files:**
- Create: `ai_tutor/persistence/database.py`
- Move: `ai_tutor/storage.py` → `ai_tutor/persistence/repositories.py`
- Create: `ai_tutor/storage.py` compatibility import module
- Create: `ai_tutor/observability.py`
- Test: `tests/test_agent_persistence.py`

- [ ] **Step 1: Write failing migration and telemetry tests**

Create tests that initialize a temporary database and assert all new tables exist:

```python
class AgentPersistenceTests(unittest.TestCase):
    def test_initialize_creates_agent_tables(self):
        store = self.make_store()
        store.initialize()
        with store._connection() as conn:
            names = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        self.assertTrue({
            "agent_runs", "agent_steps", "conversation_summaries", "conversation_entities"
        }.issubset(names))

    def test_telemetry_never_persists_raw_user_id(self):
        store = self.make_store()
        store.initialize()
        recorder = TelemetryRecorder(store)
        recorder.start_run(
            run_id="run-1", user_id="openid-secret", thread_id="thread-1", channel="api"
        )
        self.assertNotIn("openid-secret", str(store.get_agent_run("run-1")))
```

- [ ] **Step 2: Run the test and verify missing schema/API failures**

Run: `conda run -n ass python -m unittest tests.test_agent_persistence -v`.

Expected: FAIL because the tables and telemetry methods do not exist.

- [ ] **Step 3: Move the current store and preserve its import contract**

Move the complete current implementation to `ai_tutor/persistence/repositories.py` without dropping any method. Create this temporary compatibility module:

```python
from .persistence.repositories import SQLiteStore, user_hash

__all__ = ["SQLiteStore", "user_hash"]
```

Keep all current imports working while new modules import the persistence path directly.

- [ ] **Step 4: Add idempotent migrations**

Put the connection factory and migration list in `persistence/database.py`. Add this complete schema through `executescript`:

```sql
CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL UNIQUE,
    thread_id_hash TEXT NOT NULL,
    user_id_hash TEXT NOT NULL,
    channel TEXT NOT NULL,
    status TEXT NOT NULL,
    path TEXT NOT NULL DEFAULT '[]',
    confidence TEXT,
    answered_from_materials INTEGER,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    model_tokens INTEGER NOT NULL DEFAULT 0,
    duration_ms REAL,
    fallback_reason TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    node TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    status TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    input_summary TEXT NOT NULL,
    output_summary TEXT NOT NULL,
    error_type TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES agent_runs(run_id)
);
CREATE TABLE IF NOT EXISTS conversation_summaries (
    thread_id_hash TEXT PRIMARY KEY,
    summary TEXT NOT NULL,
    through_message_count INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id_hash TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    value_json TEXT NOT NULL,
    importance REAL NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id_hash, entity_key)
);
CREATE INDEX IF NOT EXISTS idx_agent_steps_run ON agent_steps(run_id);
CREATE INDEX IF NOT EXISTS idx_entities_user ON conversation_entities(user_id_hash);
```

- [ ] **Step 5: Implement telemetry with bounded summaries**

`TelemetryRecorder` hashes both identity fields with the existing SHA-256 function, truncates input/output summaries to 500 characters, replaces token-like values matching `Bearer`, `sk-`, and JWT-shaped strings with `[REDACTED]`, and exposes `start_run`, `record_step`, and `finish_run`.

- [ ] **Step 6: Run persistence tests twice to prove migration idempotency**

Run the test module twice against fresh temporary databases.

Expected: all tests pass both times and no `table already exists` error appears.

- [ ] **Step 7: Run all backend tests and commit**

Expected: previous tests plus persistence tests pass.

Commit: `feat: add agent persistence and telemetry schema`.

## Task 4: Define Serializable Agent State and Checkpoint Lifecycle

**Files:**
- Create: `ai_tutor/agent/__init__.py`
- Create: `ai_tutor/agent/state.py`
- Create: `ai_tutor/persistence/checkpoints.py`
- Modify: `ai_tutor/config.py`
- Test: `tests/test_agent_state.py`

- [ ] **Step 1: Write state serialization and budget tests**

```python
class AgentStateTests(unittest.TestCase):
    def test_initial_state_is_json_serializable(self):
        state = initial_state("根轨迹是什么？", channel="api", request_id="r1")
        json.dumps(state, ensure_ascii=False)
        self.assertEqual(state["step_count"], 0)
        self.assertEqual(state["retry_count"], 0)

    def test_tool_budget_stops_at_six(self):
        self.assertTrue(tool_budget_available({"step_count": 5}, max_tool_steps=6))
        self.assertFalse(tool_budget_available({"step_count": 6}, max_tool_steps=6))
```

- [ ] **Step 2: Verify the tests fail before state implementation**

Run: `conda run -n ass python -m unittest tests.test_agent_state -v`.

Expected: missing `ai_tutor.agent.state` symbols.

- [ ] **Step 3: Implement exact state contracts**

Use `MessagesState` plus these explicit fields:

```python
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
```

Define frozen `RuntimeContext` with `user_id_hash`, `thread_id`, `channel`, `max_tool_steps=6`, `max_repairs=1`, and injected service fields excluded from checkpoint state.

- [ ] **Step 4: Add configuration fields**

Add settings and environment parsing for checkpoint path, max tool steps, max repairs, recent turns, graph timeout, memory decay rate, and memory retention. Defaults: `data/langgraph_checkpoints.db`, `6`, `1`, `8`, `45.0` seconds, `0.05`, and `180` days.

- [ ] **Step 5: Implement `CheckpointManager`**

Wrap `AsyncSqliteSaver.from_conn_string()` in an async context manager owned by FastAPI lifespan. Expose the live saver through a read-only property and raise `RuntimeError("checkpoint manager is not started")` when accessed outside lifespan.

- [ ] **Step 6: Verify state and checkpoint tests, then commit**

Commit: `feat: define agent state and checkpoint lifecycle`.

## Task 5: Wrap Existing Vector Search as a Course Retrieval Tool

**Files:**
- Create: `ai_tutor/retrieval/service.py`
- Create: `ai_tutor/agent/tools/__init__.py`
- Create: `ai_tutor/agent/tools/retrieval.py`
- Modify: `ai_tutor/retrieval/ingestion.py`
- Test: `tests/test_agent_tools.py`

- [ ] **Step 1: Write retrieval tool tests**

Seed one root-locus chunk and assert:

```python
payload = json.loads(course_retrieval.invoke({"query": "根轨迹是什么", "topic": "根轨迹", "limit": 5}))
self.assertEqual(payload["kind"], "retrieval")
self.assertEqual(payload["items"][0]["source_file"], "lecture.pptx")
self.assertIn("chunk_id", payload["items"][0])
self.assertLessEqual(len(payload["items"]), 5)
```

Also assert an empty database returns `{"kind":"retrieval","items":[]}` without raising.

- [ ] **Step 2: Verify failure before implementation**

Expected: missing `RetrievalService` and `course_retrieval`.

- [ ] **Step 3: Implement `RetrievalService`**

Expose `search(query, topic, limit)`, `ingest(path, name)`, and `add_teacher_supplement(...)`. `search` embeds the query, delegates to the repository's current cosine search, applies the configured threshold, and converts results to dictionaries containing only IDs, source metadata, topic, score, and a 1,200-character maximum text excerpt.

- [ ] **Step 4: Build the LangChain tool as a closure**

```python
def build_course_retrieval_tool(service: RetrievalService):
    @tool("course_retrieval")
    def course_retrieval(query: str, topic: str = "其他", limit: int = 5) -> str:
        """Retrieve grounded excerpts from uploaded Automatic Control course materials."""
        items = service.search(query=query, topic=topic, limit=max(1, min(limit, 8)))
        return json.dumps({"kind": "retrieval", "items": items}, ensure_ascii=False)

    return course_retrieval
```

- [ ] **Step 5: Run tool, ingestion, and core tests**

Expected: retrieval tool tests and existing ingestion/RAG tests pass.

- [ ] **Step 6: Commit**

Commit: `feat: expose course retrieval as an agent tool`.

## Task 6: Implement the Safe SymPy Control-Theory Tool

**Files:**
- Create: `ai_tutor/agent/tools/control_math.py`
- Test: `tests/test_control_math.py`

- [ ] **Step 1: Write golden tests for every supported operation**

Cover:

```python
self.assertEqual(run_control_math("simplify_transfer", {"numerator": [1], "denominator": [1, 3, 2]})["denominator"], [1, 3, 2])
self.assertEqual(run_control_math("poles_zeros", {"numerator": [1], "denominator": [1, 3, 2]})["poles"], ["-2", "-1"])
self.assertEqual(run_control_math("routh", {"coefficients": [1, 3, 2]})["sign_changes"], 0)
self.assertEqual(run_control_math("solve", {"expression": "s**2 + 3*s + 2", "symbol": "s"})["solutions"], ["-2", "-1"])
```

Add rejection tests for unknown operation, unknown symbols, matrices larger than the configured limits, file-like strings, `__import__`, attributes, and malformed coefficients.

- [ ] **Step 2: Verify the tests fail**

Expected: missing `run_control_math`.

- [ ] **Step 3: Implement a strict expression parser**

Use `sympy.parsing.sympy_parser.parse_expr` with an empty global dictionary and a local dictionary containing only declared symbols plus `Integer`, `Rational`, and approved functions. Reject `.` characters, double underscores, brackets outside JSON coefficient arrays, and identifiers outside the allowlist before parsing.

- [ ] **Step 4: Implement the five operations**

Each operation returns a JSON-serializable dictionary with `kind="calculation"`, `operation`, normalized input, `steps`, `result`, `latex`, and `warnings`. Routh handling includes zero leading elements through a positive epsilon symbol and detects an all-zero row using the auxiliary polynomial rule.

- [ ] **Step 5: Wrap it as `control_math`**

```python
@tool("control_math")
def control_math(operation: str, arguments: dict[str, Any]) -> str:
    """Run a whitelisted symbolic or control-theory calculation with verifiable steps."""
    return json.dumps(run_control_math(operation, arguments), ensure_ascii=False)
```

- [ ] **Step 6: Run golden, malformed-input, and existing LaTeX tests**

Expected: all control-math and `tests/test_latex.py` tests pass.

- [ ] **Step 7: Commit**

Commit: `feat: add safe SymPy control calculations`.

## Task 7: Implement Conversation Summary and Decaying Entity Memory

**Files:**
- Create: `ai_tutor/agent/tools/memory.py`
- Create: `ai_tutor/agent/nodes/memory.py`
- Modify: `ai_tutor/persistence/repositories.py`
- Test: `tests/test_agent_memory.py`

- [ ] **Step 1: Write memory behavior tests with a fixed clock**

Test recent-window retention at exactly eight turns, summary triggering on the ninth, entity correction overwriting the old transfer function, and decay ordering:

```python
old = memory_score(similarity=0.9, importance=1.0, age_days=30, decay_rate=0.05)
fresh = memory_score(similarity=0.8, importance=1.0, age_days=1, decay_rate=0.05)
self.assertGreater(fresh, old)
```

Assert raw `openid-secret` never appears in summary/entity rows.

- [ ] **Step 2: Verify failures before implementation**

Expected: missing summary/entity repository methods and memory functions.

- [ ] **Step 3: Implement repository methods**

Add `get_summary`, `upsert_summary`, `upsert_entity`, `list_entities`, and `prune_entities`. Entity upsert keys by `(user_id_hash, entity_key)`, preserves `first_seen_at`, replaces corrected `value_json`, and updates `last_seen_at`.

- [ ] **Step 4: Implement deterministic memory policy**

Keep the latest 16 individual messages (eight user/assistant turns). When exceeded, summarize the earlier messages using the model gateway; local mode uses a deterministic bullet summary of topic, named systems, parameters, conclusions, and unresolved questions. Never include chain-of-thought or tool payloads.

- [ ] **Step 5: Implement entity scoring and recall tool**

```python
def memory_score(*, similarity: float, importance: float, age_days: float, decay_rate: float) -> float:
    return similarity * importance * math.exp(-decay_rate * max(0.0, age_days))
```

`memory_recall` returns at most five entities sorted by score and a current thread summary.

- [ ] **Step 6: Run memory and privacy tests, then commit**

Commit: `feat: add summarized and decaying conversation memory`.

## Task 8: Replace the LLM Client with a Tool-Calling Model Gateway

**Files:**
- Move/Rewrite: `ai_tutor/llm.py` → `ai_tutor/integrations/llm.py`
- Test: `tests/test_model_gateway.py`

- [ ] **Step 1: Write gateway contract tests**

Use `httpx.MockTransport` to verify DeepSeek payloads contain `messages`, `tools`, `tool_choice="auto"`, `temperature=0.2`, and the configured model. Test conversion of an OpenAI-compatible `tool_calls` response into `AIMessage(tool_calls=[...])`. Test 503 retry exhaustion switching to `DeterministicModelGateway`.

- [ ] **Step 2: Verify the tests fail against the old text-only client**

Expected: missing `ModelGateway.invoke` and tool-call conversion.

- [ ] **Step 3: Implement the gateway protocol**

```python
class ModelGateway(Protocol):
    def invoke(self, messages: list[BaseMessage], tools: list[BaseTool]) -> AIMessage: ...

    def summarize(self, messages: list[BaseMessage]) -> str: ...

    def verify(self, question: str, answer: str, evidence: dict[str, Any]) -> dict[str, Any]: ...
```

Serialize each `BaseTool` from `name`, `description`, and `args_schema.model_json_schema()`. Convert response content and tool calls to `AIMessage` and place prompt/completion/total token counts in `response_metadata`.

- [ ] **Step 4: Implement deterministic fallback decisions**

The local gateway requests `course_retrieval` first for course questions without evidence, requests `control_math` for supported explicit calculations, and otherwise emits an answer based only on evidence or a low-confidence study direction. It never produces fake tool IDs, file names, or page locations.

- [ ] **Step 5: Run gateway tests and commit**

Commit: `refactor: replace text client with tool-calling model gateway`.

## Task 9: Implement Routing, Reasoning, and Tool Evidence Collection Nodes

**Files:**
- Create: `ai_tutor/agent/nodes/__init__.py`
- Create: `ai_tutor/agent/nodes/routing.py`
- Create: `ai_tutor/agent/nodes/reasoning.py`
- Test: `tests/test_agent_nodes.py`

- [ ] **Step 1: Write node tests**

Test whitespace input, off-course cafeteria question, root-locus routing, state-space routing, tool step increment, tool budget exhaustion, and parsing retrieval/calculation/memory JSON from `ToolMessage` objects.

- [ ] **Step 2: Verify failures before implementation**

Expected: missing node modules.

- [ ] **Step 3: Implement normalization and routing**

`normalize_input` trims the question and adds one `HumanMessage`. Empty input creates the existing helpful prompt. `route_intent` returns `intent="course"` only when the keyword classifier or model boundary classifier identifies Automatic Control content; otherwise it returns `intent="off_course"`.

- [ ] **Step 4: Implement reasoning node**

Build a system message containing the teaching rules, current summary, recalled memories, evidence policy, remaining tool steps, and source constraints. Invoke the gateway with exactly the three tools. Append its `AIMessage`; do not expose model reasoning text as a separate state field.

- [ ] **Step 5: Implement evidence collection**

Parse only ToolMessages whose `name` is one of `course_retrieval`, `control_math`, or `memory_recall`. Invalid JSON appends a structured `tool_output_invalid` error. Valid payloads update the corresponding evidence list and increment `step_count` once per tool call.

- [ ] **Step 6: Run node tests and commit**

Commit: `feat: add agent routing and bounded reasoning nodes`.

## Task 10: Implement Answer Verification, Repair, Fallback, and Result Contract

**Files:**
- Create: `ai_tutor/agent/nodes/verification.py`
- Create: `ai_tutor/agent/nodes/finalization.py`
- Create: `ai_tutor/agent/result.py`
- Modify: `ai_tutor/models.py`
- Test: `tests/test_agent_verification.py`

- [ ] **Step 1: Write verification tests**

Cover valid citations, invented source rejection, formula-result mismatch, off-course content, one repair, second failure fallback, and no-material low-confidence metadata.

- [ ] **Step 2: Verify failures before implementation**

Expected: missing verification/finalization modules.

- [ ] **Step 3: Implement deterministic checks**

Citation validation extracts every source label from the draft and ensures it maps to a current retrieved `chunk_id`. Formula validation re-runs the stored operation/arguments and compares normalized results. Relevance requires a course topic or an explicit off-course guarded response.

- [ ] **Step 4: Implement repair and fallback**

`repair_answer` increments `retry_count` and asks the gateway to correct only the listed verification issues. `fallback_answer` uses available excerpts/calculations; without excerpts it emits a general-knowledge answer or deterministic study direction with `confidence="low"`, `sources=[]`, and `answered_from_materials=False`.

- [ ] **Step 5: Move `AnswerResult` to `agent/result.py`**

Keep `as_dict()` keys exactly compatible: `answer`, `topic`, `confidence`, `answered_from_materials`, `sources`, `question_id`, and optional `similar_questions`. Add optional `thread_id` and `run_id` keys only when populated.

- [ ] **Step 6: Run verification and existing API contract tests, then commit**

Commit: `feat: verify and finalize grounded agent answers`.

## Task 11: Compile the LangGraph and Expose `AgentApplication`

**Files:**
- Create: `ai_tutor/agent/graph.py`
- Create: `ai_tutor/agent/service.py`
- Test: `tests/test_agent_graph.py`

- [ ] **Step 1: Write complete graph-path tests with scripted model responses**

Cover: retrieval → answer → pass; retrieval → math → answer; off-course → guarded response; verification → repair → pass; verification → repair → fallback; six-tool budget exhaustion; checkpoint resume with the same thread ID.

- [ ] **Step 2: Verify failures before graph construction**

Expected: missing `build_agent_graph` and `AgentApplication`.

- [ ] **Step 3: Build the graph with explicit conditional edges**

```python
builder = StateGraph(AgentState, context_schema=RuntimeContext)
builder.add_node("normalize", normalize_input)
builder.add_node("load_context", load_context)
builder.add_node("route_intent", route_intent)
builder.add_node("agent", reasoning_node)
builder.add_node("tools", ToolNode(tools, handle_tool_errors=True))
builder.add_node("collect_evidence", collect_tool_evidence)
builder.add_node("draft", draft_answer)
builder.add_node("verify", verify_answer)
builder.add_node("repair", repair_answer)
builder.add_node("fallback", fallback_answer)
builder.add_node("guarded", guarded_response)
builder.add_node("finalize", finalize_answer)
builder.add_node("update_memory", update_memory)
builder.add_node("persist", persist_log)
builder.add_edge(START, "normalize")
builder.add_edge("normalize", "load_context")
builder.add_edge("load_context", "route_intent")
```

Add named routing functions for every remaining branch and assert during tests that every terminal route reaches `END`.

- [ ] **Step 4: Implement `AgentApplication.answer`**

Accept `question`, `user_id`, `thread_id`, and `channel`; hash the user ID before RuntimeContext creation; invoke the graph with `configurable.thread_id`; convert final state to `AnswerResult`; and enforce the configured total timeout with `asyncio.timeout`.

- [ ] **Step 5: Implement final question persistence**

`persist_log` writes the finalized answer, topic, confidence, material flag, validated sources, and question embedding through `TutorRepository.log_question`. It then calls `similar_questions` with the same embedding, excludes the new question ID, and places the three results into final state. If question logging fails, append `question_log_failed` to state errors, finish the telemetry run with infrastructure failure metadata, and preserve the already generated student answer.

- [ ] **Step 6: Add telemetry around every node**

Wrap nodes with a decorator that records sanitized start/end/failure data and appends node names to the run path. Do not wrap ToolNode internals twice; tool status is recorded during evidence collection.

- [ ] **Step 7: Run graph, persistence, memory, and privacy tests**

Expected: all graph paths pass and no raw OpenID is present in checkpoint-inspected business metadata or telemetry rows.

- [ ] **Step 8: Commit**

Commit: `feat: compile the LangGraph teaching agent`.

## Task 12: Cut `/api/v1/ask` and Student APIs Over to the New Agent

**Files:**
- Create: `ai_tutor/api/__init__.py`
- Create: `ai_tutor/api/schemas.py`
- Create: `ai_tutor/api/dependencies.py`
- Create: `ai_tutor/api/routes/__init__.py`
- Create: `ai_tutor/api/routes/ask.py`
- Modify: `ai_tutor/app.py`
- Modify: `tests/test_api.py`
- Create: `tests/test_api_contract.py`

- [ ] **Step 1: Freeze the ask response contract**

Add a test that compares the exact required key set, verifies the `{code,msg,data}` wrapper, and tests optional `thread_id` without requiring old clients to send it.

- [ ] **Step 2: Write dependency-injected app tests**

Provide `agent_application=FakeAgentApplication(...)` to `create_app` and assert `/api/v1/ask` passes JWT subject, thread ID, and channel correctly. Assert anonymous requests remain supported and rate limited.

- [ ] **Step 3: Implement API schemas and dependencies**

Move `AskRequest`, `LoginRequest`, JWT helpers, Basic Auth, Bearer Auth, and SQLite-backed rate limiting into the declared files without changing behavior. Add `thread_id: str | None = None` to `AskRequest`.

- [ ] **Step 4: Implement the ask router**

Use `await agent_application.answer(...)` directly; remove `run_in_executor` from the ask path because the graph and gateway expose async interfaces. Keep history, feedback, stats, streak, and suggestions in the same router using injected repositories.

- [ ] **Step 5: Shrink `app.py` and run API tests**

At this stage `app.py` still registers management and WeChat routes, but no longer imports or constructs `RagService`. Start `CheckpointManager` in FastAPI lifespan, compile the graph with its live saver, and close the manager after the executor/channel resources. Run all API tests and assert `rg -n "RagService" ai_tutor/app.py` returns no match.

- [ ] **Step 6: Commit**

Commit: `refactor: route student questions through AgentApplication`.

## Task 13: Integrate WeChat Timeout/Resume and Mini Program Threads

**Files:**
- Modify: `ai_tutor/integrations/wechat.py`
- Modify: `ai_tutor/app.py`
- Modify: `miniprogram/api/index.js`
- Modify: `miniprogram/pages/index/index.vue`
- Test: `tests/test_wechat_agent.py`
- Test: `tests/test_api.py`

- [ ] **Step 1: Write timeout and callback-failure tests**

Use a fake agent future that completes after the sync window and assert the immediate XML says “稍后发送「继续」”, the finished answer is cached, and “继续” retrieves it. Add a fake that raises and assert no done-callback exception escapes; pending answer becomes a friendly failure message.

- [ ] **Step 2: Verify tests fail against the current `RagService` callback**

Expected: callback path does not accept the new application and failure callback is not handled.

- [ ] **Step 3: Replace the callback execution path**

Schedule `AgentApplication.answer(question, user_id=from_user, thread_id=f"wechat:{hash}", channel="wechat")` on the application event loop. Wait only `wechat_sync_timeout_seconds`; leave the graph/checkpoint running after timeout. The completion callback handles success and exception explicitly before writing pending data.

- [ ] **Step 4: Add stable Mini Program thread IDs**

Store a generated `thread_id` in Uni storage for the active conversation and send it with ask requests. Preserve old behavior when no stored thread exists.

- [ ] **Step 5: Run WeChat crypto, API, and graph resume tests**

Expected: all existing crypto tests and new timeout/resume tests pass.

- [ ] **Step 6: Commit**

Commit: `feat: connect channels to checkpointed agent threads`.

## Task 14: Split Persistence, Analytics, Materials, and Review Routes

**Files:**
- Modify: `ai_tutor/persistence/repositories.py`
- Delete after import migration: `ai_tutor/storage.py` compatibility import module
- Create: `ai_tutor/persistence/analytics.py`
- Create: `ai_tutor/api/routes/materials.py`
- Create: `ai_tutor/api/routes/review.py`
- Create: `ai_tutor/api/routes/analytics.py`
- Modify: `ai_tutor/app.py`
- Modify: tests importing `SQLiteStore`
- Test: `tests/test_storage.py`
- Test: `tests/test_api_contract.py`

- [ ] **Step 1: Add repository-interface tests**

Test `TutorRepository` material, chunk, question, feedback, pending answer, memory, and telemetry methods. Test `AnalyticsRepository` stats, trends, coverage, student overview, warnings, exports, and reports against the same temporary database factory.

- [ ] **Step 2: Rename the repository and split analytics methods**

Rename `SQLiteStore` in `persistence/repositories.py` to `TutorRepository`. During the import migration, make the compatibility module export `SQLiteStore = TutorRepository`. Move analytics-only query methods into `AnalyticsRepository`, which receives the same `Database` instance.

- [ ] **Step 3: Move materials/review/analytics route bodies unchanged behind routers**

Each router receives repositories and services through dependencies. Preserve paths, auth requirements, CSV headers, response wrappers, upload size checks, path traversal checks, and teacher supplement behavior.

- [ ] **Step 4: Remove the compatibility alias after import scan**

Run `rg -n "SQLiteStore|ai_tutor\.storage|from \.storage" ai_tutor tests`. Update every match, then delete the `ai_tutor/storage.py` compatibility module. The persistence implementation remains at `ai_tutor/persistence/repositories.py`.

- [ ] **Step 5: Verify `app.py` is an assembly module**

Target: fewer than 300 lines, with no SQL statements, CSV loops, prompt text, or RAG decisions. Test all dashboard, review, materials, export, and admin endpoints.

- [ ] **Step 6: Commit**

Commit: `refactor: split persistence and API route modules`.

## Task 15: Remove Replaced Core Files and Legacy Admin UI

**Files:**
- Delete after import proof: `ai_tutor/rag.py`
- Delete after model migration: `ai_tutor/models.py`
- Delete after Vue validation: `ai_tutor/templates/admin.html`
- Delete after Vue validation: `ai_tutor/static/admin.css`
- Modify: `ai_tutor/app.py`
- Modify: `deploy/nginx.conf.example`
- Test: `tests/test_api_contract.py`

- [ ] **Step 1: Add an `/admin` redirect contract test**

Assert `GET /admin` returns 302/307 to the configured Vue admin URL and no longer challenges with Basic Auth. Keep all `/api/v1/*` admin APIs JWT-protected.

- [ ] **Step 2: Update Nginx and the redirect target**

Serve the Vue build at `/` and proxy `/api/` plus `/wechat/` to FastAPI. Configure `/admin` to redirect to `/ai-tutor/qa` without creating a loop in development or production.

- [ ] **Step 3: Prove old core paths have no imports**

Run:

```powershell
rg -n "ai_tutor\.(rag|llm|models)|from \.(rag|llm|models)|templates/admin\.html|static/admin\.css" ai_tutor tests frontend miniprogram deploy Dockerfile docker-compose.yml README.md
```

Expected: only deletion-plan documentation; no runtime references.

- [ ] **Step 4: Delete the five replaced paths with `apply_patch`**

Delete only after Step 3 passes. Run the complete backend suite and frontend build immediately afterward.

- [ ] **Step 5: Commit**

Commit: `refactor: retire legacy RAG core and admin page`.

## Task 16: Audit and Remove Unused Frontend Template Assets

**Files:**
- Modify/Delete only files proven unused under `frontend/`
- Delete after cleanup: `frontend/scripts/clean-dev.ts`
- Modify: `frontend/package.json` only when a dependency has no source import
- Test: frontend TypeScript and Vite production build

- [ ] **Step 1: Generate an explicit candidate inventory**

Start with template README/CHANGELOG, `src/mock/temp`, `src/mock/upgrade`, unused demo components, and unused cover/3D/safeguard images. For every candidate, search exact aliases, relative paths, dynamic route component names, `import.meta.glob`, auto-component naming, Vite configuration, and SCSS URLs.

- [ ] **Step 2: Record keep/delete evidence**

Create `docs/cleanup/frontend-unused-files.md` with one row per candidate: path, evidence command, result, action. A path can be marked delete only when no static, dynamic, configuration, CSS, documentation, or build reference remains.

- [ ] **Step 3: Delete one coherent candidate group at a time**

Use `apply_patch` for tracked text files and exact `Remove-Item -LiteralPath` for approved binary asset paths after resolving them below `frontend/`. Do not run `frontend/scripts/clean-dev.ts` because it mechanically rewrites routing and language files.

- [ ] **Step 4: Build after every group**

Run `npm run build` after template docs, mock data, components, images, and dependency pruning separately. If a group fails, restore only that group from the commit before it and reclassify the referenced files as keep.

- [ ] **Step 5: Delete the cleanup script and commit the evidence**

Once all chosen groups build successfully, delete `frontend/scripts/clean-dev.ts`, run one final build, and commit the deletions plus `docs/cleanup/frontend-unused-files.md`.

Commit: `chore: remove verified unused frontend template files`.

## Task 17: Full Completion Audit, Documentation, and GOAL Evidence

**Files:**
- Modify: `README.md`
- Modify: `.env.example`
- Modify: `GOAL.md`
- Modify: `docs/superpowers/specs/2026-08-07-langgraph-agent-core-design.md` only if the implemented public contract differs with user approval
- Create: `docs/langgraph-operations.md`
- Test: all backend, frontend, API, WeChat, privacy, and startup checks

- [ ] **Step 1: Document operation and rollback**

Document graph nodes, tool budgets, environment variables, checkpoint database, telemetry tables, memory retention, local mode, admin redirect, upgrade steps, and rollback to the pre-M5 application commit without reverting business data.

- [ ] **Step 2: Run the authoritative backend suite**

Run: `conda run -n ass python -m unittest discover -s tests -v`.

Expected: all legacy and new tests pass with zero errors and failures.

- [ ] **Step 3: Run frontend and Mini Program builds**

Run `npm run build` in `frontend/`. In `miniprogram/`, run `npm install` followed by `npm run build:mp-weixin` because the Mini Program currently has no lockfile.

Expected: both production builds exit 0.

- [ ] **Step 4: Run local-mode API and channel smoke checks**

Start `conda run -n ass python -m ai_tutor` without DeepSeek/DashScope keys and verify `/health`, `/health/ready`, `/admin`, `/api/v1/ask`, materials upload, WeChat signature callback, encrypted callback, timeout/pending answer, and Mini Program JWT/history flows.

- [ ] **Step 5: Audit privacy and stale references**

Search exported CSV, structured logs, `agent_runs`, `agent_steps`, summaries, entities, checkpoints, and test fixtures for a seeded raw OpenID. Assert it appears only in the inbound request fixture and never in persisted/returned analytics artifacts.

Run a full repository search for deleted module paths, deleted frontend paths, `.codex_deps`, legacy admin template names, and `RagService`. Expected: documentation history only.

- [ ] **Step 6: Update GOAL.md with evidence, not assertions**

For each M0–M7 checkbox, link or quote the exact test/build/smoke output or commit proving completion. Leave any item unchecked when evidence is absent.

- [ ] **Step 7: Commit the release audit**

```powershell
git add README.md .env.example GOAL.md docs/langgraph-operations.md
git commit -m "docs: complete LangGraph agent migration audit"
```

## Plan Completion Criteria

The plan is complete only when every Task 1–17 checkbox is satisfied and the following current-state evidence agrees:

1. `ai_tutor/app.py` constructs and routes through `AgentApplication`, not `RagService`.
2. The compiled StateGraph has bounded tool and repair loops and persists checkpoints by thread.
3. Retrieval, control math, and memory tools have passing unit and graph-path tests.
4. No-material answers are low-confidence general-knowledge answers with empty sources and no invented citations.
5. Recent messages, summaries, and decaying entity memory work across turns and threads.
6. Run/step telemetry exists and contains no raw OpenID, JWT, or API key.
7. Existing API, WeChat AES/XML, Mini Program JWT/history, materials, review, analytics, and exports remain compatible.
8. Old core, vendored dependencies, legacy admin UI, generated artifacts, and evidence-backed unused frontend files are absent.
9. Backend tests, frontend build, Mini Program build, local-mode smoke checks, and privacy/stale-reference audits all pass.
10. `GOAL.md` contains proof for M0–M7 rather than unchecked or unsupported completion claims.

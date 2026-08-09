# Security Boundary Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish fail-closed identity, channel, and LangGraph session boundaries without changing the public teaching-assistant response contracts or the local no-key demo mode.

**Architecture:** Introduce purpose-separated HMAC/JWT primitives, typed principals, role-specific FastAPI dependencies, signed anonymous sessions, atomic dual-bucket rate limiting, authenticated/replay-safe WeChat dispatch, and HMAC-derived internal LangGraph thread IDs. Public thread IDs and response payloads remain compatible; SQLite schemas remain unchanged, while security-sensitive keys and error surfaces change at their existing boundaries.

**Tech Stack:** Python 3.11, FastAPI, python-jose, SQLite, LangGraph, cryptography, unittest, Starlette TestClient, Vue 3, TypeScript, Vite, UniApp.

---

## Approved Scope and Baseline

- Authoritative design: `docs/superpowers/specs/2026-08-09-security-boundary-hardening-design.md`.
- Dedicated worktree: `.worktrees/langgraph-agent-core`, branch `codex/langgraph-agent-core`.
- Fresh backend baseline on 2026-08-09: `conda run -n ass python -m unittest discover -s tests -v` ran 97 tests and returned `OK`.
- Preserve the no-`DEEPSEEK_API_KEY` / no-`DASHSCOPE_API_KEY` deterministic local mode.
- Preserve current JSON/XML fields, `/admin` redirect behavior, and externally visible `AnswerResult.thread_id`.
- Do not add OAuth, Redis, a new database, Docker/CI repairs, semantic citation evaluation, or distributed same-thread locking in this milestone.
- Do not migrate insecure legacy checkpoint rows into the new namespace; leave them dormant and document the rollback implications.

## Locked File Map

### New focused modules

- `ai_tutor/security.py`: versioned purpose-key derivation and internal LangGraph thread HMAC.
- `ai_tutor/redaction.py`: shared secret/JWT redaction for telemetry, logs, and persisted node errors.
- `tests/__init__.py`: make local security support imports deterministic for direct targeted `unittest` commands.
- `tests/security_support.py`: reusable temporary app, token, fake-agent, signature, and database inspection helpers.
- `tests/test_security_primitives.py`: token-purpose and HMAC fixed-vector tests.
- `tests/test_auth_boundaries.py`: role matrix, management-route denial, and feedback ownership tests.
- `tests/test_anonymous_ask.py`: anonymous-cookie, invalid-Bearer, source identity, and dual-limit tests.
- `tests/test_thread_namespace.py`: public/internal thread separation and cross-user isolation tests.
- `tests/test_wechat_security.py`: POST signature, freshness, size, AES, replay, and no-side-effect tests.
- `tests/test_error_handling.py`: generic 500, request-ID, log redaction, and persisted-error tests.
- `docs/security-boundary-operations.md`: rollout, monitoring, backup, and safe rollback runbook.

### Existing modules with one responsibility retained

- `ai_tutor/api/dependencies.py`: access/anonymous JWT issue and verification only.
- `ai_tutor/api/auth.py`: typed `Principal` and FastAPI identity/authorization dependencies.
- `ai_tutor/api/rate_limit.py`: atomic multi-key limiter and trusted client-source resolution.
- `ai_tutor/api/routes/ask.py`: consume an already-resolved principal, enforce both rate buckets, call Agent.
- `ai_tutor/api/routes/auth.py`: admin login and admin-only template user info.
- `ai_tutor/api/routes/student.py`: student login, student endpoints, owner-aware feedback.
- `ai_tutor/api/routes/materials.py`: admin-only material operations.
- `ai_tutor/api/routes/review.py`: admin-only review and feedback-dashboard operations.
- `ai_tutor/api/routes/analytics.py`: admin-only dashboard and export operations.
- `ai_tutor/integrations/wechat.py`: pure WeChat signature, timestamp, envelope, crypto, and dedupe-key helpers.
- `ai_tutor/api/routes/wechat.py`: bounded HTTP read, authenticate-first dispatch, replay claim, response mode.
- `ai_tutor/agent/service.py`: split public and internal thread identifiers.
- `ai_tutor/observability.py`: accept already-hashed identity and internal thread IDs.
- `ai_tutor/api/middleware.py`: generate one server request ID and preserve it in responses/logs.
- `ai_tutor/logging_config.py`: redact formatted messages and tracebacks; include request/error metadata.
- `ai_tutor/app.py`: dependency wiring and fixed global 500 response.
- `ai_tutor/config.py` and `.env.example`: explicit security defaults and environment parsing.
- `frontend/src/utils/http/index.ts`: send standards-compliant Bearer authorization.
- `docs/langgraph-operations.md`, `README.md`, and `GOAL.md`: namespace/security operations and verified milestone evidence.

## Dependency Order

1. Purpose-separated cryptographic and token primitives.
2. Typed principals, role enforcement, and feedback ownership.
3. Anonymous ask sessions, trusted source resolution, and atomic dual limits.
4. Internal LangGraph namespace and telemetry boundary.
5. Authenticated, replay-safe WeChat callbacks.
6. Request-ID and redacted error boundary.
7. Operations documentation and full release verification.

## Task 1: Add Purpose-Separated Security and Token Primitives

**Files:**
- Create: `ai_tutor/security.py`
- Create: `tests/__init__.py`
- Create: `tests/test_security_primitives.py`
- Modify: `ai_tutor/api/dependencies.py`
- Modify: `ai_tutor/api/routes/auth.py`
- Modify: `ai_tutor/api/routes/student.py`
- Modify: `tests/test_api.py`
- Modify: `tests/test_api_contract.py`

- [ ] **Step 1: Write failing token and HMAC tests**

Create an empty `tests/__init__.py` so direct module commands always resolve this repository's tests, then create `tests/test_security_primitives.py` with deterministic assertions for domain separation, internal thread formatting, required access claims, strict legacy normalization, expiration, empty subjects, and token-purpose isolation:

```python
from __future__ import annotations

import re
import unittest
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from jose import jwt


class SecurityPrimitiveTests(unittest.TestCase):
    SECRET = "unit-test-root-secret"

    def test_purpose_keys_and_internal_thread_ids_are_domain_separated(self):
        from ai_tutor.security import derive_internal_thread_id, derive_purpose_key

        namespace = derive_purpose_key(self.SECRET, purpose=b"ai-tutor/v1/langgraph-thread-namespace")
        anonymous = derive_purpose_key(self.SECRET, purpose=b"ai-tutor/v1/anonymous-session")
        self.assertNotEqual(namespace, anonymous)
        internal = derive_internal_thread_id(
            namespace_secret=namespace,
            channel="api",
            user_id_hash="user-hash-a",
            public_thread_id="shared-thread",
        )
        self.assertRegex(internal, r"^lg:[0-9a-f]{64}$")
        self.assertNotIn("shared-thread", internal)
        self.assertNotIn("user-hash-a", internal)

    def test_internal_thread_id_changes_at_every_namespace_dimension(self):
        from ai_tutor.security import derive_internal_thread_id, derive_purpose_key

        key = derive_purpose_key(self.SECRET, purpose=b"ai-tutor/v1/langgraph-thread-namespace")
        base = dict(namespace_secret=key, channel="api", user_id_hash="u-a", public_thread_id="thread")
        values = {
            derive_internal_thread_id(**base),
            derive_internal_thread_id(**{**base, "channel": "wechat"}),
            derive_internal_thread_id(**{**base, "user_id_hash": "u-b"}),
            derive_internal_thread_id(**{**base, "public_thread_id": "other"}),
        }
        self.assertEqual(len(values), 4)

    def test_access_token_has_required_claims(self):
        from ai_tutor.api.dependencies import create_access_token, verify_access_token

        token = create_access_token(subject="teacher", role="admin", secret=self.SECRET)
        claims = verify_access_token(token, self.SECRET)
        self.assertEqual(claims["sub"], "teacher")
        self.assertEqual(claims["role"], "admin")
        self.assertEqual(claims["token_use"], "access")
        self.assertIsInstance(claims["iat"], int)
        self.assertIsInstance(claims["exp"], int)
        self.assertRegex(claims["jti"], re.compile(r"^[0-9a-f-]{36}$"))

    def test_only_fully_roleless_access_token_becomes_legacy(self):
        from ai_tutor.api.dependencies import verify_access_token

        exp = datetime.now(timezone.utc) + timedelta(hours=1)
        legacy = jwt.encode({"sub": "old-student", "exp": exp}, self.SECRET, algorithm="HS256")
        claims = verify_access_token(legacy, self.SECRET)
        self.assertEqual((claims["role"], claims["token_use"]), ("legacy", "access"))
        partial = jwt.encode(
            {"sub": "partial", "role": "student", "exp": exp}, self.SECRET, algorithm="HS256"
        )
        with self.assertRaises(HTTPException) as raised:
            verify_access_token(partial, self.SECRET)
        self.assertEqual(raised.exception.status_code, 401)
        explicit_null = jwt.encode(
            {"sub": "null-role", "role": None, "token_use": None, "exp": exp},
            self.SECRET,
            algorithm="HS256",
        )
        with self.assertRaises(HTTPException):
            verify_access_token(explicit_null, self.SECRET)

    def test_access_verifier_rejects_missing_exp_empty_sub_and_anonymous_purpose(self):
        from ai_tutor.api.dependencies import create_anonymous_session_token, verify_access_token

        now = int(datetime.now(timezone.utc).timestamp())
        invalid_claims = (
            {"sub": "student", "role": "student", "token_use": "access", "iat": now, "jti": "j"},
            {"sub": "", "role": "student", "token_use": "access", "iat": now, "exp": now + 60, "jti": "j"},
        )
        for claims in invalid_claims:
            with self.subTest(claims=claims):
                token = jwt.encode(claims, self.SECRET, algorithm="HS256")
                with self.assertRaises(HTTPException) as raised:
                    verify_access_token(token, self.SECRET)
                self.assertEqual(raised.exception.status_code, 401)
        anonymous_token, _ = create_anonymous_session_token(self.SECRET)
        with self.assertRaises(HTTPException):
            verify_access_token(anonymous_token, self.SECRET)
```

- [ ] **Step 2: Run the primitive tests and verify the red state**

Run:

```powershell
conda run -n ass python -m unittest tests.test_security_primitives -v
```

Expected: import/signature failures for `ai_tutor.security`, keyword-only token creation, and anonymous-session helpers. Existing tests remain untouched at this step.

- [ ] **Step 3: Implement versioned key derivation and strict token helpers**

Create `ai_tutor/security.py` with standard-library HMAC only:

```python
from __future__ import annotations

import hashlib
import hmac


def derive_purpose_key(root_secret: str, *, purpose: bytes) -> bytes:
    if not root_secret or not purpose:
        raise ValueError("root secret and purpose are required")
    return hmac.new(root_secret.encode("utf-8"), purpose, hashlib.sha256).digest()


def derive_internal_thread_id(
    *,
    namespace_secret: bytes,
    channel: str,
    user_id_hash: str,
    public_thread_id: str,
) -> str:
    message = "\0".join((channel, user_id_hash, public_thread_id)).encode("utf-8")
    return "lg:" + hmac.new(namespace_secret, message, hashlib.sha256).hexdigest()
```

Replace token helpers in `ai_tutor/api/dependencies.py` with keyword-only access issuance and a separate anonymous key/purpose. Keep one private `_unauthorized()` constructor so every token failure returns the same 401 and `WWW-Authenticate: Bearer` header:

```python
ACCESS_ROLES = frozenset({"admin", "student"})
ANONYMOUS_PURPOSE = b"ai-tutor/v1/anonymous-session"


def create_access_token(*, subject: str, role: str, secret: str, expires_delta=timedelta(hours=24)) -> str:
    if role not in ACCESS_ROLES or not subject.strip():
        raise ValueError("valid subject and access role are required")
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": subject,
            "role": role,
            "token_use": "access",
            "iat": int(now.timestamp()),
            "exp": int((now + expires_delta).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        secret,
        algorithm="HS256",
    )


def verify_access_token(token: str, secret: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"], options={"require_exp": True})
        subject = claims.get("sub")
        role = claims.get("role")
        token_use = claims.get("token_use")
        if not isinstance(subject, str) or not subject.strip():
            raise JWTError("missing subject")
        if "role" not in claims and "token_use" not in claims:
            return {**claims, "role": "legacy", "token_use": "access"}
        if role not in ACCESS_ROLES or token_use != "access":
            raise JWTError("invalid access purpose")
        if not isinstance(claims.get("iat"), int) or not isinstance(claims.get("jti"), str):
            raise JWTError("missing access claims")
        return claims
    except JWTError as exc:
        raise _unauthorized() from exc


def create_anonymous_session_token(secret: str, *, subject: str | None = None) -> tuple[str, dict[str, Any]]:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": subject or str(uuid.uuid4()),
        "role": "anonymous",
        "token_use": "anonymous_session",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=30)).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    key = derive_purpose_key(secret, purpose=ANONYMOUS_PURPOSE)
    return jwt.encode(claims, key, algorithm="HS256"), claims


def verify_anonymous_session_token(token: str, secret: str) -> dict[str, Any]:
    key = derive_purpose_key(secret, purpose=ANONYMOUS_PURPOSE)
    try:
        claims = jwt.decode(token, key, algorithms=["HS256"], options={"require_exp": True})
        if (
            not isinstance(claims.get("sub"), str)
            or not claims["sub"].strip()
            or claims.get("role") != "anonymous"
            or claims.get("token_use") != "anonymous_session"
        ):
            raise JWTError("invalid anonymous purpose")
        return claims
    except JWTError as exc:
        raise _unauthorized() from exc
```

- [ ] **Step 4: Update every access-token issuer and existing test fixture**

Use these exact roles at the three production issuers:

```python
# ai_tutor/api/routes/auth.py, both admin login endpoints
token = create_access_token(subject=username, role="admin", secret=settings.jwt_secret)

# ai_tutor/api/routes/student.py, Mini Program code2session success
token = create_access_token(subject=openid, role="student", secret=settings.jwt_secret)
```

Update `tests/test_api.py` to issue its default management fixture as admin, and `tests/test_api_contract.py` to issue its ask fixture as student:

```python
token = create_access_token(subject="test-admin", role="admin", secret=settings.jwt_secret)
token = create_access_token(subject="jwt-student", role="student", secret=self.settings.jwt_secret)
```

- [ ] **Step 5: Run targeted and full tests**

Run:

```powershell
conda run -n ass python -m unittest tests.test_security_primitives tests.test_api tests.test_api_contract -v
conda run -n ass python -m unittest discover -s tests -v
```

Expected: primitive tests pass; the full suite still reports all tests `OK`; endpoint permissions have not changed yet.

- [ ] **Step 6: Commit token primitives**

```powershell
git add ai_tutor/security.py ai_tutor/api/dependencies.py ai_tutor/api/routes/auth.py ai_tutor/api/routes/student.py tests/__init__.py tests/test_security_primitives.py tests/test_api.py tests/test_api_contract.py
git commit -m "feat: add purpose-bound security tokens"
```

## Task 2: Enforce Typed Principals, Admin Roles, and Feedback Ownership

**Files:**
- Create: `tests/security_support.py`
- Create: `tests/test_auth_boundaries.py`
- Modify: `ai_tutor/api/auth.py`
- Modify: `ai_tutor/api/routes/auth.py`
- Modify: `ai_tutor/api/routes/student.py`
- Modify: `ai_tutor/api/routes/materials.py`
- Modify: `ai_tutor/api/routes/review.py`
- Modify: `ai_tutor/api/routes/analytics.py`
- Modify: `ai_tutor/persistence/repositories.py`
- Modify: `ai_tutor/app.py`
- Modify: `frontend/src/utils/http/index.ts`
- Modify: `tests/test_api.py`
- Modify: `tests/test_repositories.py`

- [ ] **Step 1: Add a reusable security test harness**

Create `tests/security_support.py` with a temporary `Settings`, initialized `TutorRepository`, capturing fake Agent, and token helpers. The fake Agent must return the public thread ID it receives and retain every call:

```python
from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient


class CaptureAgent:
    def __init__(self):
        self.calls: list[dict[str, Any]] = []

    async def answer(self, question, *, user_id, thread_id=None, channel="api"):
        from ai_tutor.agent.result import AnswerResult

        self.calls.append(
            {"question": question, "user_id": user_id, "thread_id": thread_id, "channel": channel}
        )
        return AnswerResult(
            answer="测试回答",
            topic="其他",
            confidence="low",
            answered_from_materials=False,
            sources=[],
            thread_id=thread_id or "generated-public-thread",
            run_id="security-run",
        )


@dataclass
class SecurityHarness:
    temporary: tempfile.TemporaryDirectory
    client: TestClient
    store: Any
    settings: Any
    agent: CaptureAgent

    @classmethod
    def create(cls, **overrides):
        from ai_tutor.app import create_app
        from ai_tutor.config import Settings
        from ai_tutor.persistence.repositories import TutorRepository
        from ai_tutor.retrieval.embeddings import HashingEmbeddingClient

        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        values = {
            "database_path": root / "security.db",
            "checkpoint_path": root / "checkpoints.db",
            "upload_dir": root / "uploads",
            "jwt_secret": "security-test-secret",
            "wechat_token": "wechat-test-token",
            "admin_username": "admin",
            "admin_password_hash": "$2b$12$nYfdUIl9tdWy0OB23.Kv8.14269jUCmgHM3QsLAkjzQfyfWLrbk8q",
        }
        values.update(overrides)
        settings = Settings(**values)
        store = TutorRepository(settings.database_path)
        store.initialize()
        agent = CaptureAgent()
        app = create_app(
            settings=settings,
            store=store,
            embedding_client=HashingEmbeddingClient(dimensions=32),
            agent_application=agent,
        )
        return cls(temporary, TestClient(app, raise_server_exceptions=False), store, settings, agent)

    def token(self, *, subject: str, role: str) -> str:
        from ai_tutor.api.dependencies import create_access_token

        return create_access_token(subject=subject, role=role, secret=self.settings.jwt_secret)

    def close(self):
        self.client.close()
        self.store.close()
        self.temporary.cleanup()
```

- [ ] **Step 2: Write the failing authorization and ownership matrix**

Create `tests/test_auth_boundaries.py`. Parameterize every management route, including mutation endpoints, and assert that student and roleless legacy tokens receive 403 before file/database side effects:

```python
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from jose import jwt

from tests.security_support import SecurityHarness


MANAGEMENT_REQUESTS = (
    ("GET", "/api/user/info", {}),
    ("GET", "/api/v1/materials", {}),
    ("POST", "/api/v1/materials", {"content": b"not-a-pdf", "headers": {"X-Filename": "blocked.pdf"}}),
    ("GET", "/api/v1/materials/999/chunks", {}),
    ("DELETE", "/api/v1/materials/999", {}),
    ("GET", "/api/v1/review/unanswered", {}),
    ("POST", "/api/v1/review/batch-dismiss", {"json": {"ids": [1]}}),
    ("GET", "/api/v1/review/negative-feedback", {}),
    ("POST", "/api/v1/review/feedback-notes", {"json": {"question_id": 1, "notes": "blocked"}}),
    ("POST", "/api/v1/review/supplement", {"json": {"question_id": 1, "text": "blocked"}}),
    ("GET", "/api/v1/dashboard/feedback-by-topic", {}),
    ("GET", "/api/v1/dashboard/stats", {}),
    ("GET", "/api/v1/dashboard/trends", {}),
    ("GET", "/api/v1/dashboard/students", {}),
    ("GET", "/api/v1/dashboard/students/unknown", {}),
    ("GET", "/api/v1/dashboard/heatmap", {}),
    ("GET", "/api/v1/dashboard/time-dist", {}),
    ("GET", "/api/v1/dashboard/coverage", {}),
    ("GET", "/api/v1/dashboard/warnings", {}),
    ("GET", "/api/v1/export/students.csv", {}),
    ("GET", "/api/v1/export/questions.csv", {}),
    ("GET", "/api/v1/export/report", {}),
)


class AuthorizationBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.harness = SecurityHarness.create()
        self.addCleanup(self.harness.close)

    def _call(self, method, path, token, kwargs):
        headers = {**kwargs.pop("headers", {}), "Authorization": f"Bearer {token}"}
        return self.harness.client.request(method, path, headers=headers, **kwargs)

    def test_student_and_legacy_are_forbidden_from_every_management_route(self):
        student = self.harness.token(subject="student-a", role="student")
        legacy = jwt.encode(
            {
                "sub": "legacy-a",
                "exp": datetime.now(timezone.utc) + timedelta(hours=1),
            },
            self.harness.settings.jwt_secret,
            algorithm="HS256",
        )
        for label, token in (("student", student), ("legacy", legacy)):
            for method, path, request_kwargs in MANAGEMENT_REQUESTS:
                with self.subTest(label=label, method=method, path=path):
                    response = self._call(method, path, token, dict(request_kwargs))
                    self.assertEqual(response.status_code, 403)
        self.assertFalse((self.harness.settings.upload_dir / "blocked.pdf").exists())
        self.assertEqual(self.harness.store.list_materials(), [])

    def test_admin_can_reach_management_dependencies(self):
        token = self.harness.token(subject="teacher", role="admin")
        for method, path in (("GET", "/api/user/info"), ("GET", "/api/v1/materials"), ("GET", "/api/v1/dashboard/stats")):
            with self.subTest(path=path):
                response = self._call(method, path, token, {})
                self.assertEqual(response.status_code, 200)

    def test_feedback_is_owner_only_and_missing_matches_foreign(self):
        owner_token = self.harness.token(subject="student-owner", role="student")
        other_token = self.harness.token(subject="student-other", role="student")
        question_id = self.harness.store.log_question(
            user_id="student-owner",
            question="Q",
            answer="A",
            topic="其他",
            confidence="low",
            answered_from_materials=False,
            sources=[],
        )
        own = self._call("POST", "/api/v1/feedback", owner_token, {"json": {"question_id": question_id, "useful": True}})
        foreign = self._call("POST", "/api/v1/feedback", other_token, {"json": {"question_id": question_id, "useful": False}})
        missing = self._call("POST", "/api/v1/feedback", other_token, {"json": {"question_id": 999999, "useful": False}})
        self.assertEqual(own.status_code, 200)
        self.assertEqual((foreign.status_code, foreign.json()), (missing.status_code, missing.json()))
        self.assertEqual(foreign.status_code, 404)
```

- [ ] **Step 3: Run the matrix and verify student access currently fails open**

Run:

```powershell
conda run -n ass python -m unittest tests.test_auth_boundaries -v
```

Expected: management requests return 200/400/404 instead of 403, and foreign feedback returns 200.

- [ ] **Step 4: Implement typed principals and explicit admin dependency**

In `ai_tutor/api/auth.py`, replace the dict-returning dependency factory with typed boundaries while rejecting raw non-Bearer Authorization values:

```python
@dataclass(frozen=True)
class Principal:
    subject: str
    role: Literal["admin", "student", "legacy", "anonymous"]
    token_use: Literal["access", "anonymous_session"]
    channel: str = "api"


def _principal_from_claims(claims: dict[str, Any], *, channel: str = "api") -> Principal:
    return Principal(
        subject=str(claims["sub"]),
        role=claims["role"],
        token_use=claims["token_use"],
        channel=channel,
    )


def create_current_principal_dependency(settings: Settings, oauth2_scheme: Any) -> Callable[..., Any]:
    async def get_current_principal(token: str | None = Depends(oauth2_scheme)) -> Principal:
        if not token:
            raise HTTPException(
                status_code=401,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return _principal_from_claims(verify_access_token(token, settings.jwt_secret))

    return get_current_principal


def create_admin_dependency(get_current_principal: Callable[..., Any]) -> Callable[..., Any]:
    async def require_admin(principal: Principal = Depends(get_current_principal)) -> Principal:
        if principal.role != "admin" or principal.token_use != "access":
            raise HTTPException(status_code=403, detail="Admin role required")
        return principal

    return require_admin
```

Wire `get_current_principal` only into student routes and `require_admin` into `/api/user/info`, material, review, dashboard, and export routes. Change student identity reads from `user.get("sub", "")` to `principal.subject`. Keep `/api/v3/system/menus` unchanged because it returns no protected data and is not part of the approved management surface.

- [ ] **Step 5: Add owner-aware repository update without breaking trusted WeChat feedback**

Keep `record_feedback(question_id, useful=...)` for trusted internal/teacher flows and add:

```python
def record_feedback_for_user(
    self,
    question_id: int,
    *,
    user_id_hash: str,
    useful: bool,
) -> bool:
    with self._connection() as conn:
        cursor = conn.execute(
            "UPDATE questions SET feedback = ? WHERE id = ? AND user_id_hash = ?",
            ("useful" if useful else "not_useful", question_id, user_id_hash),
        )
    return cursor.rowcount == 1
```

Use it in `POST /api/v1/feedback` and return the same 404 for both foreign and absent IDs:

```python
updated = repository.record_feedback_for_user(
    int(question_id),
    user_id_hash=user_hash(principal.subject),
    useful=bool(body.get("useful", True)),
)
if not updated:
    raise HTTPException(status_code=404, detail="Question not found")
return {"ok": True}
```

Add this repository unit test in `tests/test_repositories.py`:

```python
def test_record_feedback_for_user_enforces_question_owner(self):
    from ai_tutor.persistence.repositories import user_hash

    question_id = self.repository.log_question(
        user_id="owner",
        question="Q",
        answer="A",
        topic="其他",
        confidence="low",
        answered_from_materials=False,
        sources=[],
    )
    self.assertFalse(
        self.repository.record_feedback_for_user(
            question_id,
            user_id_hash=user_hash("other"),
            useful=True,
        )
    )
    self.assertFalse(
        self.repository.record_feedback_for_user(
            999999,
            user_id_hash=user_hash("owner"),
            useful=True,
        )
    )
    self.assertTrue(
        self.repository.record_feedback_for_user(
            question_id,
            user_id_hash=user_hash("owner"),
            useful=True,
        )
    )
```

- [ ] **Step 6: Normalize the Vue client to standard Bearer authorization**

Replace the interceptor assignment in `frontend/src/utils/http/index.ts` with prefix-preserving normalization:

```typescript
if (accessToken) {
  const authorization = accessToken.startsWith('Bearer ') ? accessToken : `Bearer ${accessToken}`
  request.headers.set('Authorization', authorization)
}
```

Run `npm run build` from `frontend/` and expect Vite plus `vue-tsc --noEmit` to exit 0.

- [ ] **Step 7: Run authorization, repository, API, and frontend regression**

Run:

```powershell
conda run -n ass python -m unittest tests.test_auth_boundaries tests.test_repositories tests.test_api tests.test_api_contract -v
conda run -n ass python -m unittest discover -s tests -v
```

Run `npm run build` from `frontend/`.

Expected: every management matrix request is 403 for student/legacy, owner feedback is 200, foreign/missing feedback is the same 404, all backend tests pass, and the Vue build exits 0.

- [ ] **Step 8: Commit authorization boundaries**

```powershell
git add ai_tutor/api/auth.py ai_tutor/api/routes/auth.py ai_tutor/api/routes/student.py ai_tutor/api/routes/materials.py ai_tutor/api/routes/review.py ai_tutor/api/routes/analytics.py ai_tutor/persistence/repositories.py ai_tutor/app.py frontend/src/utils/http/index.ts tests/security_support.py tests/test_auth_boundaries.py tests/test_api.py tests/test_repositories.py
git commit -m "fix: enforce teaching administration roles"
```

## Task 3: Add Signed Anonymous Ask Sessions and Atomic Dual Limits

**Files:**
- Create: `tests/test_anonymous_ask.py`
- Create: `tests/test_rate_limit.py`
- Modify: `ai_tutor/config.py`
- Modify: `.env.example`
- Modify: `ai_tutor/api/auth.py`
- Modify: `ai_tutor/api/rate_limit.py`
- Modify: `ai_tutor/api/routes/ask.py`
- Modify: `ai_tutor/api/schemas.py`
- Modify: `ai_tutor/app.py`
- Modify: `tests/test_agent_state.py`
- Modify: `tests/test_api_contract.py`

- [ ] **Step 1: Write failing anonymous identity and invalid-Bearer tests**

Create `tests/test_anonymous_ask.py` using `SecurityHarness`. The first request must set `ai_tutor_anon`, subsequent requests must restore the same server subject, payload `user_id` changes must be ignored, and invalid or expired Bearer credentials must have zero side effects:

```python
from __future__ import annotations

import unittest
from datetime import timedelta

from tests.security_support import SecurityHarness


class AnonymousAskTests(unittest.TestCase):
    def setUp(self):
        self.harness = SecurityHarness.create()
        self.addCleanup(self.harness.close)

    def test_cookie_subject_is_server_owned_and_stable(self):
        first = self.harness.client.post(
            "/api/v1/ask",
            json={"question": "Q1", "user_id": "attacker-selected", "thread_id": "public"},
        )
        second = self.harness.client.post(
            "/api/v1/ask",
            json={"question": "Q2", "user_id": "different-attacker-value", "thread_id": "public"},
        )
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertIn("ai_tutor_anon=", first.headers["set-cookie"])
        self.assertNotEqual(self.harness.agent.calls[0]["user_id"], "attacker-selected")
        self.assertEqual(self.harness.agent.calls[0]["user_id"], self.harness.agent.calls[1]["user_id"])

    def test_invalid_and_expired_bearer_fail_without_cookie_rate_write_or_agent_call(self):
        from ai_tutor.api.dependencies import create_access_token

        expired = create_access_token(
            subject="expired-student",
            role="student",
            secret=self.harness.settings.jwt_secret,
            expires_delta=timedelta(seconds=-1),
        )
        for authorization in ("Bearer invalid.jwt.value", f"Bearer {expired}"):
            with self.subTest(authorization=authorization):
                response = self.harness.client.post(
                    "/api/v1/ask",
                    headers={"Authorization": authorization},
                    json={"question": "Q", "user_id": "fallback-must-not-run"},
                )
                self.assertEqual(response.status_code, 401)
                self.assertNotIn("ai_tutor_anon=", response.headers.get("set-cookie", ""))
        self.assertEqual(self.harness.agent.calls, [])
        with self.harness.store._connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM rate_limit").fetchone()[0], 0)

    def test_anonymous_cookie_is_not_a_bearer_access_token(self):
        first = self.harness.client.post("/api/v1/ask", json={"question": "Q"})
        anonymous_token = self.harness.client.cookies.get("ai_tutor_anon")
        response = self.harness.client.post(
            "/api/v1/ask",
            headers={"Authorization": f"Bearer {anonymous_token}"},
            json={"question": "Q2"},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(response.status_code, 401)

    def test_production_cookie_attributes_are_fail_closed(self):
        production = SecurityHarness.create(environment="production")
        self.addCleanup(production.close)
        response = production.client.post("/api/v1/ask", json={"question": "Q"})
        cookie = response.headers["set-cookie"].lower()
        for attribute in ("httponly", "samesite=lax", "secure", "max-age=2592000"):
            self.assertIn(attribute, cookie)
```

- [ ] **Step 2: Write failing atomic limiter and proxy trust tests**

Create `tests/test_rate_limit.py` with direct ASGI `Request` scopes and a temporary SQLite limiter:

```python
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException
from starlette.requests import Request


def request_from(peer: str, *, forwarded: str = "") -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1234)})


class RateLimitBoundaryTests(unittest.TestCase):
    def test_check_many_is_atomic_when_either_bucket_is_full(self):
        from ai_tutor.api.rate_limit import SQLiteRateLimiter

        with tempfile.TemporaryDirectory() as temporary:
            limiter = SQLiteRateLimiter(Path(temporary) / "rate.db", max_requests=1, window_seconds=60)
            limiter.initialize()
            limiter.check_many(["subject:a", "source:x"])
            with self.assertRaises(HTTPException) as raised:
                limiter.check_many(["subject:b", "source:x"])
            self.assertEqual(raised.exception.status_code, 429)
            with limiter._connection() as connection:
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM rate_limit WHERE key = 'subject:b'").fetchone()[0],
                    0,
                )

    def test_forwarded_address_requires_flag_and_trusted_direct_peer(self):
        from ai_tutor.api.rate_limit import resolve_client_source

        request = request_from("10.0.0.10", forwarded="203.0.113.8, 10.0.0.9")
        self.assertEqual(
            resolve_client_source(request, trust_proxy_headers=False, trusted_proxy_ips={"10.0.0.10"}),
            "10.0.0.10",
        )
        self.assertEqual(
            resolve_client_source(request, trust_proxy_headers=True, trusted_proxy_ips={"10.0.0.11"}),
            "10.0.0.10",
        )
        self.assertEqual(
            resolve_client_source(request, trust_proxy_headers=True, trusted_proxy_ips={"10.0.0.10"}),
            "203.0.113.8",
        )

    def test_persisted_window_uses_epoch_time_across_limiter_instances(self):
        from unittest.mock import patch

        from ai_tutor.api.rate_limit import SQLiteRateLimiter

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "rate.db"
            first = SQLiteRateLimiter(path, max_requests=1, window_seconds=60)
            first.initialize()
            with patch("ai_tutor.api.rate_limit.time.time", return_value=1_000_000):
                first.check_many(["subject:a"])
            restarted = SQLiteRateLimiter(path, max_requests=1, window_seconds=60)
            restarted.initialize()
            with patch("ai_tutor.api.rate_limit.time.time", return_value=1_000_061):
                restarted.check_many(["subject:a"])
```

- [ ] **Step 3: Run anonymous and limiter tests and verify the red state**

Run:

```powershell
conda run -n ass python -m unittest tests.test_anonymous_ask tests.test_rate_limit -v
```

Expected: payload identity is still trusted, invalid Bearer calls Agent, no anonymous cookie exists, and multi-key/source helpers are missing.

- [ ] **Step 4: Add explicit security settings**

Add these frozen `Settings` fields and environment mappings in `ai_tutor/config.py`:

```python
environment: str = "development"
trust_proxy_headers: bool = False
trusted_proxy_ips: str = ""
```

Parse booleans with a strict helper that accepts only `1/true/yes/on` as true. Map `ENV`, `TRUST_PROXY_HEADERS`, and `TRUSTED_PROXY_IPS`. Add the same variables with safe defaults to `.env.example`. Add these assertions to `tests/test_agent_state.py`:

```python
self.assertEqual(settings.environment, "development")
self.assertFalse(settings.trust_proxy_headers)
self.assertEqual(settings.trusted_proxy_ips, "")
with patch.dict(
    os.environ,
    {
        "ENV": "production",
        "TRUST_PROXY_HEADERS": "true",
        "TRUSTED_PROXY_IPS": "127.0.0.1,10.0.0.10",
    },
):
    overridden = Settings.from_env()
    self.assertEqual(overridden.environment, "production")
    self.assertTrue(overridden.trust_proxy_headers)
    self.assertEqual(overridden.trusted_proxy_ips, "127.0.0.1,10.0.0.10")
```

Change `_validate_startup` to read `settings.environment` instead of calling `os.getenv` again. Injected settings, secure-cookie behavior, and startup fail-closed checks must use the same environment value.

- [ ] **Step 5: Implement atomic multi-key limiting and trusted source resolution**

In `ai_tutor/api/rate_limit.py`, add an internal `_connection()` helper, normalize only valid IP addresses from `X-Forwarded-For`, and use one `BEGIN IMMEDIATE` transaction for all keys:

```python
def resolve_client_source(
    request: Request,
    *,
    trust_proxy_headers: bool,
    trusted_proxy_ips: Collection[str],
) -> str:
    direct = (request.client.host if request.client else "unknown").strip()
    if not trust_proxy_headers or direct not in trusted_proxy_ips:
        return _normalize_ip_or_value(direct)
    first = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    try:
        return str(ipaddress.ip_address(first))
    except ValueError:
        return _normalize_ip_or_value(direct)


def rate_limit_key(kind: str, value: str) -> str:
    return f"ask:{kind}:{user_hash(value)}"


def check_many(self, keys: Sequence[str]) -> None:
    unique_keys = tuple(dict.fromkeys(keys))
    # SQLite persists these values across process and host restarts, so use epoch time.
    now = time.time()
    cutoff = now - self.window_seconds
    with self._connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for key in unique_keys:
            connection.execute("DELETE FROM rate_limit WHERE key = ? AND ts < ?", (key, cutoff))
            count = connection.execute("SELECT COUNT(*) FROM rate_limit WHERE key = ?", (key,)).fetchone()[0]
            if count >= self.max_requests:
                connection.rollback()
                raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
        connection.executemany("INSERT INTO rate_limit (key, ts) VALUES (?, ?)", ((key, now) for key in unique_keys))
        connection.commit()
```

- [ ] **Step 6: Implement the ask-only principal resolver and cookie rotation**

In `ai_tutor/api/auth.py`, add `create_ask_principal_dependency(settings)`. Presence of a Bearer scheme must always select access-token verification; invalid anonymous cookies rotate instead of returning 401:

```python
ANONYMOUS_COOKIE = "ai_tutor_anon"
ANONYMOUS_MAX_AGE = 30 * 24 * 60 * 60


def create_ask_principal_dependency(settings: Settings) -> Callable[..., Any]:
    async def resolve_ask_principal(request: Request, response: Response) -> Principal:
        authorization = request.headers.get("authorization", "")
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer":
            if not value.strip():
                raise HTTPException(status_code=401, detail="Invalid or expired token")
            return _principal_from_claims(verify_access_token(value.strip(), settings.jwt_secret))

        cookie = request.cookies.get(ANONYMOUS_COOKIE)
        claims = None
        if cookie:
            try:
                claims = verify_anonymous_session_token(cookie, settings.jwt_secret)
            except HTTPException:
                claims = None
        if claims is None:
            cookie, claims = create_anonymous_session_token(settings.jwt_secret)
            response.set_cookie(
                ANONYMOUS_COOKIE,
                cookie,
                max_age=ANONYMOUS_MAX_AGE,
                httponly=True,
                secure=settings.environment.lower() == "production",
                samesite="lax",
                path="/",
            )
        return _principal_from_claims(claims)

    return resolve_ask_principal
```

- [ ] **Step 7: Make `/api/v1/ask` consume only trusted identities**

Change the ask router constructor to receive `resolve_ask_principal`, `resolve_client_source`, and `check_rate_limits`. The endpoint must never read `payload.user_id`:

```python
@router.post("/api/v1/ask")
async def api_ask(
    request: Request,
    payload: AskRequest,
    principal: Principal = Depends(resolve_ask_principal),
) -> dict[str, Any]:
    source = resolve_client_source(request)
    check_rate_limits(
        [
            rate_limit_key("subject", principal.subject),
            rate_limit_key("source", source),
        ]
    )
    result = await get_agent_application().answer(
        payload.question,
        user_id=principal.subject,
        thread_id=payload.thread_id,
        channel="api",
    )
    return result.as_dict()
```

Keep `AskRequest.user_id` for one compatibility version but change it to `Field(default="api-user", deprecated=True)`. Wire dependency factories in `ai_tutor/app.py`; do not pass `oauth2_scheme` or `jwt_secret` into the ask router afterward.

Use one application-level source resolver so route code cannot accidentally bypass the trusted-proxy policy:

```python
trusted_proxy_ips = frozenset(
    value.strip() for value in settings.trusted_proxy_ips.split(",") if value.strip()
)
resolve_ask_principal = create_ask_principal_dependency(settings)


def client_source(request: Request) -> str:
    return resolve_client_source(
        request,
        trust_proxy_headers=settings.trust_proxy_headers,
        trusted_proxy_ips=trusted_proxy_ips,
    )


app.include_router(
    create_ask_router(
        get_agent_application=lambda: application_holder["application"],
        resolve_ask_principal=resolve_ask_principal,
        resolve_client_source=client_source,
        check_rate_limits=rate_limiter.check_many,
    )
)
```

- [ ] **Step 8: Prove cookie preservation, payload independence, and source-bucket resistance**

Add this source-bucket test to `tests/test_anonymous_ask.py`:

```python
def test_clearing_cookie_cannot_bypass_source_bucket_and_keys_are_hashed(self):
    harness = SecurityHarness.create(rate_limit_max_requests=1)
    self.addCleanup(harness.close)
    first = harness.client.post("/api/v1/ask", json={"question": "Q1", "user_id": "raw-payload"})
    first_subject = harness.agent.calls[0]["user_id"]
    harness.client.cookies.clear()
    second = harness.client.post("/api/v1/ask", json={"question": "Q2", "user_id": "other-payload"})
    self.assertEqual(first.status_code, 200)
    self.assertEqual(second.status_code, 429)
    with harness.store._connection() as connection:
        keys = [row["key"] for row in connection.execute("SELECT key FROM rate_limit").fetchall()]
    serialized = " ".join(keys)
    self.assertNotIn(first_subject, serialized)
    self.assertNotIn("raw-payload", serialized)
    self.assertNotIn("testclient", serialized)
```

Update `tests/test_api_contract.py` with an authenticated assertion that the student Bearer subject still overrides the deprecated payload identity, plus this anonymous-compatibility method:

```python
def test_anonymous_client_can_omit_legacy_user_id(self):
    response = self.client.post(
        "/api/v1/ask",
        headers={"Authorization": ""},
        json={"question": "稳定性怎么判断？"},
    )
    self.assertEqual(response.status_code, 200)
    self.assertIn("ai_tutor_anon=", response.headers["set-cookie"])
    self.assertNotEqual(self.agent.calls[-1]["user_id"], "api-user")
```

Run:

```powershell
conda run -n ass python -m unittest tests.test_anonymous_ask tests.test_rate_limit tests.test_api_contract tests.test_agent_state -v
conda run -n ass python -m unittest discover -s tests -v
```

Expected: all anonymous/cookie/limiter tests pass and the complete backend suite is green.

- [ ] **Step 9: Commit anonymous identity and rate boundaries**

```powershell
git add .env.example ai_tutor/config.py ai_tutor/api/auth.py ai_tutor/api/rate_limit.py ai_tutor/api/routes/ask.py ai_tutor/api/schemas.py ai_tutor/app.py tests/test_anonymous_ask.py tests/test_rate_limit.py tests/test_agent_state.py tests/test_api_contract.py
git commit -m "feat: isolate anonymous ask sessions"
```

## Task 4: Namespace LangGraph Threads by Channel and Principal

**Files:**
- Create: `tests/test_thread_namespace.py`
- Modify: `ai_tutor/agent/service.py`
- Modify: `ai_tutor/agent/state.py`
- Modify: `ai_tutor/observability.py`
- Modify: `tests/test_agent_graph.py`
- Modify: `tests/test_agent_persistence.py`
- Modify: `tests/test_privacy_audit.py`

- [ ] **Step 1: Write failing public/internal thread service and graph tests**

Create `tests/test_thread_namespace.py` with a complete capture graph so the service boundary can be tested without a checkpointer:

```python
from __future__ import annotations

import unittest

from ai_tutor.agent.result import AnswerResult
from ai_tutor.agent.service import AgentApplication
from ai_tutor.config import Settings


class CaptureGraph:
    def __init__(self):
        self.calls = []

    async def ainvoke(self, state, *, config, context):
        self.calls.append({"config": config, "context": context, "state": state})
        return {
            **state,
            "answer": "ok",
            "topic": "其他",
            "confidence": "low",
            "answered_from_materials": False,
            "sources": [],
        }


class CaptureTelemetry:
    def __init__(self):
        self.started = []

    def start_run(self, **kwargs):
        self.started.append(kwargs)


class ThreadNamespaceServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_public_thread_gets_distinct_internal_keys_and_public_results(self):
        graph = CaptureGraph()
        telemetry = CaptureTelemetry()
        application = AgentApplication(
            graph,
            object(),
            telemetry,
            Settings(jwt_secret="thread-test-secret", graph_timeout_seconds=10),
        )
        public = "shared-public-thread"
        first = await application.answer("A", user_id="user-a", thread_id=public, channel="api")
        second = await application.answer("B", user_id="user-b", thread_id=public, channel="api")
        internal_a = graph.calls[0]["config"]["configurable"]["thread_id"]
        internal_b = graph.calls[1]["config"]["configurable"]["thread_id"]
        self.assertNotEqual(internal_a, internal_b)
        self.assertTrue(internal_a.startswith("lg:"))
        self.assertEqual((first.thread_id, second.thread_id), (public, public))
        self.assertEqual(telemetry.started[0]["internal_thread_id"], internal_a)
```

Add this real-checkpointer integration method inside the existing `AgentGraphTests` class in `tests/test_agent_graph.py`, reusing its fully initialized `self.make_application` fixture:

```python
async def test_same_public_thread_isolated_across_users_in_checkpoint_and_summary(self):
    from ai_tutor.integrations.llm import DeterministicModelGateway
    from ai_tutor.persistence.repositories import user_hash
    from ai_tutor.security import derive_internal_thread_id, derive_purpose_key

    application, graph = self.make_application(DeterministicModelGateway())
    public = "shared-public-thread"
    first = await application.answer("A-only marker 根轨迹", user_id="user-a", thread_id=public, channel="api")
    second = await application.answer("B-only marker 根轨迹", user_id="user-b", thread_id=public, channel="api")
    namespace = derive_purpose_key(
        self.settings.jwt_secret,
        purpose=b"ai-tutor/v1/langgraph-thread-namespace",
    )
    internal_a = derive_internal_thread_id(
        namespace_secret=namespace,
        channel="api",
        user_id_hash=user_hash("user-a"),
        public_thread_id=public,
    )
    internal_b = derive_internal_thread_id(
        namespace_secret=namespace,
        channel="api",
        user_id_hash=user_hash("user-b"),
        public_thread_id=public,
    )
    state_a = await graph.aget_state({"configurable": {"thread_id": internal_a}})
    state_b = await graph.aget_state({"configurable": {"thread_id": internal_b}})
    self.store.upsert_summary(user_hash(internal_a), "A-only summary", through_message_count=18)
    self.assertNotEqual(internal_a, internal_b)
    self.assertIn("A-only marker", str(state_a.values))
    self.assertNotIn("A-only marker", str(state_b.values))
    self.assertIsNone(self.store.get_summary(user_hash(internal_b)))
    self.assertEqual((first.thread_id, second.thread_id), (public, public))
```

Append these assertions to the real-checkpointer test to prove same-user recovery and channel separation. The fact that only `internal_a` is queried and the raw `public` key remains unused proves legacy public-key rows are not selected by the new service:

```python
third = await application.answer("A-follow-up marker 根轨迹", user_id="user-a", thread_id=public, channel="api")
wechat = await application.answer("W-only marker 根轨迹", user_id="user-a", thread_id=public, channel="wechat")
state_a_after = await graph.aget_state({"configurable": {"thread_id": internal_a}})
internal_wechat = derive_internal_thread_id(
    namespace_secret=namespace,
    channel="wechat",
    user_id_hash=user_hash("user-a"),
    public_thread_id=public,
)
state_wechat = await graph.aget_state({"configurable": {"thread_id": internal_wechat}})
legacy_state = await graph.aget_state({"configurable": {"thread_id": public}})
self.assertIn("A-only marker", str(state_a_after.values))
self.assertIn("A-follow-up marker", str(state_a_after.values))
self.assertNotIn("W-only marker", str(state_a_after.values))
self.assertIn("W-only marker", str(state_wechat.values))
self.assertNotIn("A-only marker", str(state_wechat.values))
self.assertNotEqual(internal_a, internal_wechat)
self.assertFalse(legacy_state.values)
wechat_run = self.store.get_agent_run(wechat.run_id)
self.assertEqual(wechat_run["thread_id_hash"], user_hash(internal_wechat))
self.assertEqual((third.thread_id, wechat.thread_id), (public, public))
```

- [ ] **Step 2: Run the namespace tests and verify collision failure**

Run:

```powershell
conda run -n ass python -m unittest tests.test_thread_namespace -v
```

Expected: both users resolve to the same current checkpoint key or the new internal key is absent.

- [ ] **Step 3: Split public and internal identifiers inside `AgentApplication.answer`**

Keep the public method signature unchanged. Derive the namespace key from the fixed version tag, then pass only internal IDs to runtime, telemetry, and LangGraph:

```python
public_thread_id = thread_id or f"{channel}:{uuid.uuid4()}"
user_id_hash = user_hash(user_id)
namespace_secret = derive_purpose_key(
    self.settings.jwt_secret,
    purpose=b"ai-tutor/v1/langgraph-thread-namespace",
)
internal_thread_id = derive_internal_thread_id(
    namespace_secret=namespace_secret,
    channel=channel,
    user_id_hash=user_id_hash,
    public_thread_id=public_thread_id,
)
context = RuntimeContext(
    user_id_hash=user_id_hash,
    thread_id=internal_thread_id,
    channel=channel,
    repository=self.store,
    telemetry=self.telemetry,
    max_tool_steps=self.settings.max_tool_steps,
    max_repairs=self.settings.max_repairs,
)
self.telemetry.start_run(
    run_id=run_id,
    user_id_hash=user_id_hash,
    internal_thread_id=internal_thread_id,
    channel=channel,
)
final_state = await self.graph.ainvoke(
    state,
    config={"configurable": {"thread_id": internal_thread_id}},
    context=context,
)
# AnswerResult must expose public_thread_id
```

Document in the `RuntimeContext.thread_id` field comment that it is always the internal `lg:` identifier.

- [ ] **Step 4: Narrow telemetry so it never accepts raw identity or public thread IDs**

Change `TelemetryRecorder.start_run` to:

```python
def start_run(
    self,
    *,
    run_id: str,
    user_id_hash: str,
    internal_thread_id: str,
    channel: str,
) -> None:
    self.store.create_agent_run(
        run_id=run_id,
        user_id_hash=user_id_hash,
        thread_id_hash=user_hash(internal_thread_id),
        channel=channel,
    )
```

Update direct telemetry tests and callers. Add this precise assertion to `tests/test_agent_persistence.py`; do not change the SQLite schema:

```python
internal = "lg:" + "a" * 64
telemetry.start_run(
    run_id="run-internal",
    user_id_hash=user_hash("student"),
    internal_thread_id=internal,
    channel="api",
)
run = store.get_agent_run("run-internal")
self.assertEqual(run["user_id_hash"], user_hash("student"))
self.assertEqual(run["thread_id_hash"], user_hash(internal))
self.assertNotEqual(run["thread_id_hash"], user_hash("public-thread"))
```

- [ ] **Step 5: Update resume and privacy assertions**

In `tests/test_agent_graph.py`, calculate the internal key before `graph.aget_state`; continue asserting the returned thread is the public value. In `tests/test_privacy_audit.py`, set `public_thread_id = "raw-public-thread-marker-2026"`, pass it to `application.answer`, then add:

```python
self.assertEqual(result.thread_id, public_thread_id)
for database_file in root.glob("*.db*"):
    database_bytes = database_file.read_bytes()
    self.assertNotIn(raw_openid.encode("utf-8"), database_bytes)
    self.assertNotIn(public_thread_id.encode("utf-8"), database_bytes)
    self.assertNotIn(settings.jwt_secret.encode("utf-8"), database_bytes)
```

Keep the telemetry assertions from Step 4 so its hash is proven to derive from the internal value rather than `user_hash(public_thread_id)`.

Run:

```powershell
conda run -n ass python -m unittest tests.test_thread_namespace tests.test_agent_graph tests.test_agent_persistence tests.test_privacy_audit -v
conda run -n ass python -m unittest discover -s tests -v
```

Expected: cross-user and cross-channel state is isolated; same-user resume works; public response IDs remain unchanged; privacy scans pass.

- [ ] **Step 6: Commit internal thread namespaces**

```powershell
git add ai_tutor/agent/service.py ai_tutor/agent/state.py ai_tutor/observability.py tests/test_thread_namespace.py tests/test_agent_graph.py tests/test_agent_persistence.py tests/test_privacy_audit.py
git commit -m "fix: namespace LangGraph threads by principal"
```

## Task 5: Authenticate and Deduplicate WeChat POST Callbacks

**Files:**
- Create: `tests/test_wechat_security.py`
- Modify: `ai_tutor/config.py`
- Modify: `.env.example`
- Modify: `ai_tutor/integrations/wechat.py`
- Modify: `ai_tutor/api/routes/wechat.py`
- Modify: `ai_tutor/persistence/repositories.py`
- Modify: `tests/test_wechat_crypto.py`
- Modify: `tests/test_wechat_agent.py`
- Modify: `tests/test_repositories.py`
- Modify: `tests/test_storage.py`

- [ ] **Step 1: Write failing signature, freshness, size, and no-side-effect tests**

Create `tests/test_wechat_security.py`. Build current timestamps and signatures in helpers; snapshot Agent calls, `wechat_seen`, `pending_answers`, and question feedback before invalid requests:

```python
from __future__ import annotations

import time
import unittest

from tests.security_support import SecurityHarness


def plaintext_query(token: str, *, timestamp: int, nonce: str = "nonce") -> str:
    import hashlib

    signature = hashlib.sha1("".join(sorted((token, str(timestamp), nonce))).encode()).hexdigest()
    return f"timestamp={timestamp}&nonce={nonce}&signature={signature}"


def text_message(*, content: str, msg_id: str, openid: str = "student-openid") -> str:
    return (
        "<xml><ToUserName><![CDATA[teacher-account]]></ToUserName>"
        f"<FromUserName><![CDATA[{openid}]]></FromUserName>"
        f"<CreateTime>{int(time.time())}</CreateTime>"
        "<MsgType><![CDATA[text]]></MsgType>"
        f"<Content><![CDATA[{content}]]></Content><MsgId>{msg_id}</MsgId></xml>"
    )


def subscribe_message(*, openid: str, create_time: int) -> str:
    return (
        "<xml><ToUserName><![CDATA[teacher-account]]></ToUserName>"
        f"<FromUserName><![CDATA[{openid}]]></FromUserName>"
        f"<CreateTime>{create_time}</CreateTime>"
        "<MsgType><![CDATA[event]]></MsgType>"
        "<Event><![CDATA[subscribe]]></Event></xml>"
    )


def table_count(harness: SecurityHarness, table: str) -> int:
    with harness.store._connection() as connection:
        return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def seen_keys(harness: SecurityHarness) -> list[str]:
    with harness.store._connection() as connection:
        rows = connection.execute("SELECT msg_id FROM wechat_seen ORDER BY msg_id").fetchall()
    return [str(row["msg_id"]) for row in rows]


class WeChatSecurityTests(unittest.TestCase):
    def test_invalid_plaintext_signature_and_stale_timestamp_have_no_side_effects(self):
        harness = SecurityHarness.create()
        self.addCleanup(harness.close)
        body = text_message(content="继续", msg_id="attack-1", openid="victim-openid")
        for query in (
            f"timestamp={int(time.time())}&nonce=n&signature=bad",
            plaintext_query(harness.settings.wechat_token, timestamp=int(time.time()) - 301),
        ):
            with self.subTest(query=query):
                response = harness.client.post(f"/wechat/callback?{query}", content=body)
                self.assertEqual(response.status_code, 403)
        self.assertEqual(harness.agent.calls, [])
        self.assertEqual(table_count(harness, "wechat_seen"), 0)
        self.assertEqual(table_count(harness, "pending_answers"), 0)

    def test_oversized_body_is_rejected_before_xml_parsing(self):
        harness = SecurityHarness.create(wechat_max_body_bytes=32)
        self.addCleanup(harness.close)
        query = plaintext_query(harness.settings.wechat_token, timestamp=int(time.time()))
        response = harness.client.post(f"/wechat/callback?{query}", content=b"<" + b"x" * 64)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(table_count(harness, "wechat_seen"), 0)

    def test_replayed_text_and_event_are_claimed_once(self):
        harness = SecurityHarness.create()
        self.addCleanup(harness.close)
        now = int(time.time())
        query = plaintext_query(harness.settings.wechat_token, timestamp=now)
        text = text_message(content="根轨迹是什么", msg_id="once-1")
        first = harness.client.post(f"/wechat/callback?{query}", content=text)
        second = harness.client.post(f"/wechat/callback?{query}", content=text)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(len(harness.agent.calls), 1)
        self.assertEqual(seen_keys(harness), ["msg:once-1"])
```

Add these concrete cases to the same test class. `subscribe_message()` returns a normal subscribe XML without `MsgId` and with the supplied OpenID:

```python
def test_missing_bad_and_out_of_window_metadata_fail_before_side_effects(self):
    harness = SecurityHarness.create()
    self.addCleanup(harness.close)
    body = text_message(content="帮助", msg_id="metadata-1")
    token = harness.settings.wechat_token
    now = int(time.time())
    cases = (
        f"timestamp={now}&nonce=n",
        plaintext_query(token, timestamp="not-an-integer"),
        plaintext_query(token, timestamp=now - 301),
        plaintext_query(token, timestamp=now + 301),
    )
    for query in cases:
        with self.subTest(query=query):
            response = harness.client.post(f"/wechat/callback?{query}", content=body)
            self.assertEqual(response.status_code, 403)
    self.assertEqual(harness.agent.calls, [])
    self.assertEqual(table_count(harness, "wechat_seen"), 0)
    self.assertEqual(table_count(harness, "rate_limit"), 0)

def test_authenticated_malformed_payloads_return_stable_400_without_claim(self):
    harness = SecurityHarness.create()
    self.addCleanup(harness.close)
    query = plaintext_query(harness.settings.wechat_token, timestamp=int(time.time()))
    for body in (b"\xff", b"<xml><broken>"):
        with self.subTest(body=body):
            response = harness.client.post(f"/wechat/callback?{query}", content=body)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.text, "invalid message")
    self.assertEqual(table_count(harness, "wechat_seen"), 0)

def test_continue_and_feedback_replay_do_not_repeat_repository_calls(self):
    from unittest.mock import patch

    harness = SecurityHarness.create()
    self.addCleanup(harness.close)
    openid = "replay-student"
    harness.store.cache_pending_answer(openid, "Q", {"answer": "private pending answer"})
    question_id = harness.store.log_question(
        user_id=openid,
        question="Q",
        answer="A",
        topic="其他",
        confidence="low",
        answered_from_materials=False,
        sources=[],
    )
    query = plaintext_query(harness.settings.wechat_token, timestamp=int(time.time()))
    with patch.object(harness.store, "latest_pending_answer", wraps=harness.store.latest_pending_answer) as pending:
        body = text_message(content="继续", msg_id="continue-once", openid=openid)
        harness.client.post(f"/wechat/callback?{query}", content=body)
        replay = harness.client.post(f"/wechat/callback?{query}", content=body)
        self.assertEqual(pending.call_count, 1)
        self.assertNotIn("private pending answer", replay.text)
    with patch.object(harness.store, "record_feedback", wraps=harness.store.record_feedback) as feedback:
        body = text_message(content="反馈 有用", msg_id="feedback-once", openid=openid)
        harness.client.post(f"/wechat/callback?{query}", content=body)
        harness.client.post(f"/wechat/callback?{query}", content=body)
        self.assertEqual(feedback.call_count, 1)

def test_subscribe_without_msg_id_uses_authenticated_fingerprint(self):
    harness = SecurityHarness.create()
    self.addCleanup(harness.close)
    now = int(time.time())
    query = plaintext_query(harness.settings.wechat_token, timestamp=now, nonce="event-nonce")
    body = subscribe_message(openid="event-student", create_time=now)
    first = harness.client.post(f"/wechat/callback?{query}", content=body)
    second = harness.client.post(f"/wechat/callback?{query}", content=body)
    self.assertIn("欢迎关注", first.text)
    self.assertEqual(second.text, "success")
    self.assertEqual(len(seen_keys(harness)), 1)
    self.assertTrue(seen_keys(harness)[0].startswith("raw:"))
```

- [ ] **Step 2: Write failing AES authentication and fail-closed reply tests**

Add the following AES tests. Build `encoded_key` as the first 43 characters of base64 for a deterministic 32-byte key, and use `xml.etree.ElementTree` to read `Encrypt` and `MsgSignature` from the envelope:

```python
def test_aes_signature_is_verified_before_decrypt(self):
    import base64
    import xml.etree.ElementTree as ET
    from unittest.mock import patch

    from ai_tutor.integrations.wechat import WeChatCrypto

    encoded_key = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()[:43]
    harness = SecurityHarness.create(
        wechat_encoding_aes_key=encoded_key,
        wechat_appid="wx-security-test",
    )
    self.addCleanup(harness.close)
    crypto = WeChatCrypto(harness.settings.wechat_token, encoded_key, "wx-security-test")
    timestamp = str(int(time.time()))
    nonce = "aes-nonce"
    envelope = crypto.encrypt(text_message(content="帮助", msg_id="aes-1"), timestamp, nonce)
    root = ET.fromstring(envelope)
    signature = root.findtext("MsgSignature")
    valid = harness.client.post(
        f"/wechat/callback?timestamp={timestamp}&nonce={nonce}&msg_signature={signature}",
        content=envelope,
    )
    self.assertEqual(valid.status_code, 200)
    self.assertIsNotNone(ET.fromstring(valid.text).find("Encrypt"))
    with patch.object(WeChatCrypto, "decrypt", side_effect=AssertionError("decrypt must not run")):
        invalid = harness.client.post(
            f"/wechat/callback?timestamp={timestamp}&nonce={nonce}&msg_signature=bad",
            content=envelope,
        )
    self.assertEqual(invalid.status_code, 403)

def test_configured_crypto_plaintext_reply_stays_plaintext(self):
    import base64

    encoded_key = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()[:43]
    harness = SecurityHarness.create(
        wechat_encoding_aes_key=encoded_key,
        wechat_appid="wx-security-test",
    )
    self.addCleanup(harness.close)
    timestamp = int(time.time())
    query = plaintext_query(harness.settings.wechat_token, timestamp=timestamp)
    response = harness.client.post(
        f"/wechat/callback?{query}",
        content=text_message(content="帮助", msg_id="plain-with-crypto"),
    )
    self.assertEqual(response.status_code, 200)
    self.assertNotIn("<Encrypt>", response.text)

def test_aes_decrypt_failure_logs_only_stable_metadata(self):
    import base64
    import xml.etree.ElementTree as ET

    from ai_tutor.integrations.wechat import WeChatCrypto

    encoded_key = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()[:43]
    harness = SecurityHarness.create(
        wechat_encoding_aes_key=encoded_key,
        wechat_appid="wx-expected-private",
    )
    self.addCleanup(harness.close)
    attacker_crypto = WeChatCrypto(
        harness.settings.wechat_token,
        encoded_key,
        "wx-received-private",
    )
    timestamp = str(int(time.time()))
    nonce = "wrong-appid"
    envelope = attacker_crypto.encrypt(
        text_message(content="帮助", msg_id="wrong-appid", openid="private-openid"),
        timestamp,
        nonce,
    )
    signature = ET.fromstring(envelope).findtext("MsgSignature")
    with self.assertLogs("ai_tutor.wechat", level="WARNING") as captured:
        response = harness.client.post(
            f"/wechat/callback?timestamp={timestamp}&nonce={nonce}&msg_signature={signature}",
            content=envelope,
        )
    self.assertEqual(response.status_code, 400)
    self.assertEqual(response.text, "invalid message")
    serialized = "\n".join(captured.output)
    for private_value in (
        "wx-expected-private",
        "wx-received-private",
        "private-openid",
        encoded_key,
        envelope,
    ):
        self.assertNotIn(private_value, serialized)

def test_aes_event_rewrap_cannot_bypass_replay_claim(self):
    import base64
    import xml.etree.ElementTree as ET

    from ai_tutor.integrations.wechat import WeChatCrypto

    encoded_key = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()[:43]
    harness = SecurityHarness.create(
        wechat_encoding_aes_key=encoded_key,
        wechat_appid="wx-security-test",
    )
    self.addCleanup(harness.close)
    crypto = WeChatCrypto(harness.settings.wechat_token, encoded_key, "wx-security-test")
    timestamp = str(int(time.time()))
    nonce = "rewrap-event"
    envelope = crypto.encrypt(
        subscribe_message(openid="event-private", create_time=int(timestamp)),
        timestamp,
        nonce,
    )
    signature = ET.fromstring(envelope).findtext("MsgSignature")
    rewrapped = envelope.replace("</xml>", "<Ignored>different-wrapper</Ignored></xml>")
    query = f"timestamp={timestamp}&nonce={nonce}&msg_signature={signature}"
    first = harness.client.post(f"/wechat/callback?{query}", content=envelope)
    replay = harness.client.post(f"/wechat/callback?{query}", content=rewrapped)
    self.assertEqual((first.status_code, replay.status_code), (200, 200))
    self.assertEqual(replay.text, "success")
    self.assertEqual(len(seen_keys(harness)), 1)

def test_aes_reply_encryption_failure_never_falls_back_to_plain_answer(self):
    import base64
    import xml.etree.ElementTree as ET
    from unittest.mock import patch

    from ai_tutor.integrations.wechat import WeChatCrypto

    encoded_key = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()[:43]
    harness = SecurityHarness.create(
        wechat_encoding_aes_key=encoded_key,
        wechat_appid="wx-security-test",
    )
    self.addCleanup(harness.close)
    crypto = WeChatCrypto(harness.settings.wechat_token, encoded_key, "wx-security-test")
    timestamp = str(int(time.time()))
    nonce = "reply-failure"
    envelope = crypto.encrypt(text_message(content="根轨迹是什么", msg_id="aes-fail"), timestamp, nonce)
    signature = ET.fromstring(envelope).findtext("MsgSignature")
    with patch.object(WeChatCrypto, "encrypt", side_effect=RuntimeError("encrypt sentinel")):
        response = harness.client.post(
            f"/wechat/callback?timestamp={timestamp}&nonce={nonce}&msg_signature={signature}",
            content=envelope,
        )
    self.assertGreaterEqual(response.status_code, 500)
    self.assertNotIn("测试回答", response.text)
    self.assertNotIn("encrypt sentinel", response.text)
```

- [ ] **Step 3: Run WeChat security tests and verify the current fail-open behavior**

Run:

```powershell
conda run -n ass python -m unittest tests.test_wechat_security -v
```

Expected: unsigned plaintext requests are accepted, stale requests run, AES signature is ignored, wrong-AppID logs contain private values, events bypass dedupe, and oversize requests are fully read.

- [ ] **Step 4: Add bounded-message configuration and pure protocol helpers**

Add settings/environment fields:

```python
wechat_max_body_bytes: int = 262144
wechat_message_max_age_seconds: int = 300
```

Map `WECHAT_MAX_BODY_BYTES` and `WECHAT_MESSAGE_MAX_AGE_SECONDS` in `Settings.from_env` and `.env.example`; reject non-positive values in `_validate_startup`.

In `ai_tutor/integrations/wechat.py`:

- use `hmac.compare_digest` in both signature verifiers;
- add `validate_wechat_timestamp(timestamp, max_age_seconds, now=None)`;
- add `parse_wechat_envelope(raw_body: bytes)` that only identifies a single top-level non-empty `Encrypt` node and never reads `FromUserName`;
- add `wechat_dedupe_key(message, mode, timestamp, nonce, authenticated_payload)` returning `msg:<MsgId>` or `raw:<sha256>` over mode, timestamp, nonce, and the authenticated payload separated by NUL bytes. Pass plaintext `raw_body` in plaintext mode and the signed `Encrypt` text bytes in AES mode; never fingerprint the rewrappable AES envelope.

Use stable `ValueError` categories from these pure helpers; HTTP mapping remains in the route.

- [ ] **Step 5: Make repository replay claim semantics explicit**

Replace the inverted `mark_wechat_seen` API with:

```python
def claim_wechat_message(self, key: str) -> bool:
    if not key:
        raise ValueError("wechat replay key is required")
    try:
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO wechat_seen (msg_id, created_at) VALUES (?, ?)",
                (key, utc_now()),
            )
        return True
    except sqlite3.IntegrityError:
        return False
```

Add these repository assertions in `tests/test_repositories.py`; keep the existing table and 24-hour cleanup:

```python
def test_wechat_replay_claim_is_atomic(self):
    from concurrent.futures import ThreadPoolExecutor

    self.assertTrue(self.repository.claim_wechat_message("msg:first"))
    self.assertFalse(self.repository.claim_wechat_message("msg:first"))
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: self.repository.claim_wechat_message("raw:race"), range(8)))
    self.assertEqual(results.count(True), 1)
    self.assertEqual(results.count(False), 7)
```

- [ ] **Step 6: Reorder POST processing to authenticate before all business parsing and side effects**

Implement `_read_bounded_body(request, maximum)` with `request.stream()`. Add both plaintext and AES signature query values explicitly:

```python
async def callback(
    request: Request,
    timestamp: str = "",
    nonce: str = "",
    signature: str = "",
    msg_signature: str = "",
) -> Response:
    ...
```

Inside that callback, enforce this exact order:

```python
raw_body = await _read_bounded_body(request, settings.wechat_max_body_bytes)
validate_wechat_timestamp(timestamp, max_age_seconds=settings.wechat_message_max_age_seconds)
mode, encrypted = parse_wechat_envelope(raw_body)
if mode == "aes":
    if crypto is None:
        return PlainTextResponse("invalid message", status_code=400)
    if not msg_signature or not crypto.verify_msg_signature(timestamp, nonce, encrypted, msg_signature):
        raise HTTPException(status_code=403, detail="invalid wechat signature")
    try:
        xml_body = crypto.decrypt(raw_body.decode("utf-8"), timestamp, nonce)
    except Exception:
        logger.warning("微信公众号消息解密失败", extra={"wechat_mode": "aes"})
        return PlainTextResponse("invalid message", status_code=400)
else:
    if not signature or not verify_signature(
        token=settings.wechat_token,
        timestamp=timestamp,
        nonce=nonce,
        signature=signature,
    ):
        raise HTTPException(status_code=403, detail="invalid wechat signature")
    xml_body = raw_body.decode("utf-8")

message = parse_message(xml_body)
dedupe_payload = encrypted.encode("utf-8") if mode == "aes" else raw_body
key = wechat_dedupe_key(
    message,
    mode=mode,
    timestamp=timestamp,
    nonce=nonce,
    authenticated_payload=dedupe_payload,
)
if not repository.claim_wechat_message(key):
    if message.msg_type == "event":
        return PlainTextResponse("success")
    return wrap_reply(
        render_text_response(message, "问题已收到，请稍后发送「继续」查看结果。"),
        mode,
        timestamp,
        nonce,
    )
```

Map timestamp failures to 403 `stale wechat message`, size failures to 413, and malformed/decryption failures to 400 `invalid message`. The replay claim must occur before subscribe, non-text, help, continue, feedback, limiter, Agent, or pending operations.

- [ ] **Step 7: Make reply mode explicit and prohibit AES-to-plaintext fallback**

Change `wrap_reply(reply_xml, mode, timestamp, nonce)` so only authenticated AES requests receive encrypted replies. If AES reply encryption fails, return a stable 500/empty safe response and log only error type/mode; never return `reply_xml`.

- [ ] **Step 8: Update existing WeChat regression tests to sign fresh requests**

In `tests/test_wechat_agent.py`, replace fixed unsigned POSTs with current timestamps and valid plaintext signatures. In the AES test, extract `<MsgSignature>` from the encrypted envelope and send it as the `msg_signature` query value. Keep GET callback tests unchanged because the approved freshness rule applies to POST only.

Add these pure-protocol tests to `tests/test_wechat_crypto.py`:

```python
def test_signature_helpers_use_constant_time_comparison(self):
    from unittest.mock import patch

    from ai_tutor.integrations.wechat import verify_signature

    crypto = self._make_crypto()
    with patch("ai_tutor.integrations.wechat.hmac.compare_digest", return_value=True) as compare:
        self.assertTrue(verify_signature(token="t", timestamp="1", nonce="n", signature="sig"))
        compare.assert_called_once()
    with patch("ai_tutor.integrations.wechat.hmac.compare_digest", return_value=True) as compare:
        self.assertTrue(crypto.verify_msg_signature("1", "n", "cipher", "sig"))
        compare.assert_called_once()

def test_timestamp_window_boundaries(self):
    from ai_tutor.integrations.wechat import validate_wechat_timestamp

    now = 2_000_000_000
    self.assertEqual(validate_wechat_timestamp(str(now - 300), max_age_seconds=300, now=now), now - 300)
    self.assertEqual(validate_wechat_timestamp(str(now + 300), max_age_seconds=300, now=now), now + 300)
    for value in (str(now - 301), str(now + 301), "invalid"):
        with self.subTest(value=value), self.assertRaises(ValueError):
            validate_wechat_timestamp(value, max_age_seconds=300, now=now)

def test_envelope_and_dedupe_helpers_are_strict_and_deterministic(self):
    from ai_tutor.integrations.wechat import WeChatMessage, parse_wechat_envelope, wechat_dedupe_key

    self.assertEqual(parse_wechat_envelope(b"<xml><Content>x</Content></xml>"), ("plaintext", None))
    self.assertEqual(parse_wechat_envelope(b"<xml><Encrypt>cipher</Encrypt></xml>"), ("aes", "cipher"))
    for body in (b"<xml><Encrypt /></xml>", b"<xml><Encrypt>a</Encrypt><Encrypt>b</Encrypt></xml>", b"<xml>"):
        with self.subTest(body=body), self.assertRaises(ValueError):
            parse_wechat_envelope(body)
    event = WeChatMessage("to", "from", 1, "event", "", event="subscribe")
    first = wechat_dedupe_key(event, mode="plaintext", timestamp="1", nonce="n", authenticated_payload=b"body")
    second = wechat_dedupe_key(event, mode="plaintext", timestamp="1", nonce="n", authenticated_payload=b"body")
    self.assertEqual(first, second)
    self.assertTrue(first.startswith("raw:"))
    variants = {
        first,
        wechat_dedupe_key(event, mode="aes", timestamp="1", nonce="n", authenticated_payload=b"body"),
        wechat_dedupe_key(event, mode="plaintext", timestamp="2", nonce="n", authenticated_payload=b"body"),
        wechat_dedupe_key(event, mode="plaintext", timestamp="1", nonce="other", authenticated_payload=b"body"),
        wechat_dedupe_key(event, mode="plaintext", timestamp="1", nonce="n", authenticated_payload=b"other"),
    }
    self.assertEqual(len(variants), 5)
    message = WeChatMessage("to", "from", 1, "text", "Q", msg_id="123")
    self.assertEqual(
        wechat_dedupe_key(message, mode="plaintext", timestamp="1", nonce="n", authenticated_payload=b"body"),
        "msg:123",
    )
```

Run:

```powershell
conda run -n ass python -m unittest tests.test_wechat_security tests.test_wechat_crypto tests.test_wechat_agent tests.test_repositories tests.test_storage tests.test_api.WechatCallbackTests -v
conda run -n ass python -m unittest discover -s tests -v
```

Expected: signed plaintext/AES paths pass; invalid/stale/oversized/replayed paths fail closed; full backend suite is green.

- [ ] **Step 9: Commit the WeChat boundary**

```powershell
git add .env.example ai_tutor/config.py ai_tutor/integrations/wechat.py ai_tutor/api/routes/wechat.py ai_tutor/persistence/repositories.py tests/test_wechat_security.py tests/test_wechat_crypto.py tests/test_wechat_agent.py tests/test_repositories.py tests/test_storage.py
git commit -m "fix: authenticate WeChat callback dispatch"
```

## Task 6: Redact Unexpected Errors and Add Request IDs

**Files:**
- Create: `ai_tutor/redaction.py`
- Create: `tests/test_error_handling.py`
- Modify: `tests/test_privacy_audit.py`
- Modify: `ai_tutor/observability.py`
- Modify: `ai_tutor/logging_config.py`
- Modify: `ai_tutor/api/middleware.py`
- Modify: `ai_tutor/api/routes/student.py`
- Modify: `ai_tutor/api/routes/materials.py`
- Modify: `ai_tutor/api/routes/health.py`
- Modify: `ai_tutor/agent/graph.py`
- Modify: `ai_tutor/agent/nodes/reasoning.py`
- Modify: `ai_tutor/persistence/repositories.py`
- Modify: `ai_tutor/app.py`

- [ ] **Step 1: Write failing client, log, and checkpoint redaction tests**

Create `tests/test_error_handling.py`. Register both `/boom` and `/api/v1/boom` routes that raise a sentinel containing a Bearer JWT and API key. Use `raise_server_exceptions=False` and assert fixed bodies, one response request ID, and no sentinel in formatted output:

```python
from __future__ import annotations

import unittest

from tests.security_support import SecurityHarness


class ErrorBoundaryTests(unittest.TestCase):
    def test_unhandled_exception_is_generic_and_request_identified(self):
        harness = SecurityHarness.create()
        self.addCleanup(harness.close)

        def boom():
            raise RuntimeError("private-path Bearer aaa.bbb.ccc api_key=top-secret")

        harness.client.app.add_api_route("/boom", boom)
        response = harness.client.get("/boom")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"detail": "internal server error"})
        self.assertRegex(response.headers["x-request-id"], r"^[0-9a-f-]{36}$")
        self.assertNotIn("private-path", response.text)
        self.assertNotIn("top-secret", response.text)

    def test_v1_error_keeps_envelope_without_exception_text(self):
        harness = SecurityHarness.create()
        self.addCleanup(harness.close)

        def boom():
            raise RuntimeError("provider-private-response")

        harness.client.app.add_api_route("/api/v1/boom", boom)
        response = harness.client.get("/api/v1/boom")
        self.assertEqual(
            response.json(),
            {"code": 500, "msg": "error", "data": {"detail": "internal server error"}},
        )
        self.assertNotIn("provider-private-response", response.text)
```

Add these formatter/redactor tests to the same file:

```python
def test_formatter_and_summary_redact_supported_secret_shapes(self):
    import logging

    from ai_tutor.logging_config import JSONFormatter, RedactingFormatter
    from ai_tutor.redaction import sanitized_summary

    sentinel = "Bearer aaa.bbb.ccc sk-private password=hunter2 token=abc api_key=xyz secret=value"
    record = logging.LogRecord("test", logging.ERROR, __file__, 1, sentinel, (), None)
    formatted = JSONFormatter().format(record)
    human_formatted = RedactingFormatter("%(levelname)s %(message)s").format(record)
    summarized = sanitized_summary({"error": sentinel})
    for secret in ("aaa.bbb.ccc", "sk-private", "hunter2", "abc", "xyz", "value"):
        self.assertNotIn(secret, formatted)
        self.assertNotIn(secret, human_formatted)
        self.assertNotIn(secret, summarized)

def test_agent_error_payload_keeps_type_not_exception_text(self):
    from ai_tutor.redaction import sanitized_error

    payload = sanitized_error(RuntimeError("checkpoint-private-sentinel token=raw"))
    self.assertEqual(payload["type"], "RuntimeError")
    self.assertEqual(payload["category"], "internal_error")
    self.assertNotIn("checkpoint-private-sentinel", str(payload))
    self.assertNotIn("raw", str(payload))

def test_readiness_and_known_upstream_errors_are_stable(self):
    from unittest.mock import patch

    harness = SecurityHarness.create(miniprogram_appid="wx-test", miniprogram_secret="secret")
    self.addCleanup(harness.close)
    with patch.object(harness.store, "check_db_connection", return_value=False):
        ready = harness.client.get("/health/ready")
    self.assertEqual(ready.json()["status"], "not_ready")
    self.assertNotIn(str(harness.settings.database_path), ready.text)
    self.assertNotIn(str(harness.settings.upload_dir), ready.text)
    with patch(
        "ai_tutor.integrations.miniprogram.MiniProgramClient.code_to_session",
        side_effect=RuntimeError("provider-secret"),
    ):
        mini = harness.client.post("/api/v1/miniprogram/auth", json={"code": "bad"})
    self.assertEqual(mini.status_code, 502)
    self.assertNotIn("provider-secret", mini.text)
```

Expose `sanitized_error(exc) -> {"type": type(exc).__name__, "category": "internal_error"}` from `ai_tutor/redaction.py` and use that object in graph error lists. Inside the existing `CheckpointManager` context in `tests/test_privacy_audit.py`, force the persistence exception path and then scan both databases:

```python
from unittest.mock import patch

with patch.object(
    repository,
    "log_question",
    side_effect=RuntimeError("checkpoint-private-sentinel token=raw"),
):
    await application.answer(
        "稳定性是什么？",
        user_id=raw_openid,
        thread_id="persist-failure-public-thread",
        channel="wechat",
    )
for database_file in root.glob("*.db*"):
    self.assertNotIn(b"checkpoint-private-sentinel", database_file.read_bytes())
    self.assertNotIn(b"token=raw", database_file.read_bytes())
```

In that same privacy test, exercise LangGraph's actual `ToolNode` error path before the `CheckpointManager` closes. A boolean `handle_tool_errors=True` stores `repr(exc)` in a checkpointed `ToolMessage`, so the regression must invoke a real failing tool rather than testing only `sanitized_error`:

```python
from langchain_core.messages import AIMessage
from langchain_core.tools import tool


@tool
def leaking_tool(query: str) -> str:
    """Raise a sentinel to prove tool failures are sanitized before checkpointing."""
    raise RuntimeError("tool-private-sentinel api_key=raw-tool-secret")


class ToolFailureGateway:
    def __init__(self):
        self.calls = 0

    def invoke(self, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "leaking_tool",
                        "args": {"query": "根轨迹"},
                        "id": "leak-1",
                        "type": "tool_call",
                    }
                ],
            )
        return AIMessage(content="课程资料中未找到明确依据。")

    def summarize(self, messages):
        return ""

    def verify(self, question, answer, evidence):
        return {"passed": True, "issues": [], "needs_repair": False}


failure_graph = build_agent_graph(
    model_gateway=ToolFailureGateway(),
    tools=[leaking_tool],
    store=repository,
    embedding_client=embedding,
    checkpointer=checkpoint_manager.saver,
)
failure_application = AgentApplication(failure_graph, repository, telemetry, settings)
await failure_application.answer(
    "根轨迹工具失败测试",
    user_id=raw_openid,
    thread_id="tool-failure-public-thread",
    channel="wechat",
)
```

Extend the binary scan with both `tool-private-sentinel` and `raw-tool-secret`.

- [ ] **Step 2: Run error tests and verify the current leak**

Run:

```powershell
conda run -n ass python -m unittest tests.test_error_handling tests.test_privacy_audit -v
```

Expected: `/boom` returns the sentinel, request-ID headers are absent, persisted node errors retain raw exception text, and ToolNode checkpoints contain the tool sentinel.

- [ ] **Step 3: Extract a shared redactor and reuse it in telemetry/logging**

Create `ai_tutor/redaction.py` with compiled patterns for Bearer credentials, three-segment JWTs, `sk-` keys, and case-insensitive `password|token|api_key|secret` assignments. Expose:

```python
def redact_sensitive_text(text: str) -> str:
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub(_replacement, redacted)
    return redacted


def sanitized_summary(value: Any, *, max_chars: int = 500) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)
    return redact_sensitive_text(text)[:max_chars]
```

Import `sanitized_summary` into `observability.py`. In `JSONFormatter.format`, redact both `record.getMessage()` and formatted exception text; include `request_id`, `error_type`, and `wechat_mode` in the extra-field allowlist. The human-readable logging path must use a `RedactingFormatter` that passes its final formatted string through `redact_sensitive_text`, so switching `LOG_FORMAT` cannot reintroduce credentials.

- [ ] **Step 4: Generate one server request ID before dispatch**

At the start of the logging middleware, generate `str(uuid.uuid4())`, assign `request.state.request_id`, include it in access-log `extra`, and set `X-Request-ID` on every normal response. Do not trust an arbitrary inbound request-ID.

- [ ] **Step 5: Return a stable global 500 and preserve the API v1 envelope**

Replace the global exception handler with:

```python
@app.exception_handler(Exception)
async def app_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    logging.getLogger("ai_tutor.errors").exception(
        "Unhandled application exception",
        extra={
            "method": request.method,
            "path": request.url.path,
            "request_id": request_id,
            "error_type": type(exc).__name__,
        },
    )
    detail = {"detail": "internal server error"}
    payload = (
        {"code": 500, "msg": "error", "data": detail}
        if request.url.path.startswith("/api/v1/")
        else detail
    )
    return JSONResponse(
        payload,
        status_code=500,
        headers={"X-Request-ID": request_id},
    )
```

Starlette handles unhandled exceptions outside the user middleware stack, so the global handler itself must construct the API v1 envelope; otherwise `/api/v1/boom` bypasses the wrapper. Keep the API v1 wrapping middleware copying `Set-Cookie` and `X-Request-ID` headers for normal and handled responses, and rely on the exact tests above to prevent both bypass and double wrapping.

- [ ] **Step 6: Remove explicit upstream, readiness, material, and checkpoint exception-string leaks**

Add module loggers where needed and replace every current response/persistence use of raw exception text:

```python
# student.py
except RuntimeError:
    logger.warning("Mini Program authentication failed", extra={"error_type": "upstream_failure"})
    raise HTTPException(status_code=502, detail="Mini Program authentication unavailable")

# materials.py
except RuntimeError:
    logger.warning("Material ingestion rejected", extra={"error_type": "ingestion_failure"})
    raise HTTPException(
        status_code=400,
        detail="资料解析失败，请确认文件可提取文本且格式为 PDF/PPTX",
    )

# repositories.py
def check_db_connection(self) -> bool:
    try:
        with self._connection() as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:
        return False

# health.py
if not repository.check_db_connection():
    issues.append("database unavailable")
if not settings.upload_dir.exists():
    issues.append("upload directory unavailable")
elif not os.access(settings.upload_dir, os.W_OK):
    issues.append("upload directory not writable")
```

In both `ai_tutor/agent/graph.py` and `ai_tutor/agent/nodes/reasoning.py`, nest `sanitized_error(exc)` beneath the stable domain type so keys cannot overwrite each other, and never persist `str(exc)`:

```python
errors.append({"type": "question_log_failed", "error": sanitized_error(exc)})
errors.append({"type": "tool_output_invalid", "error": sanitized_error(exc)})
```

Also replace `ToolNode(tools, handle_tool_errors=True)` with a fixed handler. The returned `ToolMessage` itself is checkpointed, so sanitizing only the later `errors` list is insufficient:

```python
def _safe_tool_error(exc: Exception) -> str:
    logger.warning(
        "Agent tool execution failed",
        extra={"error_type": type(exc).__name__},
    )
    return json.dumps(
        {"kind": "tool_error", "error": sanitized_error(exc)},
        ensure_ascii=False,
        sort_keys=True,
    )


builder.add_node("tools", ToolNode(tools, handle_tool_errors=_safe_tool_error))
```

Teach `collect_tool_evidence` to recognize `kind == "tool_error"` and append only its already-sanitized object as `{"type": "tool_execution_failed", "error": ...}`. Never copy a `ToolMessage`'s arbitrary text into the state error payload.

Preserve safe, intentionally public validation messages such as upload-size and supported-format errors, but no database path, provider body, ingestion exception, or node exception may reach an HTTP body, health payload, Agent state, or checkpoint.

- [ ] **Step 7: Run error, privacy, API, and full regression tests**

Run:

```powershell
conda run -n ass python -m unittest tests.test_error_handling tests.test_privacy_audit tests.test_api tests.test_api_contract -v
conda run -n ass python -m unittest discover -s tests -v
```

Expected: stable generic 500 bodies, matching request IDs, redacted formatted errors, no raw persisted exceptions, and a green full suite.

- [ ] **Step 8: Commit error boundaries**

```powershell
git add ai_tutor/redaction.py ai_tutor/observability.py ai_tutor/logging_config.py ai_tutor/api/middleware.py ai_tutor/api/routes/student.py ai_tutor/api/routes/materials.py ai_tutor/api/routes/health.py ai_tutor/agent/graph.py ai_tutor/agent/nodes/reasoning.py ai_tutor/persistence/repositories.py ai_tutor/app.py tests/test_error_handling.py tests/test_privacy_audit.py
git commit -m "fix: redact unexpected application errors"
```

## Task 7: Document Rollout, Monitoring, and Safe Rollback

**Files:**
- Create: `docs/security-boundary-operations.md`
- Modify: `docs/langgraph-operations.md`
- Modify: `README.md`
- Modify: `GOAL.md`

- [ ] **Step 1: Write the security operations runbook**

Create `docs/security-boundary-operations.md` with these exact operational sections:

1. pre-deploy backups for `AI_TUTOR_DB` and `LANGGRAPH_CHECKPOINT_DB` plus checksum verification;
2. all-worker atomic rollout and prohibition on mixed old/new workers;
3. admin re-login because legacy roleless tokens intentionally lose admin rights;
4. NTP requirement for the 300-second WeChat freshness window;
5. `TRUST_PROXY_HEADERS` deployment rule requiring the direct proxy IP in `TRUSTED_PROXY_IPS`;
6. monitoring counters for 401, 403, WeChat signature/stale rejects, 429, Agent calls, and 5xx request IDs;
7. rollback rule: never point old code at old public-thread checkpoints; use a fresh checkpoint database and isolate legacy summaries if old code must be restored;
8. JWT-secret rotation effect on access tokens, anonymous cookies, and all internal thread namespaces.

Use Windows-safe backup examples that resolve explicit database paths and copy them to a timestamped directory without deleting source data.

- [ ] **Step 2: Update public and persistent project documentation**

Update `docs/langgraph-operations.md` so checkpoint/summary/telemetry keys are described as HMAC-derived internal IDs rather than public-ID SHA-256. Link the new runbook from `README.md`.

At the top of `GOAL.md`, add a v1.1 security-boundary milestone with unchecked evidence boxes for:

- role authorization and owner feedback;
- anonymous signed session and dual limits;
- authenticated/replay-safe WeChat POST;
- HMAC LangGraph namespace;
- generic 5xx/request-ID/redaction;
- full backend, Vue, Mini Program, no-key smoke, privacy, and operations evidence.

Do not mark any v1.1 item complete until Task 8 produces its stated evidence.

- [ ] **Step 3: Validate documentation references and configuration names**

Run:

```powershell
rg -n "WECHAT_MAX_BODY_BYTES|WECHAT_MESSAGE_MAX_AGE_SECONDS|TRUST_PROXY_HEADERS|TRUSTED_PROXY_IPS|ai_tutor_anon|anonymous_session|lg:" .env.example README.md GOAL.md docs ai_tutor tests
rg -n "thread.*SHA-256|public.*checkpoint|str\(exc\)" docs README.md ai_tutor
```

Expected: every new configuration appears in code, example environment, and operations docs; stale claims that public thread IDs directly index checkpoints are absent; remaining `str(exc)` uses are proven non-client/non-persisted or removed.

- [ ] **Step 4: Commit security operations documentation**

```powershell
git add docs/security-boundary-operations.md docs/langgraph-operations.md README.md GOAL.md
git commit -m "docs: add security boundary rollout runbook"
```

## Task 8: Run Full Release Verification and Record Evidence

**Files:**
- Modify after evidence: `GOAL.md`
- Modify after evidence: `docs/security-boundary-operations.md`

- [ ] **Step 1: Run the complete backend and focused security suites**

Run:

```powershell
conda run -n ass python -m unittest tests.test_security_primitives tests.test_auth_boundaries tests.test_anonymous_ask tests.test_rate_limit tests.test_thread_namespace tests.test_wechat_security tests.test_error_handling -v
conda run -n ass python -m unittest discover -s tests -v
```

Expected: every focused security case passes and the complete suite reports zero failures/errors. Record the exact test count in `GOAL.md`.

- [ ] **Step 2: Run persisted privacy and source scans**

Run:

```powershell
conda run -n ass python -m unittest tests.test_privacy_audit -v
rg -n "detail=str\(exc\)|JWT validation failed; using request user_id|request\.user_id|payload\.user_id|mark_wechat_seen|expected == (signature|msg_signature)" ai_tutor tests
```

Expected: privacy binary scans pass and the source scan returns no fail-open identity, raw exception response, inverted replay API, or non-constant-time signature pattern.

- [ ] **Step 3: Build Vue and Mini Program production artifacts**

Run `npm run build` from `frontend/`.

Run `npm run build:mp-weixin` from `miniprogram/`.

Expected: Vue Vite/type-check and UniApp Weixin builds exit 0. Existing Sass/dynamic-import warnings may remain; no new error is accepted.

- [ ] **Step 4: Run a no-key real-Uvicorn smoke test**

Create a unique directory below `$env:TEMP`, set explicit `AI_TUTOR_DB`, `LANGGRAPH_CHECKPOINT_DB`, `AI_TUTOR_UPLOAD_DIR`, `JWT_SECRET`, `WECHAT_TOKEN`, and a temporary bcrypt `ADMIN_PASSWORD_HASH`; leave model/embedding API keys empty. Start `conda run -n ass python -m ai_tutor` using `Start-Process -WindowStyle Hidden -PassThru`, poll `/health`, and verify:

- `/health` returns 200;
- `/health/ready` returns 200;
- `/admin` returns 307;
- admin login returns an access token whose claims include `role=admin` and `token_use=access`;
- an anonymous `/api/v1/ask` returns 200 plus `ai_tutor_anon` without trusting payload `user_id`;
- admin `/api/v1/materials` returns 200;
- student/legacy management requests are 403;
- invalid Bearer ask is 401 without `Set-Cookie`;
- signed fresh WeChat plaintext POST returns 200;
- unsigned and stale WeChat POST return 403.

In `finally`, stop only the captured process ID. Resolve the unique smoke directory, verify it remains below `$env:TEMP`, then remove only that directory.

- [ ] **Step 5: Verify diff hygiene and approved-scope coverage**

Run:

```powershell
git diff --check origin/codex/langgraph-agent-core...HEAD
git status --short
rg -n 'str\(exc\)' ai_tutor
rg -n "Dockerfile|docker-compose|GitHub Actions|pgvector|Redis|OAuth" docs/superpowers/plans/2026-08-09-security-boundary-hardening-implementation.md GOAL.md
```

Expected: no whitespace errors, only intentional files are present, the raw-exception scan has no matches, and out-of-scope terms appear only in explicit non-goals or later milestones.

- [ ] **Step 6: Update evidence only after every command succeeds**

Mark the v1.1 `GOAL.md` boxes complete with exact test counts, build exits, smoke statuses, privacy scan result, and commit IDs. Add the verification date and backup/rollback drill result to `docs/security-boundary-operations.md`. Leave a box unchecked if its command lacks fresh successful output.

- [ ] **Step 7: Commit final verification evidence**

```powershell
git add GOAL.md docs/security-boundary-operations.md
git commit -m "docs: record security hardening verification"
```

- [ ] **Step 8: Push and update the existing draft PR**

Push `codex/langgraph-agent-core`, verify the local/remote head SHA match, then update draft PR #1 with:

- the seven security invariants;
- explicit legacy-token/admin re-login migration;
- exact backend test count;
- Vue and Mini Program build results;
- no-key Uvicorn smoke matrix;
- privacy/source-scan evidence;
- rollout and safe rollback link.

Keep the PR draft until its checks and final review are complete.

## Self-Review Checklist

| Approved design requirement | Implemented and proven by |
| --- | --- |
| Security invariants and access-token migration | Tasks 1–2; `test_security_primitives`, full management matrix, owner-feedback tests |
| Anonymous server-owned identity and invalid-Bearer fail closed | Task 3; cookie, invalid/expired Bearer, payload-independence tests |
| Subject/source limits and trusted proxy rule | Task 3; atomic limiter and ASGI source-resolution tests |
| WeChat size, freshness, plaintext/AES signature, replay, no pre-auth side effects | Task 5; pure protocol, HTTP no-side-effect, repository race tests |
| Public/internal LangGraph thread separation | Task 4; service capture, real checkpointer, summary, telemetry, binary privacy tests |
| Generic 5xx, request ID, and sensitive error redaction | Task 6; non-v1/v1 response, formatter, persisted-error tests |
| Compatibility, rollout, rollback, and monitoring | Tasks 7–8; runbook, no-key smoke, Vue/Mini Program builds, PR evidence |
| Non-goals remain excluded | Locked scope, Task 8 diff/scope scan |

- [x] Every requirement in design sections 4–12 maps to at least one task and one verification command.
- [x] Only fully roleless legacy tokens retain student access; no legacy token can satisfy `require_admin`.
- [x] Invalid Bearer requests terminate before cookie creation, limiter writes, Agent calls, or persistence.
- [x] Anonymous payload `user_id` remains accepted by Pydantic but never read as identity.
- [x] Both subject and source rate-limit keys are hashed and checked atomically.
- [x] WeChat reads are bounded and signature/freshness checks precede business identity parsing and every side effect.
- [x] AES replies never fall back to plaintext.
- [x] Public thread IDs remain external only; internal HMAC IDs own checkpoints, summaries, and telemetry.
- [x] Generic 5xx responses are fixed and request identified; shared redaction covers logs, telemetry, and persisted node errors.
- [x] No schema migration, new external service, or external API key is required.
- [x] Each task reaches a green targeted/full checkpoint and commits exact paths only.

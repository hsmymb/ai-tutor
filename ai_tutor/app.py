from __future__ import annotations

import concurrent.futures
import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import base64
import secrets

import bcrypt as _bcrypt
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from pydantic import BaseModel
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from .config import Settings
from .embeddings import EmbeddingClient, default_embedding_client
from .ingestion import ingest_material
from .llm import LLMClient, default_llm_client
from .rag import RagService
from .storage import SQLiteStore
from .wechat import compact_wechat_answer, help_text, parse_message, render_text_response, verify_signature


class AskRequest(BaseModel):
    question: str
    user_id: str = "api-user"


class LoginRequest(BaseModel):
    username: str
    password: str



# ── JWT utilities ──────────────────────────────────────────

def create_access_token(data: dict, secret: str, expires_delta: timedelta = timedelta(hours=24)) -> str:
    to_encode = data.copy()
    to_encode["exp"] = datetime.now(timezone.utc) + expires_delta
    return jwt.encode(to_encode, secret, algorithm="HS256")


def verify_access_token(token: str, secret: str) -> dict:
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ── App factory ────────────────────────────────────────────

def create_app(
    *,
    settings: Settings | None = None,
    store: SQLiteStore | None = None,
    embedding_client: EmbeddingClient | None = None,
    llm_client: LLMClient | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    store = store or SQLiteStore(settings.database_path)
    embedding_client = embedding_client or default_embedding_client()
    llm_client = llm_client or default_llm_client()
    rag_service = RagService(store=store, embedding_client=embedding_client, llm_client=llm_client)
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
    oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

    # ── Auth helpers ──────────────────────────────────────

    def check_admin_auth(request: Request):
        if not settings.admin_password_hash:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Admin auth not configured")
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Basic "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Basic"},
            )
        try:
            decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
            username, _, password = decoded.partition(":")
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
                headers={"WWW-Authenticate": "Basic"},
            )
        correct_user = secrets.compare_digest(username, settings.admin_username)
        correct_pass = _bcrypt.checkpw(
            password.encode("utf-8"),
            settings.admin_password_hash.encode("utf-8"),
        )
        if not (correct_user and correct_pass):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Bad credentials",
                headers={"WWW-Authenticate": "Basic"},
            )

    async def get_current_user(request: Request, token: str | None = Depends(oauth2_scheme)):
        # Support both "Bearer xxx" (standard) and raw token (Art Design Pro template)
        jwt_token = token
        if not jwt_token:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                jwt_token = auth_header[7:]
            elif auth_header:
                jwt_token = auth_header
        if not jwt_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )
        payload = verify_access_token(jwt_token, settings.jwt_secret)
        return payload

    # ── App setup ─────────────────────────────────────────

    app = FastAPI(title="AI智控 - 自动控制原理答疑助手", version="0.2.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://localhost:5174", "http://localhost:5175", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def wrap_api_v1_responses(request: Request, call_next):
        """Wrap /api/v1/* JSON responses in { code, msg, data } for the Art Design Pro frontend."""
        response = await call_next(request)
        path = request.url.path
        if not (path.startswith("/api/v1/") and response.headers.get("content-type", "").startswith("application/json")):
            return response
        body = b""
        async for chunk in response.body_iterator:  # type: ignore[attr-defined]
            body += chunk if isinstance(chunk, bytes) else chunk.encode()
        try:
            original = json.loads(body)
        except (ValueError, TypeError):
            original = body.decode("utf-8", errors="replace")
        wrapped = json.dumps({"code": 200, "msg": "success", "data": original}, ensure_ascii=False)
        headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-encoding", "transfer-encoding")}
        return Response(content=wrapped, status_code=response.status_code, headers=headers, media_type="application/json")

    template_dir = Path(__file__).parent / "templates"
    static_dir = Path(__file__).parent / "static"
    templates = Jinja2Templates(directory=str(template_dir))
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.on_event("startup")
    def startup() -> None:
        store.initialize()
        settings.upload_dir.mkdir(parents=True, exist_ok=True)

    # ── Health ────────────────────────────────────────────

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # ── WeChat callback (unchanged) ───────────────────────

    @app.get("/wechat/callback")
    def wechat_verify(signature: str, timestamp: str, nonce: str, echostr: str) -> PlainTextResponse:
        if not verify_signature(
            token=settings.wechat_token,
            timestamp=timestamp,
            nonce=nonce,
            signature=signature,
        ):
            raise HTTPException(status_code=403, detail="invalid wechat signature")
        return PlainTextResponse(echostr)

    @app.post("/wechat/callback")
    async def wechat_callback(request: Request) -> Response:
        message = parse_message((await request.body()).decode("utf-8"))
        if message.msg_type != "text":
            return Response(render_text_response(message, "目前仅支持文本问题。发送「帮助」查看用法。"), media_type="application/xml")
        if store.mark_wechat_seen(message.msg_id):
            return Response(render_text_response(message, "问题已收到，请稍后发送「继续」查看结果。"), media_type="application/xml")

        content = message.content.strip()
        if content in {"帮助", "help", "Help", "HELP"}:
            return Response(render_text_response(message, help_text()), media_type="application/xml")
        if content == "继续":
            pending = store.latest_pending_answer(message.from_user)
            answer = pending["answer"] if pending else "暂无可继续查看的答案。你可以直接发送新的课程问题。"
            return Response(render_text_response(message, answer), media_type="application/xml")
        if content in {"反馈 有用", "有用", "反馈有用"}:
            question_id = store.get_last_question_id(message.from_user)
            if question_id:
                store.record_feedback(question_id, useful=True)
            return Response(render_text_response(message, "收到反馈，谢谢。"), media_type="application/xml")
        if content in {"反馈 没用", "没用", "反馈没用"}:
            question_id = store.get_last_question_id(message.from_user)
            if question_id:
                store.record_feedback(question_id, useful=False)
            return Response(render_text_response(message, "收到反馈，我会把这类问题列入老师复核清单。"), media_type="application/xml")

        future = executor.submit(rag_service.answer, content, user_id=message.from_user)
        try:
            result = future.result(timeout=settings.wechat_sync_timeout_seconds)
            full_answer = result.answer
            compact_answer = compact_wechat_answer(full_answer, max_chars=settings.wechat_answer_max_chars)
            if compact_answer != full_answer:
                store.cache_pending_answer(message.from_user, content, result.as_dict())
            return Response(render_text_response(message, compact_answer), media_type="application/xml")
        except concurrent.futures.TimeoutError:
            future.add_done_callback(
                lambda done: store.cache_pending_answer(message.from_user, content, done.result().as_dict())
            )
            return Response(
                render_text_response(message, "已收到问题，正在结合课程资料生成答案。稍后发送「继续」查看结果。"),
                media_type="application/xml",
            )

    # ── Public API ────────────────────────────────────────

    @app.post("/api/v1/ask")
    def api_ask(payload: AskRequest) -> dict[str, Any]:
        result = rag_service.answer(payload.question, user_id=payload.user_id)
        return result.as_dict()

    # ── Template-compatible API (Art Design Pro) ──────────
    # These endpoints return { code, msg, data } format expected by the frontend.

    @app.post("/api/auth/login")
    async def template_login(request: Request) -> dict[str, Any]:
        body = await request.json()
        username = body.get("userName", "")
        password = body.get("password", "")
        if not settings.admin_password_hash:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Admin auth not configured")
        correct_user = secrets.compare_digest(username, settings.admin_username)
        correct_pass = _bcrypt.checkpw(
            password.encode("utf-8"),
            settings.admin_password_hash.encode("utf-8"),
        )
        if not (correct_user and correct_pass):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password")
        token = create_access_token({"sub": username}, settings.jwt_secret)
        return {"code": 200, "msg": "success", "data": {"token": token, "refreshToken": token}}

    @app.get("/api/user/info")
    async def template_user_info(token_data: dict = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "code": 200,
            "msg": "success",
            "data": {
                "buttons": [],
                "roles": ["R_SUPER"],
                "userId": 1,
                "userName": token_data.get("sub", "admin"),
                "email": "admin@example.com",
                "avatar": "",
            },
        }

    @app.get("/api/v3/system/menus")
    async def template_menus() -> dict[str, Any]:
        """Return empty menu list — frontend uses frontend mode (route modules)."""
        return {"code": 200, "msg": "success", "data": []}

    # ── API v1: Auth ──────────────────────────────────────

    @app.post("/api/v1/auth/login")
    async def api_login(payload: LoginRequest) -> dict[str, Any]:
        if not settings.admin_password_hash:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Admin auth not configured")
        correct_user = secrets.compare_digest(payload.username, settings.admin_username)
        correct_pass = _bcrypt.checkpw(
            payload.password.encode("utf-8"),
            settings.admin_password_hash.encode("utf-8"),
        )
        if not (correct_user and correct_pass):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password")
        token = create_access_token({"sub": payload.username}, settings.jwt_secret)
        return {"access_token": token, "token_type": "bearer"}

    # ── API v1: Dashboard ─────────────────────────────────

    @app.get("/api/v1/dashboard/stats")
    def api_dashboard_stats(
        user: dict = Depends(get_current_user),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = None,
    ) -> dict[str, Any]:
        return store.analytics(date_from=from_, date_to=to)

    @app.get("/api/v1/dashboard/trends")
    def api_dashboard_trends(
        user: dict = Depends(get_current_user),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = None,
    ) -> list[dict[str, Any]]:
        return store.daily_trends(date_from=from_, date_to=to)

    @app.get("/api/v1/dashboard/students")
    def api_dashboard_students(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.student_overview()

    @app.get("/api/v1/dashboard/students/{user_hash}")
    def api_dashboard_student_detail(user_hash: str, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        detail = store.student_detail(user_hash)
        if not detail:
            raise HTTPException(status_code=404, detail="Student not found")
        return detail

    @app.get("/api/v1/dashboard/heatmap")
    def api_dashboard_heatmap(user: dict = Depends(get_current_user)) -> dict[str, Any]:
        return store.topic_heatmap()

    @app.get("/api/v1/dashboard/time-dist")
    def api_dashboard_time_dist(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.time_distribution()

    @app.get("/api/v1/dashboard/warnings")
    def api_dashboard_warnings(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.struggling_students()

    # ── API v1: Review ────────────────────────────────────

    @app.get("/api/v1/review/unanswered")
    def api_review_unanswered(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.unanswered()

    # ── API v1: Materials ─────────────────────────────────

    @app.post("/api/v1/materials")
    async def api_upload_material(request: Request, user: dict = Depends(get_current_user)) -> JSONResponse:
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            payload = await request.json()
            path = Path(payload["path"]).expanduser()
            if not path.exists():
                raise HTTPException(status_code=404, detail=f"material path not found: {path}")
            material_name = payload.get("name") or path.stem
        else:
            filename = request.headers.get("x-filename")
            if not filename:
                raise HTTPException(status_code=400, detail="Provide X-Filename header or JSON body with path.")
            safe_name = Path(unquote(filename)).name
            path = settings.upload_dir / safe_name
            path.write_bytes(await request.body())
            material_name = unquote(request.headers.get("x-material-name") or Path(safe_name).stem)
        try:
            result = ingest_material(store=store, embedding_client=embedding_client, path=path, name=material_name)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(result)

    @app.get("/api/v1/materials")
    def api_list_materials(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.list_materials()

    @app.get("/api/v1/materials/{material_id}/chunks")
    def api_list_chunks(material_id: int, user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.list_chunks(material_id)

    @app.delete("/api/v1/materials/{material_id}")
    def api_delete_material(material_id: int, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        deleted = store.delete_material(material_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Material not found")
        return {"deleted": True, "material_id": material_id}

    # ── API v1: Export ────────────────────────────────────

    @app.get("/api/v1/export/students.csv")
    def api_export_students_csv(user: dict = Depends(get_current_user)) -> Response:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["用户哈希", "提问总数", "首次提问", "最近提问", "低置信比例%", "负反馈比例%", "最常问话题"])
        for s in store.student_overview():
            writer.writerow([s["user_hash"], s["total_questions"], s["first_ask"], s["last_ask"],
                             s["low_confidence_pct"], s["bad_feedback_pct"], s["top_topic"]])
        return Response(content=output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=students.csv"})

    @app.get("/api/v1/export/questions.csv")
    def api_export_questions_csv(user: dict = Depends(get_current_user)) -> Response:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["用户哈希", "问题", "知识点", "置信度", "反馈", "时间"])
        with store._connection() as conn:
            rows = conn.execute(
                "SELECT user_id_hash, question, topic, confidence, feedback, created_at FROM questions ORDER BY created_at DESC"
            ).fetchall()
        for r in rows:
            writer.writerow([r["user_id_hash"][:12], r["question"], r["topic"],
                             r["confidence"], r["feedback"] or "", r["created_at"]])
        return Response(content=output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=questions.csv"})

    # ── Legacy admin routes (Basic Auth, Jinja2 fallback) ─

    @app.get("/admin", response_class=HTMLResponse)
    def admin_home(request: Request) -> HTMLResponse:
        check_admin_auth(request)
        return templates.TemplateResponse("admin.html", {"request": request})

    @app.post("/admin/materials")
    async def admin_upload_material(request: Request) -> JSONResponse:
        check_admin_auth(request)
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            payload = await request.json()
            path = Path(payload["path"]).expanduser()
            if not path.exists():
                raise HTTPException(status_code=404, detail=f"material path not found: {path}")
            material_name = payload.get("name") or path.stem
        else:
            filename = request.headers.get("x-filename")
            if not filename:
                raise HTTPException(status_code=400, detail="Provide X-Filename header or JSON body with path.")
            safe_name = Path(unquote(filename)).name
            path = settings.upload_dir / safe_name
            path.write_bytes(await request.body())
            material_name = unquote(request.headers.get("x-material-name") or Path(safe_name).stem)
        try:
            result = ingest_material(store=store, embedding_client=embedding_client, path=path, name=material_name)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(result)

    @app.get("/admin/materials")
    def admin_list_materials(request: Request) -> list[dict[str, Any]]:
        check_admin_auth(request)
        return store.list_materials()

    @app.get("/admin/materials/{material_id}/chunks")
    def admin_list_chunks(request: Request, material_id: int) -> list[dict[str, Any]]:
        check_admin_auth(request)
        return store.list_chunks(material_id)

    @app.delete("/admin/materials/{material_id}")
    def admin_delete_material(request: Request, material_id: int) -> dict[str, Any]:
        check_admin_auth(request)
        deleted = store.delete_material(material_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Material not found")
        return {"deleted": True, "material_id": material_id}

    @app.get("/admin/analytics")
    def admin_analytics(
        request: Request,
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = None,
    ) -> dict[str, Any]:
        check_admin_auth(request)
        return store.analytics(date_from=from_, date_to=to)

    @app.get("/admin/review/unanswered")
    def admin_unanswered(request: Request) -> list[dict[str, Any]]:
        check_admin_auth(request)
        return store.unanswered()

    @app.get("/admin/export/analytics.json")
    def admin_export_analytics(request: Request) -> JSONResponse:
        check_admin_auth(request)
        return JSONResponse(store.analytics())

    @app.get("/admin/analytics/students")
    def admin_students(request: Request) -> list[dict[str, Any]]:
        check_admin_auth(request)
        return store.student_overview()

    @app.get("/admin/analytics/students/{user_hash}")
    def admin_student_detail(request: Request, user_hash: str) -> dict[str, Any]:
        check_admin_auth(request)
        detail = store.student_detail(user_hash)
        if not detail:
            raise HTTPException(status_code=404, detail="Student not found")
        return detail

    @app.get("/admin/analytics/trends")
    def admin_trends(
        request: Request,
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = None,
    ) -> list[dict[str, Any]]:
        check_admin_auth(request)
        return store.daily_trends(date_from=from_, date_to=to)

    @app.get("/admin/analytics/topic-heatmap")
    def admin_topic_heatmap(request: Request) -> dict[str, Any]:
        check_admin_auth(request)
        return store.topic_heatmap()

    @app.get("/admin/analytics/time-distribution")
    def admin_time_distribution(request: Request) -> list[dict[str, Any]]:
        check_admin_auth(request)
        return store.time_distribution()

    @app.get("/admin/analytics/warnings")
    def admin_warnings(request: Request) -> list[dict[str, Any]]:
        check_admin_auth(request)
        return store.struggling_students()

    @app.get("/admin/export/students.csv")
    def admin_export_students_csv(request: Request) -> Response:
        check_admin_auth(request)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["用户哈希", "提问总数", "首次提问", "最近提问", "低置信比例%", "负反馈比例%", "最常问话题"])
        for s in store.student_overview():
            writer.writerow([s["user_hash"], s["total_questions"], s["first_ask"], s["last_ask"],
                             s["low_confidence_pct"], s["bad_feedback_pct"], s["top_topic"]])
        return Response(content=output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=students.csv"})

    @app.get("/admin/export/questions.csv")
    def admin_export_questions_csv(request: Request) -> Response:
        check_admin_auth(request)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["用户哈希", "问题", "知识点", "置信度", "反馈", "时间"])
        with store._connection() as conn:
            rows = conn.execute(
                "SELECT user_id_hash, question, topic, confidence, feedback, created_at FROM questions ORDER BY created_at DESC"
            ).fetchall()
        for r in rows:
            writer.writerow([r["user_id_hash"][:12], r["question"], r["topic"],
                             r["confidence"], r["feedback"] or "", r["created_at"]])
        return Response(content=output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=questions.csv"})

    @app.exception_handler(Exception)
    async def app_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=500)

    return app


app = create_app()

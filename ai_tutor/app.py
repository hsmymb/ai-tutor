from __future__ import annotations

import asyncio
import csv
import io
import json
import logging as _logging
import os
import time
from contextlib import asynccontextmanager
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
from langgraph.checkpoint.memory import MemorySaver
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from .agent.graph import build_agent_graph
from .agent.service import AgentApplication
from .agent.tools import build_course_retrieval_tool, build_runtime_memory_recall_tool, control_math
from .api.dependencies import create_access_token, verify_access_token
from .api.routes.ask import create_ask_router
from .api.schemas import LoginRequest
from .config import Settings
from .integrations.llm import DeterministicModelGateway, ModelGateway, default_model_gateway
from .observability import TelemetryRecorder
from .persistence.checkpoints import CheckpointManager
from .retrieval.embeddings import EmbeddingClient, default_embedding_client
from .retrieval.ingestion import ingest_material
from .retrieval.service import RetrievalService
from .llm import LLMClient, default_llm_client
from .storage import SQLiteStore, user_hash
from .integrations.wechat import WeChatCrypto, compact_wechat_answer, help_text, parse_message, render_text_response, verify_signature
from .integrations.miniprogram import MiniProgramClient


# ── App factory ────────────────────────────────────────────

def create_app(
    *,
    settings: Settings | None = None,
    store: SQLiteStore | None = None,
    embedding_client: EmbeddingClient | None = None,
    llm_client: LLMClient | None = None,
    model_gateway: ModelGateway | None = None,
    agent_application: AgentApplication | Any | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    store = store or SQLiteStore(settings.database_path)
    embedding_client = embedding_client or default_embedding_client()
    supplied_llm_client = llm_client is not None
    llm_client = llm_client or default_llm_client()
    retrieval_service = RetrievalService(
        store=store,
        embedding_client=embedding_client,
        confidence_threshold=settings.confidence_threshold,
        topic_boost=settings.topic_boost,
    )
    gateway = model_gateway or (
        DeterministicModelGateway() if supplied_llm_client else default_model_gateway()
    )
    telemetry = TelemetryRecorder(store)

    def _build_agent_application(checkpointer: Any) -> AgentApplication:
        tools = [
            build_course_retrieval_tool(retrieval_service),
            control_math,
            build_runtime_memory_recall_tool(store, decay_rate=settings.memory_decay_rate),
        ]
        graph = build_agent_graph(
            model_gateway=gateway,
            tools=tools,
            store=store,
            embedding_client=embedding_client,
            checkpointer=checkpointer,
            max_tool_steps=settings.max_tool_steps,
            max_repairs=settings.max_repairs,
            recent_turns=settings.recent_turns,
        )
        return AgentApplication(graph, store, telemetry, settings)

    injected_agent_application = agent_application is not None
    agent_holder = {"application": agent_application or _build_agent_application(MemorySaver())}
    checkpoint_manager = CheckpointManager(settings.checkpoint_path)
    background_tasks: set[asyncio.Task[Any]] = set()

    def _safe_upload_path(raw_path: str) -> Path:
        """校验路径必须在 upload_dir 内，防止路径穿越攻击。"""
        resolved = Path(raw_path).expanduser().resolve()
        upload_root = settings.upload_dir.resolve()
        if not str(resolved).startswith(str(upload_root) + os.sep) and resolved != upload_root:
            raise HTTPException(status_code=403, detail="路径不在允许的上传目录内")
        return resolved

    # ── SQLite-backed rate limiter (shared across workers) ──
    def _init_rate_limit_table():
        import sqlite3 as _sqlite3
        settings.database_path.parent.mkdir(parents=True, exist_ok=True)
        conn = _sqlite3.connect(str(settings.database_path))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS rate_limit ("
                "  key TEXT NOT NULL,"
                "  ts REAL NOT NULL"
                ")"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_rl_key_ts ON rate_limit(key, ts)")
            conn.commit()
        finally:
            conn.close()
    _init_rate_limit_table()

    def _check_rate_limit(key: str) -> None:
        """检查速率限制（SQLite 共享存储），超出则抛出 429。"""
        import sqlite3 as _sqlite3
        now = time.monotonic()
        cutoff = now - settings.rate_limit_window_seconds
        conn = _sqlite3.connect(str(settings.database_path))
        try:
            conn.execute("DELETE FROM rate_limit WHERE key = ? AND ts < ?", (key, cutoff))
            row = conn.execute("SELECT COUNT(*) AS n FROM rate_limit WHERE key = ?", (key,)).fetchone()
            if row[0] >= settings.rate_limit_max_requests:
                raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
            conn.execute("INSERT INTO rate_limit (key, ts) VALUES (?, ?)", (key, now))
            conn.commit()
        finally:
            conn.close()

    miniprogram_client = MiniProgramClient(
        appid=settings.miniprogram_appid,
        secret=settings.miniprogram_secret,
    ) if settings.miniprogram_appid else None
    wechat_crypto = WeChatCrypto(
        token=settings.wechat_token,
        encoding_aes_key=settings.wechat_encoding_aes_key,
        appid=settings.wechat_appid,
    ) if settings.wechat_encoding_aes_key and settings.wechat_appid else None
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
        except Exception as exc:
            _logging.getLogger("ai_tutor.auth").debug("Basic Auth 解码失败: %s", exc)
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

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # startup
        store.initialize()
        store.cleanup_expired()
        settings.upload_dir.mkdir(parents=True, exist_ok=True)

        logger = _logging.getLogger("ai_tutor.startup")
        logger.info("AI智控 v0.3.0 启动中...")
        logger.info("  数据库: %s", settings.database_path)
        logger.info("  上传目录: %s", settings.upload_dir)

        is_production = os.getenv("ENV", "development").lower() == "production"
        warnings: list[str] = []
        fatal: list[str] = []
        if settings.jwt_secret in ("change-me-jwt-secret", ""):
            if is_production:
                fatal.append("JWT_SECRET 使用默认值，生产环境必须设置强密钥")
            else:
                warnings.append("JWT_SECRET 使用默认值，请在 .env 中设置强密钥")
        if settings.wechat_token == "change-me":
            warnings.append("WECHAT_TOKEN 使用默认值，请在 .env 中配置公众号 Token")
        if not settings.miniprogram_appid:
            warnings.append("小程序未配置：MINIPROGRAM_APPID 为空，小程序登录功能不可用")
        if not settings.admin_password_hash:
            if is_production:
                fatal.append("管理员密码未配置：ADMIN_PASSWORD_HASH 为空")
            else:
                warnings.append("管理员密码未配置：ADMIN_PASSWORD_HASH 为空")

        if warnings:
            logger.warning("启动检查发现以下问题：")
            for w in warnings:
                logger.warning("  ⚠ %s", w)
        if fatal:
            logger.error("启动检查发现致命问题：")
            for f in fatal:
                logger.error("  ✗ %s", f)
            raise RuntimeError("配置校验失败，请修复上述致命问题后重试")
        if not warnings:
            logger.info("  所有配置项检查通过 ✓")

        checkpoint_started = False
        if not injected_agent_application:
            await checkpoint_manager.__aenter__()
            checkpoint_started = True
            agent_holder["application"] = _build_agent_application(checkpoint_manager.saver)

        try:
            yield
        finally:
            # shutdown
            for task in background_tasks:
                task.cancel()
            if checkpoint_started:
                await checkpoint_manager.__aexit__(None, None, None)
            store.close()

    app = FastAPI(title="AI智控 - 自动控制原理答疑助手", version="0.3.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _req_logger = _logging.getLogger("ai_tutor.access")

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        """记录每个请求的方法、路径、状态码和耗时。"""
        start = time.monotonic()
        response = await call_next(request)
        duration_ms = round((time.monotonic() - start) * 1000, 1)
        # 跳过静态资源和健康检查的噪音日志
        path = request.url.path
        if not (path.startswith("/static") or path == "/health"):
            _req_logger.info(
                "%s %s → %s (%sms)",
                request.method, path, response.status_code, duration_ms,
                extra={"method": request.method, "path": path, "status": response.status_code, "duration_ms": duration_ms},
            )
        return response

    @app.middleware("http")
    async def wrap_api_v1_responses(request: Request, call_next):
        """Wrap /api/v1/* JSON responses in { code, msg, data } for the Art Design Pro frontend."""
        response = await call_next(request)
        path = request.url.path
        if not (path.startswith("/api/v1/") and response.headers.get("content-type", "").startswith("application/json")):
            return response
        # Read the response body
        body = b""
        async for chunk in response.body_iterator:  # type: ignore[attr-defined]
            body += chunk if isinstance(chunk, bytes) else chunk.encode()
        try:
            original = json.loads(body)
        except (ValueError, TypeError):
            return Response(content=body, status_code=response.status_code,
                            headers={k: v for k, v in response.headers.items()
                                     if k.lower() not in ("content-length", "content-encoding", "transfer-encoding")},
                            media_type="application/json")
        # Skip if already wrapped in { code, msg, data } format
        if isinstance(original, dict) and "code" in original and "msg" in original and "data" in original:
            return Response(content=body, status_code=response.status_code,
                            headers={k: v for k, v in response.headers.items()
                                     if k.lower() not in ("content-length", "content-encoding", "transfer-encoding")},
                            media_type="application/json")
        status_code = response.status_code
        msg = "success" if 200 <= status_code < 300 else "error"
        wrapped = json.dumps({"code": status_code, "msg": msg, "data": original}, ensure_ascii=False)
        headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-encoding", "transfer-encoding")}
        return Response(content=wrapped, status_code=response.status_code, headers=headers, media_type="application/json")

    template_dir = Path(__file__).parent / "templates"
    static_dir = Path(__file__).parent / "static"
    templates = Jinja2Templates(directory=str(template_dir))
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # ── Health ────────────────────────────────────────────

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    def health_ready() -> dict[str, Any]:
        """检查数据库连通性和上传目录可写性。"""
        issues: list[str] = []
        db_err = store.check_db_connection()
        if db_err:
            issues.append(f"database: {db_err}")
        upload_dir = settings.upload_dir
        if not upload_dir.exists():
            issues.append(f"upload_dir not found: {upload_dir}")
        elif not os.access(upload_dir, os.W_OK):
            issues.append(f"upload_dir not writable: {upload_dir}")
        if issues:
            return {"status": "not_ready", "issues": issues}
        return {"status": "ready", "database": "ok", "upload_dir": "ok"}

    # ── WeChat callback ───────────────────────────────

    def _wrap_wechat_reply(reply_xml: str, timestamp: str, nonce: str, msg_signature: str) -> Response:
        """包装微信回复，安全模式下加密。"""
        if wechat_crypto and timestamp and nonce:
            try:
                encrypted = wechat_crypto.encrypt(reply_xml, timestamp, nonce)
                return Response(encrypted, media_type="application/xml")
            except Exception:
                pass
        return Response(reply_xml, media_type="application/xml")

    @app.get("/wechat/ping")
    def wechat_ping() -> PlainTextResponse:
        return PlainTextResponse("pong")

    @app.get("/wechat/callback")
    def wechat_verify(signature: str, timestamp: str, nonce: str, echostr: str) -> PlainTextResponse:
        _logging.getLogger("ai_tutor.wechat").info(
            "WeChat verify: sig=%s ts=%s nonce=%s", signature[:8], timestamp, nonce,
        )
        if not verify_signature(
            token=settings.wechat_token,
            timestamp=timestamp,
            nonce=nonce,
            signature=signature,
        ):
            raise HTTPException(status_code=403, detail="invalid wechat signature")
        return PlainTextResponse(echostr)

    @app.post("/wechat/callback")
    async def wechat_callback(
        request: Request,
        timestamp: str = "",
        nonce: str = "",
        msg_signature: str = "",
    ) -> Response:
        raw_body = (await request.body()).decode("utf-8")
        _logger = _logging.getLogger("ai_tutor.wechat")

        # 安全模式：检测加密消息并解密
        if wechat_crypto and "<Encrypt>" in raw_body:
            _logger.debug("收到加密消息，解密中...")
            try:
                xml_body = wechat_crypto.decrypt(raw_body, timestamp, nonce)
            except Exception as exc:
                _logger.warning("消息解密失败: %s", exc)
                return PlainTextResponse("invalid message", status_code=400)
        else:
            xml_body = raw_body

        message = parse_message(xml_body)
        if message.msg_type == "event" and message.event.lower() == "subscribe":
            welcome = (
                "欢迎关注 AI智控！\n\n"
                "我是《自动控制原理》AI 答疑助手，你可以直接发送课程问题，如：\n"
                "• 根轨迹怎么画？\n"
                "• 劳斯判据怎么用？\n"
                "• 什么是频域裕度？\n\n"
                "发送「帮助」查看完整功能。"
            )
            reply_xml = render_text_response(message, welcome)
            return _wrap_wechat_reply(reply_xml, timestamp, nonce, msg_signature)
        if message.msg_type != "text":
            reply_xml = render_text_response(message, "目前仅支持文本问题。发送「帮助」查看用法。")
            return _wrap_wechat_reply(reply_xml, timestamp, nonce, msg_signature)

        if store.mark_wechat_seen(message.msg_id):
            reply_xml = render_text_response(message, "问题已收到，请稍后发送「继续」查看结果。")
            return _wrap_wechat_reply(reply_xml, timestamp, nonce, msg_signature)

        content = message.content.strip()
        if content in {"帮助", "help", "Help", "HELP"}:
            return _wrap_wechat_reply(render_text_response(message, help_text()), timestamp, nonce, msg_signature)
        if content == "继续":
            pending = store.latest_pending_answer(message.from_user)
            if pending:
                answer = compact_wechat_answer(pending["answer"], max_chars=2000)
            else:
                answer = "暂无可继续查看的答案。你可以直接发送新的课程问题。"
            return _wrap_wechat_reply(render_text_response(message, answer), timestamp, nonce, msg_signature)
        if content in {"反馈 有用", "有用", "反馈有用"}:
            question_id = store.get_last_question_id(message.from_user)
            if question_id:
                store.record_feedback(question_id, useful=True)
            return _wrap_wechat_reply(render_text_response(message, "收到反馈，谢谢。"), timestamp, nonce, msg_signature)
        if content in {"反馈 没用", "没用", "反馈没用"}:
            question_id = store.get_last_question_id(message.from_user)
            if question_id:
                store.record_feedback(question_id, useful=False)
            return _wrap_wechat_reply(render_text_response(message, "收到反馈，我会把这类问题列入老师复核清单。"), timestamp, nonce, msg_signature)

        # 速率限制：每用户每分钟最多 20 次
        try:
            _check_rate_limit(f"wechat:{message.from_user}")
        except HTTPException:
            return _wrap_wechat_reply(render_text_response(message, "提问太频繁了，请稍等一会儿再试。"), timestamp, nonce, msg_signature)

        thread_id = f"wechat:{user_hash(message.from_user)}"
        task = asyncio.create_task(
            agent_holder["application"].answer(
                content,
                user_id=message.from_user,
                thread_id=thread_id,
                channel="wechat",
            )
        )
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)
        try:
            result = await asyncio.wait_for(
                asyncio.shield(task),
                timeout=settings.wechat_sync_timeout_seconds,
            )
            full_answer = result.answer
            compact_answer = compact_wechat_answer(full_answer, max_chars=settings.wechat_answer_max_chars)
            if compact_answer != full_answer:
                store.cache_pending_answer(message.from_user, content, result.as_dict())
            return _wrap_wechat_reply(render_text_response(message, compact_answer), timestamp, nonce, msg_signature)
        except asyncio.TimeoutError:
            def cache_background_result(done: asyncio.Task[Any]) -> None:
                try:
                    payload = done.result().as_dict()
                except asyncio.CancelledError:
                    return
                except Exception:
                    _logger.exception("微信公众号后台问答失败")
                    payload = {
                        "answer": "本次回答暂时无法完成，请稍后重新提问。",
                        "topic": "unknown",
                        "confidence": "low",
                        "answered_from_materials": False,
                        "sources": [],
                        "thread_id": thread_id,
                    }
                store.cache_pending_answer(message.from_user, content, payload)

            task.add_done_callback(cache_background_result)
            return _wrap_wechat_reply(
                render_text_response(message, "已收到问题，正在结合课程资料生成答案。稍后发送「继续」查看结果。"),
                timestamp, nonce, msg_signature,
            )
        except Exception:
            _logger.exception("微信公众号同步问答失败")
            return _wrap_wechat_reply(
                render_text_response(message, "本次回答暂时无法完成，请稍后重新提问。"),
                timestamp, nonce, msg_signature,
            )

    # ── Public API ────────────────────────────────────────

    app.include_router(
        create_ask_router(
            get_agent_application=lambda: agent_holder["application"],
            oauth2_scheme=oauth2_scheme,
            jwt_secret=settings.jwt_secret,
            check_rate_limit=_check_rate_limit,
        )
    )

    @app.get("/api/v1/similar-questions")
    def api_similar_questions(
        question_id: int = Query(...),
        user: dict = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        """获取与指定问题相似的历史问题。"""
        embedding = store.get_question_embedding(question_id)
        if not embedding:
            return []
        return store.similar_questions(embedding, exclude_id=question_id, limit=3)

    # ── Mini Program API ──────────────────────────────────

    @app.post("/api/v1/miniprogram/auth")
    async def miniprogram_auth(request: Request) -> dict[str, Any]:
        """微信小程序登录：用 wx.login 返回的 code 换取 openid，签发 JWT。"""
        if not miniprogram_client:
            raise HTTPException(status_code=503, detail="Mini Program not configured")
        body = await request.json()
        code = body.get("code", "")
        if not code:
            raise HTTPException(status_code=400, detail="Missing code parameter")
        try:
            session = miniprogram_client.code_to_session(code)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        openid = session.get("openid")
        if not openid:
            raise HTTPException(status_code=502, detail="Failed to obtain openid")
        token = create_access_token({"sub": openid}, settings.jwt_secret)
        return {"access_token": token, "token_type": "bearer", "openid": openid}

    @app.get("/api/v1/history")
    def api_history(
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        user: dict = Depends(get_current_user),
    ) -> dict[str, Any]:
        """返回当前用户的历史提问列表（分页）。"""
        user_openid = user.get("sub", "")
        uid_hash = user_hash(user_openid)
        return store.user_question_history(uid_hash, page=page, page_size=page_size)

    @app.post("/api/v1/feedback")
    async def api_feedback(
        request: Request,
        user: dict = Depends(get_current_user),
    ) -> dict[str, Any]:
        """提交反馈。"""
        body = await request.json()
        question_id = body.get("question_id")
        useful = body.get("useful", True)
        if not question_id:
            raise HTTPException(status_code=400, detail="Missing question_id")
        store.record_feedback(int(question_id), useful=bool(useful))
        return {"ok": True}

    @app.get("/api/v1/user/stats")
    def api_user_stats(user: dict = Depends(get_current_user)) -> dict[str, Any]:
        """返回当前用户的统计数据（供小程序'我的'页面）。"""
        user_openid = user.get("sub", "")
        return store.user_stats(user_hash(user_openid))

    @app.get("/api/v1/user/streak")
    def api_user_streak(user: dict = Depends(get_current_user)) -> dict[str, Any]:
        """返回当前用户的学习打卡数据。"""
        user_openid = user.get("sub", "")
        return store.user_streak(user_hash(user_openid))

    @app.get("/api/v1/suggestions")
    def api_suggestions(user: dict = Depends(get_current_user)) -> list[dict[str, str]]:
        """返回个性化的学习建议问题。"""
        user_openid = user.get("sub", "")
        return store.question_suggestions(user_hash(user_openid))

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

    @app.get("/api/v1/dashboard/coverage")
    def api_dashboard_coverage(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.topic_coverage()

    @app.get("/api/v1/dashboard/warnings")
    def api_dashboard_warnings(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return store.struggling_students()

    # ── API v1: Review ────────────────────────────────────

    @app.get("/api/v1/review/unanswered")
    def api_review_unanswered(
        user: dict = Depends(get_current_user),
        topic: str | None = Query(default=None),
    ) -> list[dict[str, Any]]:
        return store.unanswered(topic=topic)

    @app.post("/api/v1/review/batch-dismiss")
    async def api_review_batch_dismiss(
        request: Request,
        user: dict = Depends(get_current_user),
    ) -> dict[str, Any]:
        """批量忽略待复核问题。"""
        body = await request.json()
        ids = body.get("question_ids", [])
        if not ids:
            raise HTTPException(status_code=400, detail="缺少 question_ids")
        count = store.batch_dismiss(ids)
        return {"ok": True, "dismissed": count}

    @app.get("/api/v1/review/negative-feedback")
    def api_review_negative_feedback(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        """获取收到负反馈的问题列表。"""
        return store.negative_feedback_questions()

    @app.post("/api/v1/review/feedback-notes")
    async def api_update_feedback_notes(
        request: Request,
        user: dict = Depends(get_current_user),
    ) -> dict[str, Any]:
        """更新问题的教师备注。"""
        body = await request.json()
        question_id = body.get("question_id")
        notes = body.get("notes", "")
        if not question_id:
            raise HTTPException(status_code=400, detail="缺少 question_id")
        store.update_feedback_notes(int(question_id), notes)
        return {"ok": True}

    @app.get("/api/v1/dashboard/feedback-by-topic")
    def api_feedback_by_topic(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        """按话题统计正负反馈。"""
        return store.feedback_by_topic()

    @app.post("/api/v1/review/supplement")
    async def api_review_supplement(
        request: Request,
        user: dict = Depends(get_current_user),
    ) -> dict[str, Any]:
        """教师补充低置信问题的答案，内容自动入库作为知识补充。"""
        body = await request.json()
        question_id = body.get("question_id")
        supplement_text = body.get("text", "").strip()
        if not question_id or not supplement_text:
            raise HTTPException(status_code=400, detail="缺少 question_id 或 text")
        topic = store.get_question_topic(int(question_id))
        if not topic:
            raise HTTPException(status_code=404, detail="问题不存在")
        # 生成 embedding 并入库
        embedding = embedding_client.embed(supplement_text)
        store.add_supplement_chunk(
            question_id=question_id,
            text=supplement_text,
            topic=topic,
            embedding=embedding,
            teacher=user.get("sub", "teacher"),
        )
        store.mark_reviewed(question_id, supplement_text)
        return {"ok": True, "message": "补充内容已入库"}

    # ── API v1: Materials ─────────────────────────────────

    async def _handle_upload(request: Request) -> JSONResponse:
        """Shared upload logic for both API v1 and legacy admin routes."""
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            payload = await request.json()
            path = _safe_upload_path(payload["path"])
            if not path.exists():
                raise HTTPException(status_code=404, detail=f"material path not found: {path}")
            if path.stat().st_size > settings.max_upload_size:
                raise HTTPException(status_code=413, detail=f"文件大小超过限制（最大 {settings.max_upload_size // 1048576}MB）")
            material_name = payload.get("name") or path.stem
        else:
            filename = request.headers.get("x-filename")
            if not filename:
                raise HTTPException(status_code=400, detail="Provide X-Filename header or JSON body with path.")
            content_length = int(request.headers.get("content-length", 0))
            if content_length > settings.max_upload_size:
                raise HTTPException(status_code=413, detail=f"文件大小超过限制（最大 {settings.max_upload_size // 1048576}MB）")
            safe_name = Path(unquote(filename)).name
            path = settings.upload_dir / safe_name
            body = await request.body()
            if len(body) > settings.max_upload_size:
                raise HTTPException(status_code=413, detail=f"文件大小超过限制（最大 {settings.max_upload_size // 1048576}MB）")
            path.write_bytes(body)
            material_name = unquote(request.headers.get("x-material-name") or Path(safe_name).stem)
        try:
            result = ingest_material(store=store, embedding_client=embedding_client, path=path, name=material_name)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(result)

    @app.post("/api/v1/materials")
    async def api_upload_material(request: Request, user: dict = Depends(get_current_user)) -> JSONResponse:
        return await _handle_upload(request)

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
        for r in store.export_all_questions():
            writer.writerow([r["user_id_hash"][:12], r["question"], r["topic"],
                             r["confidence"], r["feedback"], r["created_at"]])
        return Response(content=output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=questions.csv"})

    @app.get("/api/v1/export/report")
    def api_export_report(
        user: dict = Depends(get_current_user),
        from_: str = Query(..., alias="from"),
        to: str = Query(...),
    ) -> dict[str, Any]:
        """导出教学周报。"""
        return store.teaching_report(from_, to)

    # ── Legacy admin routes (Basic Auth, Jinja2 fallback) ─

    @app.get("/admin", response_class=HTMLResponse)
    def admin_home(request: Request) -> HTMLResponse:
        check_admin_auth(request)
        return templates.TemplateResponse("admin.html", {"request": request})

    @app.post("/admin/materials")
    async def admin_upload_material(request: Request) -> JSONResponse:
        check_admin_auth(request)
        return await _handle_upload(request)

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
        for r in store.export_all_questions():
            writer.writerow([r["user_id_hash"][:12], r["question"], r["topic"],
                             r["confidence"], r["feedback"], r["created_at"]])
        return Response(content=output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=questions.csv"})

    @app.exception_handler(Exception)
    async def app_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=500)

    return app


app = create_app()

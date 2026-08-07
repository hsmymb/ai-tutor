from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import OAuth2PasswordBearer
from langgraph.checkpoint.memory import MemorySaver

from .agent.graph import build_agent_graph
from .agent.service import AgentApplication
from .agent.tools import build_course_retrieval_tool, build_runtime_memory_recall_tool, control_math
from .api.auth import create_current_user_dependency
from .api.dependencies import create_access_token
from .api.middleware import install_http_middleware
from .api.rate_limit import SQLiteRateLimiter
from .api.routes.analytics import create_analytics_router
from .api.routes.ask import create_ask_router
from .api.routes.auth import create_auth_router
from .api.routes.health import create_health_router
from .api.routes.materials import MaterialUploadService, create_materials_router
from .api.routes.review import create_review_router
from .api.routes.student import create_student_router
from .api.routes.wechat import create_wechat_router
from .config import Settings
from .integrations.llm import DeterministicModelGateway, ModelGateway, default_model_gateway
from .integrations.miniprogram import MiniProgramClient
from .integrations.wechat import WeChatCrypto
from .observability import TelemetryRecorder
from .persistence.analytics import AnalyticsRepository
from .persistence.checkpoints import CheckpointManager
from .persistence.repositories import TutorRepository
from .retrieval.embeddings import EmbeddingClient, default_embedding_client
from .retrieval.service import RetrievalService


def create_app(
    *,
    settings: Settings | None = None,
    store: TutorRepository | None = None,
    embedding_client: EmbeddingClient | None = None,
    llm_client: Any | None = None,
    model_gateway: ModelGateway | None = None,
    agent_application: AgentApplication | Any | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    repository = store or TutorRepository(settings.database_path)
    embedding_client = embedding_client or default_embedding_client()
    analytics = AnalyticsRepository(repository)
    gateway = model_gateway or (
        DeterministicModelGateway() if llm_client is not None else default_model_gateway()
    )
    telemetry = TelemetryRecorder(repository)
    retrieval = RetrievalService(
        store=repository,
        embedding_client=embedding_client,
        confidence_threshold=settings.confidence_threshold,
        topic_boost=settings.topic_boost,
    )

    def build_application(checkpointer: Any) -> AgentApplication:
        graph = build_agent_graph(
            model_gateway=gateway,
            tools=[
                build_course_retrieval_tool(retrieval),
                control_math,
                build_runtime_memory_recall_tool(repository, decay_rate=settings.memory_decay_rate),
            ],
            store=repository,
            embedding_client=embedding_client,
            checkpointer=checkpointer,
            max_tool_steps=settings.max_tool_steps,
            max_repairs=settings.max_repairs,
            recent_turns=settings.recent_turns,
        )
        return AgentApplication(graph, repository, telemetry, settings)

    injected_application = agent_application is not None
    application_holder = {"application": agent_application or build_application(MemorySaver())}
    checkpoint_manager = CheckpointManager(settings.checkpoint_path)
    background_tasks: set[asyncio.Task[Any]] = set()
    rate_limiter = SQLiteRateLimiter(
        settings.database_path,
        max_requests=settings.rate_limit_max_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
    rate_limiter.initialize()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        repository.initialize()
        repository.cleanup_expired()
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        _validate_startup(settings)
        checkpoint_started = False
        if not injected_application:
            await checkpoint_manager.__aenter__()
            checkpoint_started = True
            application_holder["application"] = build_application(checkpoint_manager.saver)
        try:
            yield
        finally:
            for task in background_tasks:
                task.cancel()
            if background_tasks:
                await asyncio.gather(*background_tasks, return_exceptions=True)
            if checkpoint_started:
                await checkpoint_manager.__aexit__(None, None, None)
            repository.close()

    app = FastAPI(title="AI智控 - 自动控制原理答疑助手", version="0.4.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_http_middleware(app)

    oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)
    get_current_user = create_current_user_dependency(settings, oauth2_scheme)
    miniprogram_client = (
        MiniProgramClient(appid=settings.miniprogram_appid, secret=settings.miniprogram_secret)
        if settings.miniprogram_appid
        else None
    )
    wechat_crypto = (
        WeChatCrypto(
            token=settings.wechat_token,
            encoding_aes_key=settings.wechat_encoding_aes_key,
            appid=settings.wechat_appid,
        )
        if settings.wechat_encoding_aes_key and settings.wechat_appid
        else None
    )
    upload_service = MaterialUploadService(repository, embedding_client, settings)

    app.include_router(create_health_router(repository, settings))
    app.include_router(create_auth_router(settings, get_current_user))
    app.include_router(
        create_ask_router(
            get_agent_application=lambda: application_holder["application"],
            oauth2_scheme=oauth2_scheme,
            jwt_secret=settings.jwt_secret,
            check_rate_limit=rate_limiter.check,
        )
    )
    app.include_router(
        create_student_router(
            repository=repository,
            analytics=analytics,
            settings=settings,
            miniprogram_client=miniprogram_client,
            get_current_user=get_current_user,
        )
    )
    app.include_router(
        create_materials_router(
            repository=repository,
            upload_service=upload_service,
            get_current_user=get_current_user,
        )
    )
    app.include_router(
        create_review_router(
            repository=repository,
            analytics=analytics,
            embedding_client=embedding_client,
            get_current_user=get_current_user,
        )
    )
    app.include_router(create_analytics_router(analytics, get_current_user))
    app.include_router(
        create_wechat_router(
            repository=repository,
            settings=settings,
            get_agent_application=lambda: application_holder["application"],
            check_rate_limit=rate_limiter.check,
            crypto=wechat_crypto,
            background_tasks=background_tasks,
        )
    )

    @app.get("/admin", include_in_schema=False)
    def admin_redirect() -> RedirectResponse:
        return RedirectResponse(settings.admin_frontend_url)

    @app.exception_handler(Exception)
    async def app_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=500)

    return app


def _validate_startup(settings: Settings) -> None:
    logger = logging.getLogger("ai_tutor.startup")
    is_production = os.getenv("ENV", "development").lower() == "production"
    warnings: list[str] = []
    fatal: list[str] = []
    if settings.jwt_secret in ("change-me-jwt-secret", ""):
        (fatal if is_production else warnings).append("JWT_SECRET 未安全配置")
    if settings.wechat_token == "change-me":
        warnings.append("WECHAT_TOKEN 使用默认值")
    if not settings.miniprogram_appid:
        warnings.append("MINIPROGRAM_APPID 未配置")
    if not settings.admin_password_hash:
        (fatal if is_production else warnings).append("ADMIN_PASSWORD_HASH 未配置")
    for warning in warnings:
        logger.warning("启动检查: %s", warning)
    if fatal:
        for error in fatal:
            logger.error("启动检查: %s", error)
        raise RuntimeError("配置校验失败，请修复生产环境配置")


app = create_app()

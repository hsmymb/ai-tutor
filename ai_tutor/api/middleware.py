from __future__ import annotations

import json
import logging
import time

from fastapi import FastAPI, Request
from fastapi.responses import Response


def install_http_middleware(app: FastAPI) -> None:
    request_logger = logging.getLogger("ai_tutor.access")

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.monotonic()
        response = await call_next(request)
        duration_ms = round((time.monotonic() - start) * 1000, 1)
        path = request.url.path
        if not (path.startswith("/static") or path == "/health"):
            request_logger.info(
                "%s %s → %s (%sms)",
                request.method,
                path,
                response.status_code,
                duration_ms,
                extra={
                    "method": request.method,
                    "path": path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
        return response

    @app.middleware("http")
    async def wrap_api_v1_responses(request: Request, call_next):
        response = await call_next(request)
        content_type = response.headers.get("content-type", "")
        if not (request.url.path.startswith("/api/v1/") and content_type.startswith("application/json")):
            return response
        body = b""
        async for chunk in response.body_iterator:
            body += chunk if isinstance(chunk, bytes) else chunk.encode()
        clean_headers = {
            key: value
            for key, value in response.headers.items()
            if key.lower() not in ("content-length", "content-encoding", "transfer-encoding")
        }
        try:
            original = json.loads(body)
        except (ValueError, TypeError):
            return Response(body, response.status_code, headers=clean_headers, media_type="application/json")
        if isinstance(original, dict) and {"code", "msg", "data"}.issubset(original):
            return Response(body, response.status_code, headers=clean_headers, media_type="application/json")
        wrapped = json.dumps(
            {
                "code": response.status_code,
                "msg": "success" if 200 <= response.status_code < 300 else "error",
                "data": original,
            },
            ensure_ascii=False,
        )
        return Response(wrapped, response.status_code, headers=clean_headers, media_type="application/json")

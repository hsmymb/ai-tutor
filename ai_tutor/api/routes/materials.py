from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from ...config import Settings
from ...persistence.repositories import TutorRepository
from ...retrieval.embeddings import EmbeddingClient
from ...retrieval.ingestion import ingest_material


class MaterialUploadService:
    def __init__(self, repository: TutorRepository, embedding_client: EmbeddingClient, settings: Settings):
        self.repository = repository
        self.embedding_client = embedding_client
        self.settings = settings

    def safe_path(self, raw_path: str) -> Path:
        resolved = Path(raw_path).expanduser().resolve()
        upload_root = self.settings.upload_dir.resolve()
        if resolved != upload_root and not str(resolved).startswith(str(upload_root) + os.sep):
            raise HTTPException(status_code=403, detail="路径不在允许的上传目录内")
        return resolved

    async def upload(self, request: Request) -> JSONResponse:
        self.settings.upload_dir.mkdir(parents=True, exist_ok=True)
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            payload = await request.json()
            path = self.safe_path(payload["path"])
            if not path.exists():
                raise HTTPException(status_code=404, detail=f"material path not found: {path}")
            if path.stat().st_size > self.settings.max_upload_size:
                raise self._too_large()
            material_name = payload.get("name") or path.stem
        else:
            filename = request.headers.get("x-filename")
            if not filename:
                raise HTTPException(status_code=400, detail="Provide X-Filename header or JSON body with path.")
            if int(request.headers.get("content-length", 0)) > self.settings.max_upload_size:
                raise self._too_large()
            safe_name = Path(unquote(filename)).name
            path = self.settings.upload_dir / safe_name
            body = await request.body()
            if len(body) > self.settings.max_upload_size:
                raise self._too_large()
            path.write_bytes(body)
            material_name = unquote(request.headers.get("x-material-name") or Path(safe_name).stem)
        try:
            result = ingest_material(
                store=self.repository,
                embedding_client=self.embedding_client,
                path=path,
                name=material_name,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(result)

    def _too_large(self) -> HTTPException:
        maximum_mb = self.settings.max_upload_size // 1048576
        return HTTPException(status_code=413, detail=f"文件大小超过限制（最大 {maximum_mb}MB）")


def create_materials_router(
    *,
    repository: TutorRepository,
    upload_service: MaterialUploadService,
    get_current_user: Callable[..., Any],
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/v1/materials")
    async def upload_material(request: Request, user: dict = Depends(get_current_user)) -> JSONResponse:
        return await upload_service.upload(request)

    @router.get("/api/v1/materials")
    def list_materials(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return repository.list_materials()

    @router.get("/api/v1/materials/{material_id}/chunks")
    def list_chunks(material_id: int, user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return repository.list_chunks(material_id)

    @router.delete("/api/v1/materials/{material_id}")
    def delete_material(material_id: int, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        if not repository.delete_material(material_id):
            raise HTTPException(status_code=404, detail="Material not found")
        return {"deleted": True, "material_id": material_id}

    return router

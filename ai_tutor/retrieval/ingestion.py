from __future__ import annotations

import concurrent.futures
import logging
import os
from pathlib import Path

from .chunking import chunk_text
from .embeddings import EmbeddingClient
from .extractors import extract_sections
from .models import TextChunk
from ..persistence.repositories import TutorRepository

logger = logging.getLogger("ai_tutor.ingestion")

_EMBEDDING_WORKERS = int(os.getenv("INGESTION_EMBEDDING_WORKERS", "4"))


def ingest_material(
    *,
    store: TutorRepository,
    embedding_client: EmbeddingClient,
    path: Path,
    name: str | None = None,
) -> dict[str, int | str]:
    sections = extract_sections(path)
    if not sections:
        ext = path.suffix.lower()
        if ext == ".pdf":
            raise RuntimeError(
                f"无法从 PDF 中提取文字：{path.name}。该文件可能是扫描件（图片型 PDF），"
                "PyMuPDF 无法提取其中的文字。请使用 OCR 工具处理后重新上传，或换用包含文字层的 PDF。"
            )
        raise RuntimeError(f"从 {path.name} 中未提取到任何内容，请检查文件是否正确。")
    material_id = store.add_material(name or path.stem, path.name, path.suffix.lower().lstrip("."))
    logger.info("开始导入 %s: %d 个段落, material_id=%d", path.name, len(sections), material_id)

    # Collect all chunks first
    all_chunks: list[TextChunk] = []
    for section in sections:
        chunks = chunk_text(
            section.text,
            material_id=material_id,
            source_file=path.name,
            locator=section.locator,
            title=section.title,
        )
        all_chunks.extend(chunks)

    # Compute embeddings concurrently
    texts = [c.text for c in all_chunks]
    if len(texts) <= 8:
        embeddings = [embedding_client.embed(t) for t in texts]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=_EMBEDDING_WORKERS) as pool:
            embeddings = list(pool.map(embedding_client.embed, texts))

    # Store chunks with pre-computed embeddings
    for chunk, embedding in zip(all_chunks, embeddings):
        store.add_chunk(
            material_id=material_id,
            text=chunk.text,
            source_file=chunk.source_file,
            locator=chunk.locator,
            title=chunk.title,
            topic=chunk.topic,
            embedding=embedding,
        )

    logger.info("导入完成 %s: %d 个 chunks, material_id=%d", path.name, len(all_chunks), material_id)
    return {"material_id": material_id, "sections": len(sections), "chunks": len(all_chunks), "source_file": path.name}

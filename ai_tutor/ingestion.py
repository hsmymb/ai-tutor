from __future__ import annotations

from pathlib import Path

from .chunking import chunk_text
from .embeddings import EmbeddingClient
from .extractors import extract_sections
from .storage import SQLiteStore


def ingest_material(
    *,
    store: SQLiteStore,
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
    chunk_count = 0
    for section in sections:
        chunks = chunk_text(
            section.text,
            material_id=material_id,
            source_file=path.name,
            locator=section.locator,
            title=section.title,
        )
        for chunk in chunks:
            store.add_chunk(
                material_id=material_id,
                text=chunk.text,
                source_file=chunk.source_file,
                locator=chunk.locator,
                title=chunk.title,
                topic=chunk.topic,
                embedding=embedding_client.embed(chunk.text),
            )
            chunk_count += 1
    return {"material_id": material_id, "sections": len(sections), "chunks": chunk_count, "source_file": path.name}

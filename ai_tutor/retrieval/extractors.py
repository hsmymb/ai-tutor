from __future__ import annotations

from pathlib import Path

from .models import ExtractedSection


def extract_pdf(path: Path) -> list[ExtractedSection]:
    try:
        import fitz  # type: ignore
    except ImportError as exc:
        raise RuntimeError("PDF ingestion requires PyMuPDF. Install with: pip install PyMuPDF") from exc

    sections: list[ExtractedSection] = []
    with fitz.open(path) as document:
        for index, page in enumerate(document, start=1):
            text = page.get_text("text").strip()
            if text:
                sections.append(ExtractedSection(text=text, locator=f"page {index}", title=f"第{index}页"))
    return sections


def extract_pptx(path: Path) -> list[ExtractedSection]:
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise RuntimeError("PPTX ingestion requires python-pptx. Install with: pip install python-pptx") from exc

    presentation = Presentation(str(path))
    sections: list[ExtractedSection] = []
    for index, slide in enumerate(presentation.slides, start=1):
        texts: list[str] = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                texts.append(shape.text)
        text = "\n".join(texts).strip()
        title = texts[0].strip().splitlines()[0] if texts else f"第{index}页"
        if text:
            sections.append(ExtractedSection(text=text, locator=f"slide {index}", title=title))
    return sections


def extract_sections(path: Path) -> list[ExtractedSection]:
    extension = path.suffix.lower()
    if extension == ".pdf":
        return extract_pdf(path)
    if extension == ".pptx":
        return extract_pptx(path)
    if extension == ".ppt":
        raise RuntimeError("旧版 .ppt 请先用 PowerPoint 或 LibreOffice 转为 .pptx 后再上传。")
    raise RuntimeError(f"Unsupported material type: {extension}. Use PDF or PPTX.")

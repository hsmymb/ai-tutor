# Project Guide

## Overview

This repository contains a lightweight FastAPI RAG MVP for an "AI智控" WeChat public-account teaching assistant for the course 《自动控制原理》. It ingests PDF/PPTX course materials, chunks and embeds them, answers student questions with source citations, and exposes an admin dashboard for material upload, internal Q&A, analytics, and teacher review.

## Run And Test

- Preferred project environment: use the Conda environment named `ass`.
  `conda activate ass`
- Install or refresh dependencies inside that environment:
  `pip install -r requirements.txt`
- If the Conda environment is unavailable, create a local virtual environment:
  `python -m venv .venv`
  `.\.venv\Scripts\Activate.ps1`
  `pip install -r requirements.txt`
- Copy environment defaults:
  `copy .env.example .env`
- Start the app:
  `python -m ai_tutor`
- Admin dashboard:
  `http://127.0.0.1:8000/admin`
- Health check:
  `http://127.0.0.1:8000/health`
- Run tests:
  `python -m unittest discover -s tests -v`

## Architecture

- `ai_tutor/app.py`: FastAPI application factory and route definitions.
- `ai_tutor/rag.py`: Main answer flow: classify topic, embed query, retrieve chunks, generate answer, log question.
- `ai_tutor/ingestion.py`: Material ingestion pipeline.
- `ai_tutor/extractors.py`: PDF/PPTX text extraction.
- `ai_tutor/chunking.py`: Text normalization, chunking, and course-topic classification.
- `ai_tutor/embeddings.py`: DashScope embeddings plus deterministic local hashing fallback.
- `ai_tutor/llm.py`: DeepSeek client plus deterministic local echo fallback.
- `ai_tutor/storage.py`: SQLite persistence, vector search, analytics, pending answers, feedback.
- `ai_tutor/wechat.py`: WeChat signature verification, message parsing, XML response rendering.
- `ai_tutor/templates/admin.html` and `ai_tutor/static/admin.css`: Admin dashboard UI.
- `tests/test_core.py`: Unit tests for chunking, RAG behavior, WeChat handling, and analytics privacy.

## Development Notes

- Keep changes small and aligned with the current lightweight MVP style.
- Prefer standard-library code where the project already uses it; external dependencies should be justified.
- Preserve the local demo mode: the project should remain usable without `DEEPSEEK_API_KEY` or `DASHSCOPE_API_KEY`.
- Keep answers grounded in retrieved course materials. If retrieval is weak, the system should refuse with a clear "课程资料中未找到明确依据" style response.
- Do not expose raw WeChat OpenID in analytics or exported summaries. Use hashed identifiers only for per-user lookup.
- The current vector search is SQLite full-scan plus cosine similarity. Avoid assuming pgvector or another vector database exists unless adding that migration deliberately.
- Supported ingestion formats are `.pdf` and `.pptx`; old `.ppt` files should be converted before upload.
- Scanned PDFs need OCR before ingestion because `PyMuPDF` only extracts embedded/copyable text here.

## Verification Checklist

Before handing off code changes, run:

`python -m unittest discover -s tests -v`

For API or UI changes, also start the server with `python -m ai_tutor` and check:

- `/health`
- `/admin`
- `/api/ask`
- Material upload behavior if ingestion code changed
- WeChat callback behavior if `wechat.py` or `/wechat/callback` changed

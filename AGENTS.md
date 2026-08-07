# Project Guide

## Overview

This repository contains a FastAPI and LangGraph teaching Agent for the "AI智控" WeChat public-account assistant for 《自动控制原理》. It ingests PDF/PPTX course materials, uses bounded ReAct retrieval/calculation/memory tools, verifies grounded answers, and exposes a Vue admin dashboard for material upload, internal Q&A, analytics, and teacher review.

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
  `http://127.0.0.1:8001/admin`
- Health check:
  `http://127.0.0.1:8001/health`
- Run tests:
  `python -m unittest discover -s tests -v`

## Architecture

- `ai_tutor/app.py`: FastAPI application assembly and lifecycle.
- `ai_tutor/agent/`: LangGraph state, graph nodes, application service, retrieval/math/memory tools.
- `ai_tutor/api/`: Authentication, middleware, rate limiting, and channel/business routers.
- `ai_tutor/retrieval/`: PDF/PPTX extraction, chunking, embeddings, ingestion, and retrieval.
- `ai_tutor/integrations/`: DeepSeek model gateway, Mini Program, and WeChat adapters.
- `ai_tutor/persistence/`: Tutor/analytics repositories, migrations, and SQLite checkpointer lifecycle.
- `frontend/`: Vue admin dashboard; `/admin` redirects to its `/ai-tutor/qa` route.
- `tests/`: Unit, graph-path, API, WeChat, persistence, and privacy tests.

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

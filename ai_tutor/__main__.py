from __future__ import annotations

import os

from dotenv import load_dotenv

from ai_tutor.logging_config import setup_logging


load_dotenv()


def main() -> None:
    json_format = os.getenv("LOG_FORMAT", "json").lower() == "json"
    setup_logging(json_format=json_format)

    if os.getenv("ENV", "development").lower() == "production":
        # Production mode: run with gunicorn.
        import subprocess

        subprocess.run(["gunicorn", "-c", "gunicorn.conf.py", "ai_tutor.app:app"])
    else:
        # Development mode: run uvicorn with hot reload.
        import uvicorn

        uvicorn.run("ai_tutor.app:app", host="0.0.0.0", port=8001, reload=True)


if __name__ == "__main__":
    main()

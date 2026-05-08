from __future__ import annotations

import sys
from pathlib import Path

# Add .codex_deps to path so vendored dotenv is available, then remove it
# to avoid conflicts with system-installed packages (e.g. pydantic_core ABI).
_deps = Path(__file__).resolve().parent.parent / ".codex_deps"
if _deps.is_dir():
    sys.path.insert(0, str(_deps))
    from dotenv import load_dotenv
    sys.path.remove(str(_deps))
else:
    from dotenv import load_dotenv

load_dotenv()

import uvicorn


def main() -> None:
    uvicorn.run("ai_tutor.app:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()

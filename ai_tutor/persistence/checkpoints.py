from __future__ import annotations

from pathlib import Path
from types import TracebackType
from typing import Any

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver


class CheckpointManager:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._context: Any = None
        self._saver: AsyncSqliteSaver | None = None

    @property
    def saver(self) -> AsyncSqliteSaver:
        if self._saver is None:
            raise RuntimeError("checkpoint manager is not started")
        return self._saver

    async def __aenter__(self) -> "CheckpointManager":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._context = AsyncSqliteSaver.from_conn_string(str(self.path))
        self._saver = await self._context.__aenter__()
        await self._saver.setup()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        context = self._context
        self._saver = None
        self._context = None
        if context is None:
            return None
        return await context.__aexit__(exc_type, exc, traceback)

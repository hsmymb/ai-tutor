from __future__ import annotations

import json

from langchain_core.tools import tool

from ...retrieval.service import RetrievalService


def build_course_retrieval_tool(service: RetrievalService):
    @tool("course_retrieval")
    def course_retrieval(query: str, topic: str = "其他", limit: int = 5) -> str:
        """Retrieve grounded excerpts from uploaded Automatic Control course materials."""
        items = service.search(
            query=query,
            topic=topic,
            limit=max(1, min(int(limit), 8)),
        )
        return json.dumps({"kind": "retrieval", "items": items}, ensure_ascii=False)

    return course_retrieval

from __future__ import annotations

import csv
import io
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from ...persistence.analytics import AnalyticsRepository


def _students_csv(analytics: AnalyticsRepository) -> Response:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["用户哈希", "提问总数", "首次提问", "最近提问", "低置信比例%", "负反馈比例%", "最常问话题"])
    for student in analytics.student_overview():
        writer.writerow(
            [
                student["user_hash"],
                student["total_questions"],
                student["first_ask"],
                student["last_ask"],
                student["low_confidence_pct"],
                student["bad_feedback_pct"],
                student["top_topic"],
            ]
        )
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=students.csv"},
    )


def _questions_csv(analytics: AnalyticsRepository) -> Response:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["用户哈希", "问题", "知识点", "置信度", "反馈", "时间"])
    for row in analytics.export_questions():
        writer.writerow(
            [
                row["user_id_hash"][:12],
                row["question"],
                row["topic"],
                row["confidence"],
                row["feedback"],
                row["created_at"],
            ]
        )
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=questions.csv"},
    )


def create_analytics_router(
    analytics: AnalyticsRepository, get_current_user: Callable[..., Any]
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/dashboard/stats")
    def stats(
        user: dict = Depends(get_current_user),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = None,
    ) -> dict[str, Any]:
        return analytics.stats(from_, to)

    @router.get("/api/v1/dashboard/trends")
    def trends(
        user: dict = Depends(get_current_user),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = None,
    ) -> list[dict[str, Any]]:
        return analytics.trends(from_, to)

    @router.get("/api/v1/dashboard/students")
    def students(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return analytics.student_overview()

    @router.get("/api/v1/dashboard/students/{student_hash}")
    def student_detail(student_hash: str, user: dict = Depends(get_current_user)) -> dict[str, Any]:
        detail = analytics.student_detail(student_hash)
        if not detail:
            raise HTTPException(status_code=404, detail="Student not found")
        return detail

    @router.get("/api/v1/dashboard/heatmap")
    def heatmap(user: dict = Depends(get_current_user)) -> dict[str, Any]:
        return analytics.heatmap()

    @router.get("/api/v1/dashboard/time-dist")
    def time_distribution(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return analytics.time_distribution()

    @router.get("/api/v1/dashboard/coverage")
    def coverage(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return analytics.coverage()

    @router.get("/api/v1/dashboard/warnings")
    def warnings(user: dict = Depends(get_current_user)) -> list[dict[str, Any]]:
        return analytics.warnings()

    @router.get("/api/v1/export/students.csv")
    def export_students(user: dict = Depends(get_current_user)) -> Response:
        return _students_csv(analytics)

    @router.get("/api/v1/export/questions.csv")
    def export_questions(user: dict = Depends(get_current_user)) -> Response:
        return _questions_csv(analytics)

    @router.get("/api/v1/export/report")
    def export_report(
        user: dict = Depends(get_current_user),
        from_: str = Query(..., alias="from"),
        to: str = Query(...),
    ) -> dict[str, Any]:
        return analytics.report(from_, to)

    return router

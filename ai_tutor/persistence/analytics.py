from __future__ import annotations

from typing import Any

from .repositories import TutorRepository


class AnalyticsRepository:
    """Read-oriented reporting boundary over the shared tutor database."""

    def __init__(self, repository: TutorRepository):
        self._repository = repository

    def stats(self, date_from: str | None = None, date_to: str | None = None) -> dict[str, Any]:
        return self._repository.analytics(date_from, date_to)

    def trends(self, date_from: str | None = None, date_to: str | None = None) -> list[dict[str, Any]]:
        return self._repository.daily_trends(date_from, date_to)

    def coverage(self) -> list[dict[str, Any]]:
        return self._repository.topic_coverage()

    def student_overview(self) -> list[dict[str, Any]]:
        return self._repository.student_overview()

    def student_detail(self, user_hash_prefix: str) -> dict[str, Any] | None:
        return self._repository.student_detail(user_hash_prefix)

    def heatmap(self) -> dict[str, Any]:
        return self._repository.topic_heatmap()

    def time_distribution(self) -> list[dict[str, Any]]:
        return self._repository.time_distribution()

    def warnings(self) -> list[dict[str, Any]]:
        return self._repository.struggling_students()

    def feedback_by_topic(self) -> list[dict[str, Any]]:
        return self._repository.feedback_by_topic()

    def report(self, date_from: str, date_to: str) -> dict[str, Any]:
        return self._repository.teaching_report(date_from, date_to)

    def user_stats(self, user_id_hash: str) -> dict[str, Any]:
        return self._repository.user_stats(user_id_hash)

    def user_streak(self, user_id_hash: str) -> dict[str, Any]:
        return self._repository.user_streak(user_id_hash)

    def suggestions(self, user_id_hash: str, limit: int = 4) -> list[dict[str, str]]:
        return self._repository.question_suggestions(user_id_hash, limit)

    def export_questions(self) -> list[dict[str, Any]]:
        return self._repository.export_all_questions()

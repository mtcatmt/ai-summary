from __future__ import annotations

from datetime import datetime
from typing import Any

from ..config import AppConfig
from ..db import get_connection


class UrlRepository:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def list_project_urls(self, project_id: int) -> list[dict[str, Any]]:
        with get_connection(self.config) as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM project_urls
                WHERE project_id = ?
                ORDER BY registered_at DESC, url_id DESC
                """,
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_url(self, project_id: int, shared_url: str) -> int:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with get_connection(self.config) as conn:
            cursor = conn.execute(
                """
                INSERT INTO project_urls (
                    project_id, shared_url, status, registered_at, processed_at, failed_reason
                ) VALUES (?, ?, 'pending', ?, NULL, NULL)
                """,
                (project_id, shared_url, now),
            )
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE project_id = ?",
                (now, project_id),
            )
            return int(cursor.lastrowid)

    def get_pending_urls(self, project_id: int) -> list[dict[str, Any]]:
        with get_connection(self.config) as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM project_urls
                WHERE project_id = ? AND status = 'pending'
                ORDER BY registered_at ASC, url_id ASC
                """,
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_processed(self, url_ids: list[int]) -> None:
        if not url_ids:
            return
        now = datetime.utcnow().isoformat(timespec="seconds")
        placeholders = ",".join("?" for _ in url_ids)
        with get_connection(self.config) as conn:
            conn.execute(
                f"""
                UPDATE project_urls
                SET status = 'processed', processed_at = ?, failed_reason = NULL
                WHERE url_id IN ({placeholders})
                """,
                [now, *url_ids],
            )

    def mark_failed(self, url_id: int, reason: str) -> None:
        with get_connection(self.config) as conn:
            conn.execute(
                """
                UPDATE project_urls
                SET status = 'failed', failed_reason = ?, processed_at = NULL
                WHERE url_id = ?
                """,
                (reason[:500], url_id),
            )

    def mark_many_failed(self, url_ids: list[int], reason: str) -> None:
        if not url_ids:
            return
        placeholders = ",".join("?" for _ in url_ids)
        with get_connection(self.config) as conn:
            conn.execute(
                f"""
                UPDATE project_urls
                SET status = 'failed', failed_reason = ?, processed_at = NULL
                WHERE url_id IN ({placeholders})
                """,
                [reason[:500], *url_ids],
            )

    def reset_failed_url(self, project_id: int, url_id: int) -> bool:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with get_connection(self.config) as conn:
            cursor = conn.execute(
                """
                UPDATE project_urls
                SET status = 'pending', failed_reason = NULL, processed_at = NULL
                WHERE project_id = ? AND url_id = ? AND status = 'failed'
                """,
                (project_id, url_id),
            )
            if cursor.rowcount:
                conn.execute(
                    "UPDATE projects SET updated_at = ? WHERE project_id = ?",
                    (now, project_id),
                )
                return True
        return False

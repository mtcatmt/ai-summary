from __future__ import annotations

from datetime import datetime
from typing import Any

from ..config import AppConfig
from ..db import get_connection


class ProjectRepository:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def list_projects(self) -> list[dict[str, Any]]:
        with get_connection(self.config) as conn:
            rows = conn.execute(
                """
                SELECT
                    p.*,
                    COALESCE(url_stats.total_urls, 0) AS total_urls,
                    COALESCE(url_stats.pending_count, 0) AS pending_count,
                    COALESCE(url_stats.processed_count, 0) AS processed_count,
                    COALESCE(url_stats.failed_count, 0) AS failed_count,
                    COALESCE(summary_stats.summary_count, 0) AS summary_count
                FROM projects p
                LEFT JOIN (
                    SELECT
                        project_id,
                        COUNT(*) AS total_urls,
                        SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending_count,
                        SUM(CASE WHEN status = 'processed' THEN 1 ELSE 0 END) AS processed_count,
                        SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_count
                    FROM project_urls
                    GROUP BY project_id
                ) AS url_stats ON url_stats.project_id = p.project_id
                LEFT JOIN (
                    SELECT project_id, COUNT(*) AS summary_count
                    FROM summary_files
                    GROUP BY project_id
                ) AS summary_stats ON summary_stats.project_id = p.project_id
                ORDER BY p.updated_at DESC, p.project_id DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def get_project(self, project_id: int) -> dict[str, Any] | None:
        with get_connection(self.config) as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return dict(row) if row else None

    def create_project(self, project_name: str) -> int:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with get_connection(self.config) as conn:
            cursor = conn.execute(
                """
                INSERT INTO projects (project_name, created_at, updated_at)
                VALUES (?, ?, ?)
                """,
                (project_name, now, now),
            )
            return int(cursor.lastrowid)

    def update_project_name(self, project_id: int, project_name: str) -> None:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with get_connection(self.config) as conn:
            conn.execute(
                """
                UPDATE projects
                SET project_name = ?, updated_at = ?
                WHERE project_id = ?
                """,
                (project_name, now, project_id),
            )

    def touch_project(self, project_id: int) -> None:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with get_connection(self.config) as conn:
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE project_id = ?",
                (now, project_id),
            )

    def delete_project(self, project_id: int) -> None:
        with get_connection(self.config) as conn:
            conn.execute("DELETE FROM projects WHERE project_id = ?", (project_id,))

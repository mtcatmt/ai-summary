from __future__ import annotations

from datetime import datetime
from typing import Any

from ..config import AppConfig
from ..db import get_connection


class SummaryRepository:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def list_summaries(self, project_id: int) -> list[dict[str, Any]]:
        with get_connection(self.config) as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM summary_files
                WHERE project_id = ?
                ORDER BY created_at DESC, summary_id DESC
                """,
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_summary(self, summary_id: int) -> dict[str, Any] | None:
        with get_connection(self.config) as conn:
            row = conn.execute(
                "SELECT * FROM summary_files WHERE summary_id = ?",
                (summary_id,),
            ).fetchone()
        return dict(row) if row else None

    def create_summary(
        self,
        project_id: int,
        title: str,
        filename: str,
        source_url_ids: list[int],
    ) -> int:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with get_connection(self.config) as conn:
            cursor = conn.execute(
                """
                INSERT INTO summary_files (project_id, title, filename, created_at, source_url_ids)
                VALUES (?, ?, ?, ?, ?)
                """,
                (project_id, title, filename, now, ",".join(str(url_id) for url_id in source_url_ids)),
            )
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE project_id = ?",
                (now, project_id),
            )
            return int(cursor.lastrowid)

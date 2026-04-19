from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..config import AppConfig
from ..repositories.project_repository import ProjectRepository
from ..repositories.summary_repository import SummaryRepository
from ..repositories.url_repository import UrlRepository
from .file_writer import SummaryFileError, write_summary_file
from .shared_link_fetcher import SharedChatFetchError, fetch_shared_chat_content
from .summary_builder import SummaryGenerationError, UrlSummaryInput, build_summary


@dataclass(frozen=True)
class ProcessingResult:
    project_id: int
    project_name: str
    processed_count: int
    failed_count: int
    summary_created: bool
    summary_id: int | None
    message: str


class ProjectProcessor:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.projects = ProjectRepository(config)
        self.urls = UrlRepository(config)
        self.summaries = SummaryRepository(config)

    def process_project(self, project_id: int) -> ProcessingResult:
        project = self.projects.get_project(project_id)
        if not project:
            return ProcessingResult(project_id, "不明", 0, 0, False, None, "プロジェクトが見つかりません。")

        pending_urls = self.urls.get_pending_urls(project_id)
        if not pending_urls:
            return ProcessingResult(
                project_id,
                project["project_name"],
                0,
                0,
                False,
                None,
                "pending のURLはありませんでした。",
            )

        successful_contents: list[UrlSummaryInput] = []
        failed_count = 0
        for item in pending_urls:
            try:
                content = fetch_shared_chat_content(item["shared_url"])
                successful_contents.append(
                    UrlSummaryInput(url_id=item["url_id"], url=content.url, text=content.text)
                )
            except SharedChatFetchError as exc:
                failed_count += 1
                self.urls.mark_failed(item["url_id"], str(exc))

        if not successful_contents:
            return ProcessingResult(
                project_id,
                project["project_name"],
                0,
                failed_count,
                False,
                None,
                "取得に成功したURLがなかったため、要約ファイルは作成されませんでした。",
            )

        success_ids = [item.url_id for item in successful_contents]
        try:
            draft = build_summary(project["project_name"], successful_contents, self.config)
            filename = write_summary_file(
                config=self.config,
                project_id=project_id,
                project_name=project["project_name"],
                title=draft.title,
                markdown=draft.markdown,
                date_suffix=datetime.now().strftime("%m%d"),
            )
            summary_id = self.summaries.create_summary(
                project_id=project_id,
                title=draft.title or "要約",
                filename=filename,
                source_url_ids=draft.source_url_ids,
            )
            self.urls.mark_processed(success_ids)
            self.projects.touch_project(project_id)
        except (SummaryGenerationError, SummaryFileError) as exc:
            self.urls.mark_many_failed(success_ids, str(exc))
            return ProcessingResult(
                project_id,
                project["project_name"],
                0,
                failed_count + len(success_ids),
                False,
                None,
                f"要約処理に失敗しました: {exc}",
            )

        fallback_note = " フォールバック要約を使用しました。" if draft.used_fallback else ""
        return ProcessingResult(
            project_id,
            project["project_name"],
            len(success_ids),
            failed_count,
            True,
            summary_id,
            f"{len(success_ids)}件を処理して要約を作成しました。{fallback_note}".strip(),
        )

    def process_all_projects(self) -> list[ProcessingResult]:
        return [self.process_project(project["project_id"]) for project in self.projects.list_projects()]

from __future__ import annotations

import sqlite3
from shutil import rmtree
from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from .config import AppConfig
from .repositories.project_repository import ProjectRepository
from .repositories.summary_repository import SummaryRepository
from .repositories.url_repository import UrlRepository
from .services.processor import ProjectProcessor


bp = Blueprint("main", __name__)


def get_config() -> AppConfig:
    return current_app.config["APP_CONFIG"]


def repositories() -> tuple[ProjectRepository, UrlRepository, SummaryRepository]:
    config = get_config()
    return ProjectRepository(config), UrlRepository(config), SummaryRepository(config)


@bp.get("/")
def index():
    project_repo, url_repo, summary_repo = repositories()
    projects = project_repo.list_projects()

    selected_project_id = request.args.get("project_id", type=int)
    if selected_project_id is None and projects:
        selected_project_id = projects[0]["project_id"]

    selected_project = project_repo.get_project(selected_project_id) if selected_project_id else None
    project_urls = url_repo.list_project_urls(selected_project_id) if selected_project_id else []
    summaries = summary_repo.list_summaries(selected_project_id) if selected_project_id else []

    selected_summary_id = request.args.get("summary_id", type=int)
    selected_summary = summary_repo.get_summary(selected_summary_id) if selected_summary_id else None
    if selected_summary and selected_project and selected_summary["project_id"] != selected_project["project_id"]:
        selected_summary = None
    summary_content = None
    if selected_summary and selected_project:
        summary_path = get_config().root_dir / selected_summary["filename"]
        if summary_path.exists():
            summary_content = summary_path.read_text(encoding="utf-8")

    return render_template(
        "dashboard.html",
        projects=projects,
        selected_project=selected_project,
        project_urls=project_urls,
        summaries=summaries,
        selected_summary=selected_summary,
        summary_content=summary_content,
        openai_enabled=bool(get_config().openai_api_key),
        basic_auth_enabled=get_config().basic_auth_enabled,
        openai_model=get_config().openai_model,
    )


@bp.post("/projects")
def create_project():
    name = request.form.get("project_name", "").strip()
    if not name:
        flash("プロジェクト名を入力してください。", "error")
        return redirect(url_for("main.index"))

    project_repo, _, _ = repositories()
    try:
        project_id = project_repo.create_project(name)
        flash("プロジェクトを作成しました。", "success")
        return redirect(url_for("main.index", project_id=project_id))
    except sqlite3.IntegrityError:
        flash("同名のプロジェクトが既に存在します。", "error")
        return redirect(url_for("main.index"))


@bp.post("/projects/<int:project_id>/rename")
def rename_project(project_id: int):
    name = request.form.get("project_name", "").strip()
    if not name:
        flash("新しいプロジェクト名を入力してください。", "error")
        return redirect(url_for("main.index", project_id=project_id))

    project_repo, _, _ = repositories()
    try:
        project_repo.update_project_name(project_id, name)
        flash("プロジェクト名を更新しました。", "success")
    except sqlite3.IntegrityError:
        flash("そのプロジェクト名は既に使われています。", "error")
    return redirect(url_for("main.index", project_id=project_id))


@bp.post("/projects/<int:project_id>/delete")
def delete_project(project_id: int):
    project_repo, _, _ = repositories()
    project = project_repo.get_project(project_id)
    if not project:
        flash("対象プロジェクトが見つかりません。", "error")
        return redirect(url_for("main.index"))

    project_repo.delete_project(project_id)
    for directory in get_config().summaries_root.glob(f"project_{project_id}"):
        rmtree(directory, ignore_errors=True)
    flash("プロジェクトを削除しました。", "success")
    return redirect(url_for("main.index"))


@bp.post("/projects/<int:project_id>/urls")
def add_project_url(project_id: int):
    shared_url = request.form.get("shared_url", "").strip()
    if not is_valid_http_url(shared_url):
        flash("有効なURLを入力してください。", "error")
        return redirect(url_for("main.index", project_id=project_id))

    _, url_repo, _ = repositories()
    try:
        url_repo.add_url(project_id, shared_url)
        flash("URLを登録しました。", "success")
    except sqlite3.IntegrityError:
        flash("このURLは既に同じプロジェクトへ登録されています。", "error")
    return redirect(url_for("main.index", project_id=project_id))


@bp.post("/projects/<int:project_id>/urls/<int:url_id>/retry")
def retry_failed_url(project_id: int, url_id: int):
    _, url_repo, _ = repositories()
    if url_repo.reset_failed_url(project_id, url_id):
        flash("failed URL を pending に戻しました。再実行できます。", "success")
    else:
        flash("再試行対象の failed URL が見つかりませんでした。", "warning")
    return redirect(url_for("main.index", project_id=project_id))


@bp.post("/projects/<int:project_id>/run")
def run_project(project_id: int):
    processor = ProjectProcessor(get_config())
    result = processor.process_project(project_id)
    category = "success" if result.summary_created or result.failed_count == 0 else "warning"
    flash(f"{result.project_name}: {result.message}", category)
    target_summary_id = result.summary_id if result.summary_id else None
    return redirect(url_for("main.index", project_id=project_id, summary_id=target_summary_id))


@bp.post("/run-all")
def run_all_projects():
    processor = ProjectProcessor(get_config())
    results = processor.process_all_projects()
    if not results:
        flash("対象プロジェクトがありません。", "warning")
        return redirect(url_for("main.index"))

    for result in results:
        category = "success" if result.summary_created or result.failed_count == 0 else "warning"
        flash(f"{result.project_name}: {result.message}", category)
    return redirect(url_for("main.index", project_id=results[0].project_id))


def is_valid_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

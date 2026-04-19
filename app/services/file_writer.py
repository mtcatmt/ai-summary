from __future__ import annotations

import re
from pathlib import Path

from ..config import AppConfig


class SummaryFileError(Exception):
    pass


def sanitize_filename(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", value)
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned.strip("._")


def project_output_dir(config: AppConfig, project_id: int, project_name: str) -> Path:
    directory = config.summaries_root / f"project_{project_id}"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def next_available_filename(directory: Path, base_name: str) -> str:
    candidate = f"{base_name}.md"
    counter = 2
    while (directory / candidate).exists():
        candidate = f"{base_name}_{counter}.md"
        counter += 1
    return candidate


def write_summary_file(
    *,
    config: AppConfig,
    project_id: int,
    project_name: str,
    title: str,
    markdown: str,
    date_suffix: str,
) -> str:
    directory = project_output_dir(config, project_id, project_name)
    safe_title = sanitize_filename(title)[:40] or "要約"
    base_name = f"{safe_title}_{date_suffix}"
    filename = next_available_filename(directory, base_name)
    target = directory / filename
    try:
        target.write_text(markdown, encoding="utf-8")
    except OSError as exc:
        raise SummaryFileError(f"要約ファイルを書き込めませんでした: {exc}") from exc
    return str(target.relative_to(config.root_dir))

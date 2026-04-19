from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app
from app.repositories.project_repository import ProjectRepository
from app.repositories.url_repository import UrlRepository


def main() -> None:
    app = create_app()
    config = app.config["APP_CONFIG"]
    projects = ProjectRepository(config)
    urls = UrlRepository(config)

    sample_projects = {
        "MVP検証": [
            "https://chatgpt.com/share/mvp-flow",
            "https://chatgpt.com/share/mvp-fail-case-fail",
        ],
        "調査メモ": [
            "https://chatgpt.com/share/research-notes",
        ],
    }

    for project_name, sample_urls in sample_projects.items():
        try:
            project_id = projects.create_project(project_name)
        except Exception:
            existing = next(
                (item for item in projects.list_projects() if item["project_name"] == project_name),
                None,
            )
            if not existing:
                continue
            project_id = existing["project_id"]

        for url in sample_urls:
            try:
                urls.add_url(project_id, url)
            except Exception:
                continue

    print("Seed completed.")


if __name__ == "__main__":
    main()

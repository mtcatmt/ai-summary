from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class AppConfig:
    root_dir: Path
    data_dir: Path
    db_path: Path
    summaries_root: Path
    openai_api_key: str
    openai_model: str
    secret_key: str
    basic_auth_username: str
    basic_auth_password: str

    @property
    def basic_auth_enabled(self) -> bool:
        return bool(self.basic_auth_username and self.basic_auth_password)

    @classmethod
    def load(cls) -> "AppConfig":
        root_dir = Path(__file__).resolve().parent.parent
        load_env_file(root_dir / ".env")
        data_dir = root_dir / "data"
        return cls(
            root_dir=root_dir,
            data_dir=data_dir,
            db_path=data_dir / "app.sqlite3",
            summaries_root=root_dir / "project_outputs",
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini",
            secret_key=os.getenv("FLASK_SECRET_KEY", "dev-secret-key"),
            basic_auth_username=os.getenv("APP_BASIC_AUTH_USER", "").strip(),
            basic_auth_password=os.getenv("APP_BASIC_AUTH_PASSWORD", "").strip(),
        )

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path

from sqlalchemy import URL


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    database_url: str | URL


@lru_cache
def get_settings() -> Settings:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        password_path = os.environ.get("DB_PASSWORD_FILE")
        password = Path(password_path).read_text(encoding="utf-8").strip() if password_path else ""
        if not password:
            raise RuntimeError("Configure DATABASE_URL or a PostgreSQL password file.")
        database_url = URL.create(
            "postgresql+psycopg",
            username=os.environ.get("DB_USER", "oee_app"),
            password=password,
            host=os.environ.get("DB_HOST", "db"),
            port=int(os.environ.get("DB_PORT", "5432")),
            database=os.environ.get("DB_NAME", "oee"),
        )
    return Settings(
        data_dir=Path(os.environ.get("DATA_DIR", "/data/basic/S01")),
        database_url=database_url,
    )

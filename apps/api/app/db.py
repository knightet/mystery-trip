"""DB 연결. psycopg 3 + DATABASE_URL(Supabase Session pooler)로만 접근한다 (AGENTS.md)."""

import os

from dotenv import load_dotenv

from app.paths import REPO_ROOT


def database_url() -> str | None:
    load_dotenv(REPO_ROOT / ".env")
    return os.getenv("DATABASE_URL") or None


def connect():
    import psycopg
    from psycopg.rows import dict_row

    url = database_url()
    if not url:
        raise RuntimeError("DATABASE_URL이 없습니다. 저장소 루트 .env에 넣으세요 (.env.example 참고).")
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=10, prepare_threshold=None)

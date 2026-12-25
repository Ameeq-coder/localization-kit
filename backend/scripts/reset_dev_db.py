from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

TURSO_DATABASE_URL_ENV = "TURSO_DATABASE_URL"
TURSO_AUTH_TOKEN_ENV = "TURSO_AUTH_TOKEN"

DROP_TABLES_IN_ORDER = (
    "project_record_translations",
    "project_included_strings",
    "junk_strings",
    "project_records",
    "google_translations",
    "llm_shortening_cache",
    "projects",
    "users",
)


def load_backend_env_defaults() -> None:
    env_path = REPO_ROOT / "backend" / ".env"
    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Drop all dev app tables and recreate them from backend/schema.sql."
    )
    parser.add_argument(
        "--db-url",
        help="Override TURSO_DATABASE_URL for this reset run.",
    )
    parser.add_argument(
        "--auth-token",
        help="Override TURSO_AUTH_TOKEN for this reset run.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Actually perform the destructive reset.",
    )
    return parser.parse_args()


def load_schema_sql() -> str:
    return (REPO_ROOT / "backend" / "schema.sql").read_text(encoding="utf-8")


def requires_auth_token(db_url: str) -> bool:
    normalized = (db_url or "").strip().lower()
    return normalized.startswith("libsql://") or normalized.startswith("https://")


@contextmanager
def get_connection(db_url: str, auth_token: str):
    if requires_auth_token(db_url):
        try:
            import libsql_experimental as libsql
        except Exception as exc:
            raise RuntimeError(
                f"Failed to import libsql_experimental for remote reset: {exc}"
            ) from exc

        kwargs = {}
        if auth_token:
            kwargs["auth_token"] = auth_token
        conn = libsql.connect(db_url, **kwargs)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
        finally:
            conn.close()
        return

    conn = sqlite3.connect(db_url)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
    finally:
        conn.close()


def iter_sql_statements(sql_text: str) -> list[str]:
    return [statement.strip() for statement in sql_text.split(";") if statement.strip()]


def main() -> int:
    args = parse_args()
    load_backend_env_defaults()

    db_url = (args.db_url or os.getenv(TURSO_DATABASE_URL_ENV) or "").strip()
    auth_token = (args.auth_token or os.getenv(TURSO_AUTH_TOKEN_ENV) or "").strip()
    if not db_url:
        raise RuntimeError(f"{TURSO_DATABASE_URL_ENV} is not configured.")
    if requires_auth_token(db_url) and not auth_token:
        raise RuntimeError(f"{TURSO_AUTH_TOKEN_ENV} is required for remote resets.")

    if not args.yes:
        print("Refusing to reset the database without --yes.")
        print(f"Target database: {db_url}")
        return 1

    schema_sql = load_schema_sql()

    print(f"Resetting database: {db_url}")
    with get_connection(db_url, auth_token) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        for table_name in DROP_TABLES_IN_ORDER:
            conn.execute(f"DROP TABLE IF EXISTS {table_name}")
        conn.commit()

        conn.execute("PRAGMA foreign_keys = ON")
        for statement in iter_sql_statements(schema_sql):
            conn.execute(statement)
        conn.commit()

    print("Database reset complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

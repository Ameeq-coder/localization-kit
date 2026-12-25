from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.services.translation_markers import FAILED_TRANSLATION_MARKERS

LOCAL_DB_PATH_ENV = "LOCAL_DB_PATH"

MARKER_TABLES = (
    ("project_record_translations", "translation_text"),
    ("google_translations", "translation"),
    ("llm_shortening_cache", "shortened_translation"),
)


def default_db_path() -> Path:
    configured = (os.getenv(LOCAL_DB_PATH_ENV) or "").strip()
    if configured:
        return Path(configured).expanduser()
    return REPO_ROOT / "backend" / "local.db"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Remove failed translation marker rows from the local LocalizationKit DB."
    )
    parser.add_argument(
        "--db-path",
        default=str(default_db_path()),
        help="Local SQLite/libSQL DB path. Defaults to LOCAL_DB_PATH or backend/local.db.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Delete rows. Without this flag the script only prints counts.",
    )
    return parser.parse_args()


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def count_marker_rows(conn: sqlite3.Connection, table_name: str, column_name: str) -> int:
    placeholders = ", ".join("?" for _ in FAILED_TRANSLATION_MARKERS)
    row = conn.execute(
        f"SELECT COUNT(*) FROM {table_name} WHERE {column_name} IN ({placeholders})",
        tuple(FAILED_TRANSLATION_MARKERS),
    ).fetchone()
    return int(row[0] or 0)


def delete_marker_rows(conn: sqlite3.Connection, table_name: str, column_name: str) -> int:
    placeholders = ", ".join("?" for _ in FAILED_TRANSLATION_MARKERS)
    conn.execute(
        f"DELETE FROM {table_name} WHERE {column_name} IN ({placeholders})",
        tuple(FAILED_TRANSLATION_MARKERS),
    )
    row = conn.execute("SELECT changes()").fetchone()
    return int(row[0] or 0)


def main() -> int:
    args = parse_args()
    db_path = Path(args.db_path).expanduser()

    if not db_path.exists():
        print(f"Database not found: {db_path}")
        return 1

    print(f"Database: {db_path}")
    print(f"Mode: {'apply' if args.apply else 'dry-run'}")

    total = 0
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        for table_name, column_name in MARKER_TABLES:
            if not table_exists(conn, table_name):
                print(f"{table_name}: table missing, skipped")
                continue

            count = count_marker_rows(conn, table_name, column_name)
            total += count
            if args.apply:
                deleted = delete_marker_rows(conn, table_name, column_name)
                print(f"{table_name}: deleted {deleted}")
            else:
                print(f"{table_name}: would delete {count}")

        if args.apply:
            conn.commit()

    print(f"Total marker rows: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Generator, Iterable, List, Optional

from models import (
    FIT_STATE_FIT,
    FIT_STATE_NONE,
    FIT_STATE_NOT_FIT,
    FontObj,
    LocalizedString,
    Project,
    StringRecord,
    User,
    fit_state_from_legacy_flags,
    normalize_fit_state,
)
from backend.services.translation_markers import is_storable_translation_text

logger = logging.getLogger(__name__)

try:
    from dotenv import load_dotenv
except Exception:  # pragma: no cover - optional dependency fallback
    load_dotenv = None


LOCAL_DB_PATH_ENV = "LOCAL_DB_PATH"
TURSO_DATABASE_URL_ENV = "TURSO_DATABASE_URL"
TURSO_AUTH_TOKEN_ENV = "TURSO_AUTH_TOKEN"
_PROJECT_RECORDS_INSERT_COLUMNS = (
    "project_id, record_key, row_index, source_language, source_content, "
    "created_at, updated_at"
)
_PROJECT_RECORDS_INSERT_FIELDS_PER_ROW = 7
_PROJECT_RECORD_TRANSLATIONS_INSERT_COLUMNS = (
    "project_record_id, lang_code, translation_text, fit_state, "
    "fits, needs_manual_review, created_at, updated_at"
)
_PROJECT_RECORD_TRANSLATIONS_INSERT_FIELDS_PER_ROW = 8
_PROJECT_RECORDS_INSERT_CHUNK_SIZE = 100
_TEXT_LOOKUP_CHUNK_SIZE = 200
_BASE_SCHEMA_SQL = (Path(__file__).resolve().parent.parent / "schema.sql").read_text(
    encoding="utf-8"
)
_OPTIONAL_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS project_record_translations (
        project_record_id INTEGER NOT NULL,
        lang_code TEXT NOT NULL,
        translation_text TEXT NOT NULL,
        fit_state TEXT NOT NULL DEFAULT 'none',
        fits INTEGER NOT NULL DEFAULT 0,
        needs_manual_review INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (project_record_id, lang_code),
        FOREIGN KEY (project_record_id) REFERENCES project_records(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS junk_strings (
        source_content TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS project_included_strings (
        project_id TEXT NOT NULL,
        source_content TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (project_id, source_content),
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_project_included_strings_project_id
    ON project_included_strings(project_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_project_records_project_record_key
    ON project_records(project_id, record_key)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_project_records_project_row_index
    ON project_records(project_id, row_index)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_project_records_project_row_order
    ON project_records(project_id, row_index, id)
    """,
)


def _load_env() -> None:
    if load_dotenv is None:
        return
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    else:
        load_dotenv()


def _utc_now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _default_local_db_path() -> str:
    return str(Path(__file__).resolve().parent.parent / "local.db")


def _iter_sql_statements(sql_text: str) -> List[str]:
    return [statement.strip() for statement in sql_text.split(";") if statement.strip()]


class TursoStore:
    """Turso-backed storage for users, projects, and project records."""

    def __init__(
        self,
        db_url: Optional[str] = None,
        auth_token: Optional[str] = None,
    ) -> None:
        _load_env()

        resolved_db_url = (
            db_url
            or os.getenv(LOCAL_DB_PATH_ENV)
            or _default_local_db_path()
        )
        self.db_url = resolved_db_url.strip()
        env_auth = os.getenv(TURSO_AUTH_TOKEN_ENV) or ""
        self.auth_token = (auth_token if auth_token is not None else env_auth).strip()

        if self._requires_auth_token(self.db_url) and not self.auth_token:
            raise RuntimeError(
                f"{TURSO_AUTH_TOKEN_ENV} is required for remote Turso connections."
            )

        try:
            import libsql_experimental as libsql
        except Exception as exc:  # pragma: no cover - import failure is environment-specific
            raise RuntimeError(f"Failed to import libsql_experimental: {exc}") from exc

        self._libsql = libsql
        self._base_schema_ensured = False
        self._optional_schema_ensured = False
        self._ensure_base_schema()

    @staticmethod
    def _requires_auth_token(db_url: str) -> bool:
        normalized = (db_url or "").strip().lower()
        return normalized.startswith("libsql://") or normalized.startswith("https://")

    @contextmanager
    def get_connection(self) -> Generator[Any, None, None]:
        kwargs: Dict[str, Any] = {}
        if self.auth_token:
            kwargs["auth_token"] = self.auth_token
        conn = self._libsql.connect(self.db_url, **kwargs)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _ensure_optional_schema(self) -> None:
        self._ensure_base_schema()
        if self._optional_schema_ensured:
            return

        with self.get_connection() as conn:
            for statement in _OPTIONAL_SCHEMA_STATEMENTS:
                conn.execute(statement)
            self._ensure_project_translation_fit_state_column(conn)
            self._backfill_missing_row_indexes(conn)
            conn.commit()

        self._optional_schema_ensured = True

    def _ensure_base_schema(self) -> None:
        if self._base_schema_ensured:
            return

        with self.get_connection() as conn:
            for statement in _iter_sql_statements(_BASE_SCHEMA_SQL):
                conn.execute(statement)
            conn.commit()

        self._base_schema_ensured = True

    @staticmethod
    def _ensure_project_translation_fit_state_column(conn: Any) -> None:
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(project_record_translations)").fetchall()
        }
        if not columns:
            return

        added_fit_state = False
        if "fit_state" not in columns:
            conn.execute(
                """
                ALTER TABLE project_record_translations
                ADD COLUMN fit_state TEXT NOT NULL DEFAULT 'none'
                """
            )
            added_fit_state = True

        conn.execute(
            """
            UPDATE project_record_translations
            SET fit_state = CASE
                WHEN needs_manual_review = 1 THEN ?
                WHEN fits = 1 THEN ?
                ELSE ?
            END
            WHERE fit_state IS NULL
               OR fit_state NOT IN (?, ?, ?)
               OR ?
            """,
            (
                FIT_STATE_NOT_FIT,
                FIT_STATE_FIT,
                FIT_STATE_NONE,
                FIT_STATE_NONE,
                FIT_STATE_FIT,
                FIT_STATE_NOT_FIT,
                1 if added_fit_state else 0,
            ),
        )

    @staticmethod
    def _backfill_missing_row_indexes(conn: Any) -> None:
        project_rows = conn.execute(
            """
            SELECT DISTINCT project_id
            FROM project_records
            WHERE row_index IS NULL
            """
        ).fetchall()
        for row in project_rows:
            project_id = row[0]
            conn.execute(
                """
                WITH ordered AS (
                    SELECT id,
                           ROW_NUMBER() OVER (ORDER BY id ASC) AS new_row_index
                    FROM project_records
                    WHERE project_id = ?
                )
                UPDATE project_records
                SET row_index = (
                        SELECT ordered.new_row_index
                        FROM ordered
                        WHERE ordered.id = project_records.id
                    )
                WHERE project_id = ?
                  AND row_index IS NULL
                """,
                (project_id, project_id),
            )

    @staticmethod
    def _chunked(values: List[Any], chunk_size: int = _TEXT_LOOKUP_CHUNK_SIZE) -> Iterable[List[Any]]:
        for index in range(0, len(values), chunk_size):
            yield values[index : index + chunk_size]

    # ==================== Users ====================
    def read_users(self) -> List[User]:
        with self.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT username, display_name, created_at
                FROM users
                ORDER BY created_at ASC
                """
            ).fetchall()
        return [User(username=row[0], display_name=row[1], created_at=row[2]) for row in rows]

    def get_user(self, username: str) -> Optional[User]:
        with self.get_connection() as conn:
            row = conn.execute(
                """
                SELECT username, display_name, created_at
                FROM users
                WHERE username = ?
                """,
                (username,),
            ).fetchone()
        if row is None:
            return None
        return User(username=row[0], display_name=row[1], created_at=row[2])

    def write_user(self, user: User) -> None:
        with self.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO users(username, display_name, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET
                    display_name = excluded.display_name,
                    created_at = excluded.created_at
                """,
                (user.username, user.display_name, user.created_at),
            )
            conn.commit()

    def write_users(self, users: Iterable[User]) -> None:
        rows = [(u.username, u.display_name, u.created_at) for u in users]
        if not rows:
            return
        with self.get_connection() as conn:
            conn.executemany(
                """
                INSERT INTO users(username, display_name, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(username) DO UPDATE SET
                    display_name = excluded.display_name,
                    created_at = excluded.created_at
                """,
                rows,
            )
            conn.commit()

    def delete_users_not_in(self, usernames: Iterable[str]) -> int:
        normalized = [username for username in dict.fromkeys(usernames) if username]
        with self.get_connection() as conn:
            if not normalized:
                conn.execute("DELETE FROM users")
            else:
                placeholders = ", ".join("?" for _ in normalized)
                conn.execute(
                    f"""
                    DELETE FROM users
                    WHERE username NOT IN ({placeholders})
                    """,
                    tuple(normalized),
                )
            changed = int(conn.execute("SELECT changes()").fetchone()[0])
            conn.commit()
        return changed

    # ==================== Projects ====================
    @staticmethod
    def _normalize_translation_mode(mode: Any) -> str:
        return "google_only" if mode == "google_only" else "google_only"

    @staticmethod
    def _project_from_row(row: Any) -> Project:
        return Project(
            id=row[0],
            name=row[1],
            user_username=row[2],
            created_at=row[3],
            updated_at=row[4],
            csv_filename=row[5],
            record_count=int(row[6] or 0),
            translation_mode=TursoStore._normalize_translation_mode(row[7]),
            llm_url=row[8],
        )

    def read_projects(self) -> List[Project]:
        with self.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, name, user_username, created_at, updated_at,
                       csv_filename, record_count, translation_mode, llm_url
                FROM projects
                ORDER BY updated_at DESC, created_at DESC
                """
            ).fetchall()
        return [self._project_from_row(row) for row in rows]

    def read_user_projects(self, username: str) -> List[Project]:
        with self.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, name, user_username, created_at, updated_at,
                       csv_filename, record_count, translation_mode, llm_url
                FROM projects
                WHERE user_username = ?
                ORDER BY updated_at DESC, created_at DESC
                """,
                (username,),
            ).fetchall()
        return [self._project_from_row(row) for row in rows]

    def write_project(self, project: Project) -> None:
        project.translation_mode = self._normalize_translation_mode(project.translation_mode)
        with self.get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO projects(
                    id, name, user_username, created_at, updated_at,
                    csv_filename, record_count, translation_mode, llm_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project.id,
                    project.name,
                    project.user_username,
                    project.created_at,
                    project.updated_at,
                    project.csv_filename,
                    project.record_count,
                    project.translation_mode,
                    project.llm_url,
                ),
            )
            conn.commit()

    def get_project(self, project_id: str) -> Optional[Project]:
        with self.get_connection() as conn:
            row = conn.execute(
                """
                SELECT id, name, user_username, created_at, updated_at,
                       csv_filename, record_count, translation_mode, llm_url
                FROM projects
                WHERE id = ?
                """,
                (project_id,),
            ).fetchone()
        if row is None:
            return None
        return self._project_from_row(row)

    def update_project(self, project_id: str, **fields: Any) -> bool:
        allowed_fields = {
            "name",
            "csv_filename",
            "record_count",
            "translation_mode",
            "llm_url",
            "updated_at",
        }

        updates = {k: v for k, v in fields.items() if k in allowed_fields}
        if not updates:
            return self.get_project(project_id) is not None
        if "translation_mode" in updates:
            updates["translation_mode"] = self._normalize_translation_mode(updates["translation_mode"])

        updates["updated_at"] = _utc_now_iso()
        assignments = ", ".join(f"{column} = ?" for column in updates.keys())
        params = list(updates.values()) + [project_id]

        with self.get_connection() as conn:
            conn.execute(
                f"UPDATE projects SET {assignments} WHERE id = ?",
                tuple(params),
            )
            changed = conn.execute("SELECT changes()").fetchone()[0]
            conn.commit()
        return int(changed) > 0

    def delete_project(self, project_id: str) -> bool:
        with self.get_connection() as conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            changed = conn.execute("SELECT changes()").fetchone()[0]
            conn.commit()
        return int(changed) > 0

    # ==================== Global Junk Strings ====================
    def read_junk_strings(self, source_texts: Optional[Iterable[str]] = None) -> set[str]:
        self._ensure_optional_schema()

        normalized = sorted({text for text in (source_texts or []) if text != ""})
        if not normalized:
            if source_texts is None:
                with self.get_connection() as conn:
                    rows = conn.execute("SELECT source_content FROM junk_strings").fetchall()
                return {row[0] for row in rows}
            return set()

        matches: set[str] = set()
        with self.get_connection() as conn:
            for chunk in self._chunked(normalized):
                placeholders = ", ".join("?" for _ in chunk)
                rows = conn.execute(
                    f"""
                    SELECT source_content
                    FROM junk_strings
                    WHERE source_content IN ({placeholders})
                    """,
                    tuple(chunk),
                ).fetchall()
                matches.update(row[0] for row in rows)
        return matches

    def write_junk_string(self, source_text: str) -> None:
        self._ensure_optional_schema()

        self.mark_source_texts_as_junk("", [source_text], delete_project_overrides=False)

    # ==================== Project Include Overrides ====================
    def read_project_included_strings(
        self,
        project_id: str,
        source_texts: Optional[Iterable[str]] = None,
    ) -> set[str]:
        self._ensure_optional_schema()

        normalized = sorted({text for text in (source_texts or []) if text != ""})
        if not normalized:
            if source_texts is None:
                with self.get_connection() as conn:
                    rows = conn.execute(
                        """
                        SELECT source_content
                        FROM project_included_strings
                        WHERE project_id = ?
                        """,
                        (project_id,),
                    ).fetchall()
                return {row[0] for row in rows}
            return set()

        matches: set[str] = set()
        with self.get_connection() as conn:
            for chunk in self._chunked(normalized):
                placeholders = ", ".join("?" for _ in chunk)
                rows = conn.execute(
                    f"""
                    SELECT source_content
                    FROM project_included_strings
                    WHERE project_id = ?
                    AND source_content IN ({placeholders})
                    """,
                    (project_id, *chunk),
                ).fetchall()
                matches.update(row[0] for row in rows)
        return matches

    def write_project_included_string(self, project_id: str, source_text: str) -> None:
        self._ensure_optional_schema()

        self.include_source_texts_for_project(project_id, [source_text])

    def delete_project_included_string(self, project_id: str, source_text: str) -> None:
        self._ensure_optional_schema()

        self._delete_project_included_strings(project_id, [source_text])

    def _upsert_junk_strings(
        self,
        conn: Any,
        source_texts: List[str],
        now: str,
        chunk_size: int = _PROJECT_RECORDS_INSERT_CHUNK_SIZE,
    ) -> int:
        if not source_texts:
            return 0

        placeholder = "(?, ?, ?)"
        inserted_chunks = 0
        rows = [(source_text, now, now) for source_text in source_texts]

        for chunk in self._chunked(rows, chunk_size):
            values_sql = ", ".join([placeholder] * len(chunk))
            params: List[Any] = []
            for row in chunk:
                params.extend(row)
            conn.execute(
                f"""
                INSERT INTO junk_strings(source_content, created_at, updated_at)
                VALUES {values_sql}
                ON CONFLICT(source_content)
                DO UPDATE SET updated_at = excluded.updated_at
                """,
                tuple(params),
            )
            inserted_chunks += 1

        return inserted_chunks

    def _upsert_project_included_strings(
        self,
        conn: Any,
        project_id: str,
        source_texts: List[str],
        now: str,
        chunk_size: int = _PROJECT_RECORDS_INSERT_CHUNK_SIZE,
    ) -> int:
        if not source_texts:
            return 0

        placeholder = "(?, ?, ?, ?)"
        inserted_chunks = 0
        rows = [
            (project_id, source_text, now, now)
            for source_text in source_texts
        ]

        for chunk in self._chunked(rows, chunk_size):
            values_sql = ", ".join([placeholder] * len(chunk))
            params: List[Any] = []
            for row in chunk:
                params.extend(row)
            conn.execute(
                f"""
                INSERT INTO project_included_strings(project_id, source_content, created_at, updated_at)
                VALUES {values_sql}
                ON CONFLICT(project_id, source_content)
                DO UPDATE SET updated_at = excluded.updated_at
                """,
                tuple(params),
            )
            inserted_chunks += 1

        return inserted_chunks

    def _delete_project_included_strings(self, project_id: str, source_texts: Iterable[str]) -> int:
        normalized = sorted({text for text in source_texts if text != ""})
        if not normalized:
            return 0

        with self.get_connection() as conn:
            deleted = self._delete_project_included_strings_in_connection(
                conn,
                project_id,
                normalized,
            )
            conn.commit()
        return deleted

    def _delete_project_included_strings_in_connection(
        self,
        conn: Any,
        project_id: str,
        source_texts: List[str],
    ) -> int:
        if not source_texts:
            return 0

        deleted_total = 0
        for chunk in self._chunked(source_texts):
            placeholders = ", ".join("?" for _ in chunk)
            conn.execute(
                f"""
                DELETE FROM project_included_strings
                WHERE project_id = ?
                AND source_content IN ({placeholders})
                """,
                (project_id, *chunk),
            )
            deleted_total += int(conn.execute("SELECT changes()").fetchone()[0])
        return deleted_total

    def mark_source_texts_as_junk(
        self,
        project_id: str,
        source_texts: Iterable[str],
        *,
        delete_project_overrides: bool = True,
    ) -> int:
        self._ensure_optional_schema()

        normalized = sorted({text for text in source_texts if text != ""})
        if not normalized:
            return 0

        now = _utc_now_iso()
        with self.get_connection() as conn:
            self._upsert_junk_strings(conn, normalized, now)
            if delete_project_overrides and project_id:
                self._delete_project_included_strings_in_connection(
                    conn,
                    project_id,
                    normalized,
                )
            conn.commit()
        return len(normalized)

    def include_source_texts_for_project(self, project_id: str, source_texts: Iterable[str]) -> int:
        self._ensure_optional_schema()

        normalized = sorted({text for text in source_texts if text != ""})
        if not normalized:
            return 0

        now = _utc_now_iso()
        with self.get_connection() as conn:
            self._upsert_project_included_strings(conn, project_id, normalized, now)
            conn.commit()
        return len(normalized)

    # ==================== Project Records ====================
    @staticmethod
    def _normalize_translation_value(lang: str, value: Any) -> tuple[str, str, bool, bool]:
        if isinstance(value, dict):
            fit_state = normalize_fit_state(value.get("fit_state"))
            if fit_state == FIT_STATE_NONE and (
                "fits" in value or "needs_manual_review" in value
            ):
                fit_state = fit_state_from_legacy_flags(
                    fits=value.get("fits"),
                    domanually=value.get("needs_manual_review"),
                )
            return (
                value.get("text", ""),
                fit_state,
                fit_state == FIT_STATE_FIT,
                fit_state == FIT_STATE_NOT_FIT,
            )

        if isinstance(value, LocalizedString):
            return (
                value.content,
                normalize_fit_state(value.fit_state),
                bool(value.fits),
                bool(value.domanually),
            )

        return (str(value), FIT_STATE_NONE, False, False)

    @staticmethod
    def _touch_project(conn: Any, project_id: str, now: str, csv_filename: Optional[str] = None) -> None:
        if csv_filename is None:
            conn.execute(
                """
                UPDATE projects
                SET updated_at = ?, record_count = (
                    SELECT COUNT(*) FROM project_records WHERE project_id = ?
                )
                WHERE id = ?
                """,
                (now, project_id, project_id),
            )
            return

        conn.execute(
            """
            UPDATE projects
            SET csv_filename = ?,
                updated_at = ?,
                record_count = (
                    SELECT COUNT(*) FROM project_records WHERE project_id = ?
                )
            WHERE id = ?
            """,
            (csv_filename, now, project_id, project_id),
        )

    @staticmethod
    def _reindex_project_records(conn: Any, project_id: str, now: str) -> None:
        conn.execute(
            """
            WITH ordered AS (
                SELECT id,
                       ROW_NUMBER() OVER (
                           ORDER BY row_index ASC, id ASC
                       ) AS new_row_index
                FROM project_records
                WHERE project_id = ?
            )
            UPDATE project_records
            SET row_index = (
                    SELECT ordered.new_row_index
                    FROM ordered
                    WHERE ordered.id = project_records.id
                ),
                updated_at = ?
            WHERE project_id = ?
            """,
            (project_id, now, project_id),
        )

    def _insert_project_records_in_chunks(
        self,
        conn: Any,
        rows: List[tuple[Any, ...]],
        chunk_size: int = _PROJECT_RECORDS_INSERT_CHUNK_SIZE,
    ) -> int:
        """Insert project records with multi-row VALUES statements to reduce round-trips."""
        if not rows:
            return 0

        placeholder = "(" + ", ".join(["?"] * _PROJECT_RECORDS_INSERT_FIELDS_PER_ROW) + ")"
        inserted_chunks = 0

        for i in range(0, len(rows), chunk_size):
            chunk = rows[i : i + chunk_size]
            values_sql = ", ".join([placeholder] * len(chunk))
            sql = (
                f"INSERT INTO project_records({_PROJECT_RECORDS_INSERT_COLUMNS}) "
                f"VALUES {values_sql}"
            )
            params: List[Any] = []
            for row in chunk:
                params.extend(row)
            conn.execute(sql, tuple(params))
            inserted_chunks += 1

        return inserted_chunks

    @staticmethod
    def _copy_font(source_font: FontObj) -> FontObj:
        return FontObj(
            font=source_font.font,
            font_size=source_font.font_size,
            available_width=source_font.available_width,
            available_height=source_font.available_height,
        )

    def _insert_project_record_translations_in_chunks(
        self,
        conn: Any,
        rows: List[tuple[Any, ...]],
        chunk_size: int = _PROJECT_RECORDS_INSERT_CHUNK_SIZE,
    ) -> int:
        if not rows:
            return 0

        placeholder = "(" + ", ".join(["?"] * _PROJECT_RECORD_TRANSLATIONS_INSERT_FIELDS_PER_ROW) + ")"
        inserted_chunks = 0

        for i in range(0, len(rows), chunk_size):
            chunk = rows[i : i + chunk_size]
            values_sql = ", ".join([placeholder] * len(chunk))
            sql = (
                f"INSERT INTO project_record_translations({_PROJECT_RECORD_TRANSLATIONS_INSERT_COLUMNS}) "
                f"VALUES {values_sql}"
            )
            params: List[Any] = []
            for row in chunk:
                params.extend(row)
            conn.execute(sql, tuple(params))
            inserted_chunks += 1

        return inserted_chunks

    @classmethod
    def _translation_rows_from_record(
        cls,
        project_record_id: int,
        translations: Dict[str, Any],
        now: str,
    ) -> List[tuple[Any, ...]]:
        rows: List[tuple[Any, ...]] = []
        for lang, value in sorted((translations or {}).items()):
            text, fit_state, fits, needs_manual_review = cls._normalize_translation_value(lang, value)
            if not is_storable_translation_text(text):
                continue
            rows.append(
                (
                    project_record_id,
                    lang,
                    text,
                    fit_state,
                    1 if fits else 0,
                    1 if needs_manual_review else 0,
                    now,
                    now,
                )
            )
        return rows

    def _read_project_record_translation_rows(
        self,
        conn: Any,
        record_ids: List[int],
    ) -> Dict[int, List[tuple[str, str, str]]]:
        if not record_ids:
            return {}

        rows_by_record_id: Dict[int, List[tuple[str, str, int, int]]] = {}
        for chunk in self._chunked(record_ids):
            placeholders = ", ".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT project_record_id, lang_code, translation_text, fit_state
                FROM project_record_translations
                WHERE project_record_id IN ({placeholders})
                ORDER BY project_record_id ASC, lang_code ASC
                """,
                tuple(chunk),
            ).fetchall()
            for record_id, lang_code, translation_text, fit_state in rows:
                normalized_record_id = int(record_id)
                rows_by_record_id.setdefault(normalized_record_id, []).append(
                    (
                        lang_code,
                        translation_text,
                        normalize_fit_state(fit_state),
                    )
                )
        return rows_by_record_id

    @classmethod
    def _build_translations(
        cls,
        translation_rows: List[tuple[str, str, str]],
        source_font: FontObj,
    ) -> Dict[str, LocalizedString]:
        parsed: Dict[str, LocalizedString] = {}
        for lang_code, text, fit_state in translation_rows:
            parsed[lang_code] = LocalizedString(
                language_code=lang_code,
                content=text or "",
                font_obj=cls._copy_font(source_font),
                fit_state=fit_state,
            )
        return parsed

    @classmethod
    def _record_from_row(
        cls,
        row: Any,
        translation_rows_by_record_id: Dict[int, List[tuple[str, str, int, int]]],
        *,
        includes_state: bool = False,
    ) -> StringRecord:
        record_id, record_key, row_index, source_language, source_content, *state = row

        source_font = FontObj()
        source = LocalizedString(
            language_code=source_language or "en",
            content=source_content or "",
            font_obj=source_font,
            fits=True,
            domanually=False,
        )
        translations = cls._build_translations(
            translation_rows_by_record_id.get(int(record_id), []),
            source_font,
        )
        record = StringRecord(
            key=record_key,
            row_index=int(row_index) if row_index is not None else -1,
            source=source,
            translations=translations,
        )

        if includes_state:
            is_junk, is_included_override = state
            record.is_junk = bool(is_junk)
            record.is_included_override = bool(is_included_override)

        return record

    def read_project_records(self, project_id: str) -> List[StringRecord]:
        self._ensure_optional_schema()

        with self.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, record_key, row_index, source_language, source_content
                FROM project_records
                WHERE project_id = ?
                ORDER BY row_index ASC, id ASC
                """,
                (project_id,),
            ).fetchall()

            translation_rows_by_record_id = self._read_project_record_translation_rows(
                conn,
                [int(row[0]) for row in rows],
            )

        return [self._record_from_row(row, translation_rows_by_record_id) for row in rows]

    def read_project_records_with_state(self, project_id: str) -> List[StringRecord]:
        self._ensure_optional_schema()

        with self.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT pr.id,
                       pr.record_key,
                       pr.row_index,
                       pr.source_language,
                       pr.source_content,
                       CASE
                           WHEN js.source_content IS NOT NULL AND pis.source_content IS NULL THEN 1
                           ELSE 0
                       END AS is_junk,
                       CASE
                           WHEN pis.source_content IS NOT NULL THEN 1
                           ELSE 0
                       END AS is_included_override
                FROM project_records pr
                LEFT JOIN junk_strings js
                    ON js.source_content = pr.source_content
                LEFT JOIN project_included_strings pis
                    ON pis.project_id = pr.project_id
                   AND pis.source_content = pr.source_content
                WHERE pr.project_id = ?
                ORDER BY pr.row_index ASC, pr.id ASC
                """,
                (project_id,),
            ).fetchall()

            translation_rows_by_record_id = self._read_project_record_translation_rows(
                conn,
                [int(row[0]) for row in rows],
            )

        return [
            self._record_from_row(row, translation_rows_by_record_id, includes_state=True)
            for row in rows
        ]

    def get_project_record_with_state(self, project_id: str, record_key: str) -> Optional[StringRecord]:
        self._ensure_optional_schema()

        with self.get_connection() as conn:
            row = conn.execute(
                """
                SELECT pr.id,
                       pr.record_key,
                       pr.row_index,
                       pr.source_language,
                       pr.source_content,
                       CASE
                           WHEN js.source_content IS NOT NULL AND pis.source_content IS NULL THEN 1
                           ELSE 0
                       END AS is_junk,
                       CASE
                           WHEN pis.source_content IS NOT NULL THEN 1
                           ELSE 0
                       END AS is_included_override
                FROM project_records pr
                LEFT JOIN junk_strings js
                    ON js.source_content = pr.source_content
                LEFT JOIN project_included_strings pis
                    ON pis.project_id = pr.project_id
                   AND pis.source_content = pr.source_content
                WHERE pr.project_id = ?
                  AND pr.record_key = ?
                LIMIT 1
                """,
                (project_id, record_key),
            ).fetchone()

            if row is None:
                return None

            translation_rows_by_record_id = self._read_project_record_translation_rows(
                conn,
                [int(row[0])],
            )

        return self._record_from_row(row, translation_rows_by_record_id, includes_state=True)

    def get_next_project_row_index(self, project_id: str) -> int:
        self._ensure_optional_schema()

        with self.get_connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(MAX(row_index), 0) + 1
                FROM project_records
                WHERE project_id = ?
                """,
                (project_id,),
            ).fetchone()
        return int(row[0] or 1)

    def update_project_record_source(self, project_id: str, row_index: int, value: str) -> bool:
        self._ensure_optional_schema()

        now = _utc_now_iso()

        with self.get_connection() as conn:
            conn.execute(
                """
                UPDATE project_records
                SET source_content = ?, updated_at = ?
                WHERE project_id = ? AND row_index = ?
                """,
                (value, now, project_id, row_index),
            )
            changed = int(conn.execute("SELECT changes()").fetchone()[0])
            if changed > 0:
                conn.execute(
                    "UPDATE projects SET updated_at = ? WHERE id = ?",
                    (now, project_id),
                )
            conn.commit()

        return changed > 0

    def insert_project_record(
        self,
        project_id: str,
        record: StringRecord,
        csv_filename: Optional[str] = None,
    ) -> None:
        self._ensure_optional_schema()

        now = _utc_now_iso()
        source = record.source or LocalizedString("en", "", FontObj())
        row_index = getattr(record, "row_index", None)
        has_explicit_row_index = row_index is not None and int(row_index) >= 1
        normalized_row_index = (
            self.get_next_project_row_index(project_id)
            if not has_explicit_row_index
            else int(row_index)
        )

        with self.get_connection() as conn:
            conn.execute(
                f"""
                INSERT INTO project_records({_PROJECT_RECORDS_INSERT_COLUMNS})
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    record.key,
                    normalized_row_index,
                    source.language_code or "en",
                    source.content or "",
                    now,
                    now,
                ),
            )
            project_record_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
            translation_rows = self._translation_rows_from_record(
                project_record_id,
                record.translations or {},
                now,
            )
            self._insert_project_record_translations_in_chunks(conn, translation_rows)
            self._touch_project(conn, project_id, now, csv_filename=csv_filename)
            conn.commit()

    def delete_project_records_by_row_indices(self, project_id: str, row_indices: List[int]) -> int:
        self._ensure_optional_schema()

        normalized_indices = sorted({int(index) for index in row_indices})
        if not normalized_indices:
            return 0

        placeholders = ", ".join("?" for _ in normalized_indices)
        now = _utc_now_iso()

        with self.get_connection() as conn:
            conn.execute(
                f"""
                DELETE FROM project_records
                WHERE project_id = ?
                AND row_index IN ({placeholders})
                """,
                (project_id, *normalized_indices),
            )
            deleted_count = int(conn.execute("SELECT changes()").fetchone()[0])
            if deleted_count > 0:
                self._reindex_project_records(conn, project_id, now)
                self._touch_project(conn, project_id, now)
            conn.commit()

        return deleted_count

    def write_project_records(
        self,
        project_id: str,
        records: List[StringRecord],
        csv_filename: Optional[str] = None,
    ) -> None:
        self._ensure_optional_schema()

        if self.get_project(project_id) is None:
            raise ValueError(f"Project {project_id} not found")

        overall_start = time.perf_counter()
        logger.info(
            "[extract][db] write_project_records start project_id=%s records=%s",
            project_id,
            len(records),
        )

        now = _utc_now_iso()

        with self.get_connection() as conn:
            delete_start = time.perf_counter()
            conn.execute("DELETE FROM project_records WHERE project_id = ?", (project_id,))
            delete_elapsed = time.perf_counter() - delete_start
            logger.info("[extract][db] delete_old elapsed=%.3fs", delete_elapsed)

            serialize_start = time.perf_counter()
            project_rows: List[tuple[Any, ...]] = []
            for position, record in enumerate(records, start=1):
                source = record.source or LocalizedString("en", "", FontObj())
                row_index = getattr(record, "row_index", None)
                has_explicit_row_index = row_index is not None and int(row_index) >= 1
                normalized_row_index = position if not has_explicit_row_index else int(row_index)
                project_rows.append(
                    (
                        project_id,
                        record.key,
                        normalized_row_index,
                        source.language_code or "en",
                        source.content or "",
                        now,
                        now,
                    )
                )
            serialize_elapsed = time.perf_counter() - serialize_start
            logger.info(
                "[extract][db] serialize_rows rows=%s elapsed=%.3fs",
                len(project_rows),
                serialize_elapsed,
            )

            if project_rows:
                insert_start = time.perf_counter()
                inserted_chunks = self._insert_project_records_in_chunks(conn, project_rows)
                record_insert_elapsed = time.perf_counter() - insert_start
                logger.info(
                    "[extract][db] bulk_insert_records elapsed=%.3fs chunks=%s",
                    record_insert_elapsed,
                    inserted_chunks,
                )

                mapping_start = time.perf_counter()
                inserted_rows = conn.execute(
                    """
                    SELECT id, record_key
                    FROM project_records
                    WHERE project_id = ?
                    """,
                    (project_id,),
                ).fetchall()
                record_id_by_key = {row[1]: int(row[0]) for row in inserted_rows}
                translation_rows: List[tuple[Any, ...]] = []
                for record in records:
                    project_record_id = record_id_by_key.get(record.key)
                    if project_record_id is None:
                        raise RuntimeError(
                            f"Inserted project record id missing for key {record.key}"
                        )
                    translation_rows.extend(
                        self._translation_rows_from_record(
                            project_record_id,
                            record.translations or {},
                            now,
                        )
                    )
                mapping_elapsed = time.perf_counter() - mapping_start
                logger.info(
                    "[extract][db] build_translation_rows rows=%s elapsed=%.3fs",
                    len(translation_rows),
                    mapping_elapsed,
                )

                translation_insert_start = time.perf_counter()
                inserted_translation_chunks = self._insert_project_record_translations_in_chunks(
                    conn,
                    translation_rows,
                )
                translation_insert_elapsed = time.perf_counter() - translation_insert_start
                logger.info(
                    "[extract][db] bulk_insert_translations elapsed=%.3fs chunks=%s",
                    translation_insert_elapsed,
                    inserted_translation_chunks,
                )

            project_update_start = time.perf_counter()
            self._touch_project(conn, project_id, now, csv_filename=csv_filename)
            project_update_elapsed = time.perf_counter() - project_update_start
            logger.info("[extract][db] project_update elapsed=%.3fs", project_update_elapsed)

            commit_start = time.perf_counter()
            conn.commit()
            commit_elapsed = time.perf_counter() - commit_start
            total_elapsed = time.perf_counter() - overall_start
            logger.info(
                "[extract][db] commit elapsed=%.3fs total_elapsed=%.3fs",
                commit_elapsed,
                total_elapsed,
            )

    def delete_project_records(self, project_id: str) -> None:
        self._ensure_optional_schema()

        with self.get_connection() as conn:
            conn.execute("DELETE FROM project_records WHERE project_id = ?", (project_id,))
            self._touch_project(conn, project_id, _utc_now_iso())
            conn.commit()

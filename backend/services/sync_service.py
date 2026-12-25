from __future__ import annotations

import os
import time
from typing import Any, Dict

from backend.storage.turso_store import TursoStore

REMOTE_TURSO_DATABASE_URL_ENV = "REMOTE_TURSO_DATABASE_URL"
REMOTE_TURSO_AUTH_TOKEN_ENV = "REMOTE_TURSO_AUTH_TOKEN"
_REMOTE_RESET_TABLES = (
    "project_record_translations",
    "project_included_strings",
    "junk_strings",
    "project_records",
    "projects",
    "users",
)


class RemotePushSyncService:
    """Push local source-of-truth data into an optional remote database."""

    def __init__(
        self,
        *,
        local_db_url: str | None = None,
        remote_db_url: str | None = None,
        remote_auth_token: str | None = None,
    ) -> None:
        self.local_store = TursoStore(db_url=local_db_url, auth_token="")

        resolved_remote_db_url = (remote_db_url or os.getenv(REMOTE_TURSO_DATABASE_URL_ENV) or "").strip()
        resolved_remote_auth_token = (
            remote_auth_token
            if remote_auth_token is not None
            else (os.getenv(REMOTE_TURSO_AUTH_TOKEN_ENV) or "").strip()
        )
        if not resolved_remote_db_url:
            raise RuntimeError(f"{REMOTE_TURSO_DATABASE_URL_ENV} is not configured.")

        self.remote_store = TursoStore(
            db_url=resolved_remote_db_url,
            auth_token=resolved_remote_auth_token,
        )

    def _clear_remote_source_of_truth_tables(self) -> None:
        with self.remote_store.get_connection() as conn:
            for table_name in _REMOTE_RESET_TABLES:
                conn.execute(f"DELETE FROM {table_name}")
            conn.commit()

    def push_to_remote(self) -> Dict[str, Any]:
        start = time.perf_counter()
        users = self.local_store.read_users()
        projects = self.local_store.read_projects()
        junk_strings = sorted(self.local_store.read_junk_strings())

        self._clear_remote_source_of_truth_tables()

        self.remote_store.write_users(users)
        for project in projects:
            self.remote_store.write_project(project)

        project_record_count = 0
        translation_count = 0
        included_string_count = 0

        for project in projects:
            records = self.local_store.read_project_records(project.id)
            project_record_count += len(records)
            translation_count += sum(len(record.translations or {}) for record in records)
            self.remote_store.write_project_records(
                project.id,
                records,
                csv_filename=project.csv_filename,
            )

        for source_text in junk_strings:
            self.remote_store.write_junk_string(source_text)

        for project in projects:
            included_strings = sorted(self.local_store.read_project_included_strings(project.id))
            included_string_count += len(included_strings)
            for source_text in included_strings:
                self.remote_store.write_project_included_string(project.id, source_text)

        return {
            "users": len(users),
            "projects": len(projects),
            "project_records": project_record_count,
            "project_record_translations": translation_count,
            "junk_strings": len(junk_strings),
            "project_included_strings": included_string_count,
            "elapsed_seconds": round(time.perf_counter() - start, 3),
        }

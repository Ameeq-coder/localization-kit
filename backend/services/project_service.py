from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple

from convertCSV_to_Models import convert_csv_bytes_to_string_records
from models import FontObj, LocalizedString, Project, StringRecord
from backend.services.junk_service import JunkService, active_records
from backend.services.xcode_import_service import (
    build_localized_records,
    extract_xcode_project_data,
    update_translation_cache_with_records,
)
from backend.storage.turso_store import TursoStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecordStateChange:
    key: str
    source_content: str


class ProjectService:
    """Service for managing projects and their records."""

    def __init__(self, store: TursoStore = None):
        self.store = store or TursoStore()
        self.junk_service = JunkService(self.store)

    def get_user_projects(self, username: str) -> List[Project]:
        return self.store.read_user_projects(username)

    def get_project(self, project_id: str) -> Optional[Project]:
        return self.store.get_project(project_id)

    def _require_project(self, project_id: str) -> Project:
        project = self.get_project(project_id)
        if project is None:
            raise LookupError(f"Project {project_id} not found")
        return project

    def _annotate_records(self, project_id: str, records: List[StringRecord]) -> List[StringRecord]:
        return self.junk_service.annotate_records(project_id, records)

    def _read_annotated_records(self, project_id: str) -> List[StringRecord]:
        return self.store.read_project_records_with_state(project_id)

    def create_project(self, username: str, name: str) -> Project:
        now = datetime.utcnow().isoformat() + "Z"
        project = Project(
            id=str(uuid.uuid4()),
            name=name,
            user_username=username,
            created_at=now,
            updated_at=now,
            csv_filename=None,
            record_count=0,
        )
        self.store.write_project(project)
        return project

    def update_llm_url(self, project_id: str, llm_url: Optional[str]) -> Optional[Project]:
        project = self.get_project(project_id)
        if project is None:
            return None
        self.store.update_project(project_id, llm_url=llm_url)
        project.llm_url = llm_url
        project.updated_at = datetime.utcnow().isoformat() + "Z"
        return project

    def delete_project(self, project_id: str) -> bool:
        return self.store.delete_project(project_id)

    def get_project_records(self, project_id: str) -> List[StringRecord]:
        self._require_project(project_id)
        return self._read_annotated_records(project_id)

    def get_project_with_records(self, project_id: str) -> Tuple[Project, List[StringRecord]]:
        project = self._require_project(project_id)
        return project, self._read_annotated_records(project_id)

    def save_project_records(self, project_id: str, records: List[StringRecord]) -> None:
        self._require_project(project_id)
        self.store.write_project_records(project_id, records)

    def save_project_csv(
        self, project_id: str, csv_content: bytes, filename: str
    ) -> List[StringRecord]:
        self._require_project(project_id)

        records = convert_csv_bytes_to_string_records(csv_content)
        self.store.write_project_records(project_id, records, csv_filename=filename)
        return self._annotate_records(project_id, records)

    def import_xcode_project(
        self, project_id: str, zip_content: bytes, filename: str
    ) -> List[StringRecord]:
        """Extract strings from an Xcode project zip and save as records."""
        from backend.services.parser_service import strings_to_records

        self._require_project(project_id)

        overall_start = time.perf_counter()
        logger.info(
            "[extract][project] start project_id=%s filename=%s bytes=%s",
            project_id,
            filename,
            len(zip_content),
        )

        parse_start = time.perf_counter()
        import_data = extract_xcode_project_data(zip_content)
        parse_elapsed = time.perf_counter() - parse_start
        logger.info(
            "[extract][project] parser_done swift_strings=%s localized_english_strings=%s elapsed=%.3fs",
            len(import_data.swift_strings),
            len(import_data.localizations.english_strings) if import_data.localizations else 0,
            parse_elapsed,
        )

        convert_start = time.perf_counter()
        existing_records = self._read_annotated_records(project_id)

        if import_data.localizations is None:
            logger.info(
                "[extract][project] import_mode=swift_only existing_records=%s",
                len(existing_records),
            )
            # Use the localization-aware builder even for Swift-only imports so
            # new projects can reuse trusted translations from the shared cache.
            records = build_localized_records(
                swift_strings=import_data.swift_strings,
                localized_english_strings=[],
                localized_translations_by_lang={},
                existing_records=existing_records,
            )
            annotated_records = self._annotate_records(project_id, records)
            update_translation_cache_with_records(active_records(annotated_records))
        else:
            logger.info(
                "[extract][project] import_mode=localization_merge languages=%s",
                sorted(import_data.localizations.translations_by_lang),
            )
            records = build_localized_records(
                swift_strings=import_data.swift_strings,
                localized_english_strings=import_data.localizations.english_strings,
                localized_translations_by_lang=import_data.localizations.translations_by_lang,
                existing_records=existing_records,
            )
            annotated_records = self._annotate_records(project_id, records)
            update_translation_cache_with_records(active_records(annotated_records))
        convert_elapsed = time.perf_counter() - convert_start
        logger.info(
            "[extract][project] records_built count=%s elapsed=%.3fs",
            len(records),
            convert_elapsed,
        )

        write_start = time.perf_counter()
        self.store.write_project_records(project_id, records, csv_filename=filename)
        write_elapsed = time.perf_counter() - write_start
        total_elapsed = time.perf_counter() - overall_start
        logger.info(
            "[extract][project] db_write_done elapsed=%.3fs total_elapsed=%.3fs",
            write_elapsed,
            total_elapsed,
        )
        return self._annotate_records(project_id, records)

    def update_source_text(
        self, project_id: str, row_index: int, column: str, value: str
    ) -> str:
        self._require_project(project_id)

        if column not in ("source_text", "Text"):
            raise ValueError("Only 'Text' updates are supported")

        updated = self.store.update_project_record_source(project_id, row_index, str(value))
        if not updated:
            raise LookupError(f"Record with row_index {row_index} not found")

        return str(value)

    def append_row(self, project_id: str, value: str) -> StringRecord:
        self._require_project(project_id)

        next_row_index = self.store.get_next_project_row_index(project_id)

        record = StringRecord(
            key=uuid.uuid4().hex,
            row_index=next_row_index,
            source=LocalizedString(
                language_code="en",
                content=value,
                font_obj=FontObj(),
                fits=True,
                domanually=False,
            ),
            translations={},
        )
        self.store.insert_project_record(project_id, record)
        return record

    def delete_rows(self, project_id: str, row_indices: List[int]) -> int:
        """Delete multiple rows at once and re-index the remaining records."""
        if not row_indices:
            return 0
        self._require_project(project_id)

        deleted_count = self.store.delete_project_records_by_row_indices(project_id, row_indices)
        if deleted_count == 0:
            raise LookupError("No records matched the provided row indices")

        project = self.get_project(project_id)
        return int(project.record_count if project else 0)

    def mark_records_as_junk(
        self,
        project_id: str,
        changes: List[RecordStateChange],
    ) -> List[dict[str, str | bool]]:
        self._require_project(project_id)
        if not changes:
            return []

        self.junk_service.mark_strings_as_junk(
            project_id,
            [change.source_content for change in changes],
        )
        return [
            {
                "key": change.key,
                "source_content": change.source_content,
                "is_junk": True,
                "is_included_override": False,
            }
            for change in changes
        ]

    def include_records_for_project(
        self,
        project_id: str,
        changes: List[RecordStateChange],
    ) -> List[dict[str, str | bool]]:
        self._require_project(project_id)
        if not changes:
            return []

        self.junk_service.include_strings_for_project(
            project_id,
            [change.source_content for change in changes],
        )
        return [
            {
                "key": change.key,
                "source_content": change.source_content,
                "is_junk": False,
                "is_included_override": True,
            }
            for change in changes
        ]

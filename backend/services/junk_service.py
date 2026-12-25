from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Set

from models import StringRecord


@dataclass(frozen=True)
class JunkState:
    global_junk_strings: Set[str]
    included_strings: Set[str]


def _record_source_text(record: StringRecord) -> str:
    if record.source is None:
        return ""
    return record.source.content or ""


def active_records(records: Iterable[StringRecord]) -> List[StringRecord]:
    return [record for record in records if not getattr(record, "is_junk", False)]


def junk_records(records: Iterable[StringRecord]) -> List[StringRecord]:
    return [record for record in records if getattr(record, "is_junk", False)]


class JunkService:
    def __init__(self, store) -> None:
        self.store = store

    def get_project_junk_state(self, project_id: str, source_texts: Iterable[str]) -> JunkState:
        texts = [text for text in source_texts if text != ""]
        if not texts:
            return JunkState(global_junk_strings=set(), included_strings=set())

        unique_texts = sorted(set(texts))
        return JunkState(
            global_junk_strings=self.store.read_junk_strings(unique_texts),
            included_strings=self.store.read_project_included_strings(project_id, unique_texts),
        )

    def annotate_records(self, project_id: str, records: List[StringRecord]) -> List[StringRecord]:
        state = self.get_project_junk_state(
            project_id,
            (_record_source_text(record) for record in records),
        )

        for record in records:
            source_text = _record_source_text(record)
            is_included_override = source_text in state.included_strings
            is_junk = source_text in state.global_junk_strings and not is_included_override
            record.is_included_override = is_included_override
            record.is_junk = is_junk

        return records

    def mark_string_as_junk(self, project_id: str, source_text: str) -> None:
        if source_text == "":
            raise ValueError("Cannot mark an empty source string as junk")
        self.mark_strings_as_junk(project_id, [source_text])

    def include_string_for_project(self, project_id: str, source_text: str) -> None:
        if source_text == "":
            raise ValueError("Cannot include an empty source string")
        self.include_strings_for_project(project_id, [source_text])

    def mark_strings_as_junk(self, project_id: str, source_texts: Iterable[str]) -> int:
        texts = [text for text in source_texts if text != ""]
        if not texts:
            raise ValueError("Cannot mark an empty source string as junk")
        return self.store.mark_source_texts_as_junk(project_id, texts)

    def include_strings_for_project(self, project_id: str, source_texts: Iterable[str]) -> int:
        texts = [text for text in source_texts if text != ""]
        if not texts:
            raise ValueError("Cannot include an empty source string")
        return self.store.include_source_texts_for_project(project_id, texts)

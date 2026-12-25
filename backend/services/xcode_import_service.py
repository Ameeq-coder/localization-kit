from __future__ import annotations

import io
import logging
import re
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List

from backend.services.parser_service import extract_strings_from_zip
from backend.services.translation_markers import is_storable_translation_text
from models import (
    FIT_STATE_FIT,
    FIT_STATE_NONE,
    FIT_STATE_NOT_FIT,
    FontObj,
    LocalizedString,
    SOURCE_LANGUAGE,
    StringRecord,
    TARGET_LANGUAGE_CODES,
    fit_state_from_legacy_flags,
    normalize_fit_state,
)

logger = logging.getLogger(__name__)

_LOCALIZATION_ROOT = "Localization"
_LOCALIZABLES_FILENAME = "Localizable.strings"
_LOCALIZABLES_LINE_RE = re.compile(r'^\s*"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)"\s*;\s*$')
_ZIP_METADATA_ROOT = "__MACOSX"


@dataclass(frozen=True)
class LocalizationImportBundle:
    english_strings: List[str]
    translations_by_lang: dict[str, dict[str, str]]


@dataclass(frozen=True)
class XcodeProjectImportData:
    swift_strings: List[str]
    localizations: LocalizationImportBundle | None


@dataclass(frozen=True)
class ParsedLocalizableStrings:
    entries: dict[str, str]
    total_lines: int
    matched_lines: int
    empty_values: int
    duplicate_keys: int


def _pick_shorter_text(current: str | None, candidate: str | None) -> str | None:
    if candidate is None or candidate == "":
        return current
    if current is None or current == "":
        return candidate
    if len(candidate) < len(current):
        return candidate
    return current


def _get_translation_cache() -> Any | None:
    try:
        from translate_and_attach import translation_cache
    except Exception as exc:
        logger.warning("Translation cache unavailable during Xcode import: %s", exc)
        return None
    return translation_cache


def _translation_text(value: Any) -> str:
    if isinstance(value, LocalizedString):
        text = value.content or ""
        return text if is_storable_translation_text(text) else ""
    if isinstance(value, dict):
        text = str(value.get("text", "") or "")
        return text if is_storable_translation_text(text) else ""
    text = str(value or "")
    return text if is_storable_translation_text(text) else ""


def _translation_fit_state(value: Any) -> str:
    if isinstance(value, LocalizedString):
        return normalize_fit_state(value.fit_state)
    if isinstance(value, dict):
        fit_state = normalize_fit_state(value.get("fit_state"))
        if fit_state == FIT_STATE_NONE and ("fits" in value or "needs_manual_review" in value):
            return fit_state_from_legacy_flags(
                fits=value.get("fits"),
                domanually=value.get("needs_manual_review"),
            )
        return fit_state
    return FIT_STATE_NONE


def _split_zip_path(filename: str) -> list[str]:
    return [part for part in filename.split("/") if part]


def _detect_archive_root(infos: list[zipfile.ZipInfo]) -> str | None:
    first_components: set[str] = set()
    saw_nested_path = False

    for info in infos:
        parts = _split_zip_path(info.filename)
        if not parts or parts[0] == _ZIP_METADATA_ROOT:
            continue
        first_components.add(parts[0])
        if len(parts) > 1:
            saw_nested_path = True
        if len(first_components) > 1:
            return None

    if not saw_nested_path or len(first_components) != 1:
        return None

    archive_root = next(iter(first_components))
    if archive_root == _LOCALIZATION_ROOT:
        return None
    return archive_root


def _extract_localizable_parts(parts: list[str], archive_root: str | None) -> list[str] | None:
    if not parts or parts[0] == _ZIP_METADATA_ROOT:
        return None

    relative_parts = parts[1:] if archive_root and parts[0] == archive_root else parts

    for idx in range(len(relative_parts) - 1):
        if (
            relative_parts[idx].endswith(".lproj")
            and relative_parts[idx + 1] == _LOCALIZABLES_FILENAME
        ):
            return relative_parts[idx:]

    return None


def _parse_localizable_strings(content: str) -> ParsedLocalizableStrings:
    entries: dict[str, str] = {}
    matched_lines = 0
    empty_values = 0
    duplicate_keys = 0
    lines = content.splitlines()

    for line in lines:
        match = _LOCALIZABLES_LINE_RE.match(line)
        if not match:
            continue

        matched_lines += 1
        key, value = match.groups()
        if value == "":
            empty_values += 1
            continue
        if key in entries:
            duplicate_keys += 1
        entries[key] = _pick_shorter_text(entries.get(key), value) or value

    return ParsedLocalizableStrings(
        entries=entries,
        total_lines=len(lines),
        matched_lines=matched_lines,
        empty_values=empty_values,
        duplicate_keys=duplicate_keys,
    )


def _count_translations_by_lang(translations_by_lang: Dict[str, Dict[str, str]]) -> Dict[str, int]:
    return {
        lang: len(entries)
        for lang, entries in sorted(translations_by_lang.items())
        if entries
    }


def _fit_state_priority(fit_state: str) -> int:
    normalized = normalize_fit_state(fit_state)
    if normalized == FIT_STATE_FIT:
        return 2
    if normalized == FIT_STATE_NOT_FIT:
        return 1
    return 0


def _pick_better_translation(
    current: tuple[str, str] | None,
    candidate: tuple[str, str] | None,
) -> tuple[str, str] | None:
    if candidate is None or not (candidate[0] or "").strip():
        return current
    if current is None or not (current[0] or "").strip():
        return candidate

    current_priority = _fit_state_priority(current[1])
    candidate_priority = _fit_state_priority(candidate[1])
    if candidate_priority > current_priority:
        return candidate
    if candidate_priority < current_priority:
        return current
    if len(candidate[0].strip()) < len(current[0].strip()):
        return candidate
    return current


def parse_localizable_strings(content: str) -> dict[str, str]:
    """Parse a Localizable.strings file into an ordered key/value mapping."""
    return _parse_localizable_strings(content).entries


def extract_localizations_from_zip(zip_content: bytes) -> LocalizationImportBundle | None:
    localization_entries: dict[str, list[tuple[str, str]]] = {}
    detected_files: list[str] = []

    with zipfile.ZipFile(io.BytesIO(zip_content)) as zf:
        archive_root = _detect_archive_root(zf.infolist())
        logger.info("[extract][localization] archive_root=%s", archive_root or "<none>")
        for info in zf.infolist():
            parts = _split_zip_path(info.filename)
            localization_parts = _extract_localizable_parts(parts, archive_root)
            is_localization_entry = (
                localization_parts is not None
                and len(localization_parts) >= 2
                and localization_parts[-2].endswith(".lproj")
                and localization_parts[-1] == _LOCALIZABLES_FILENAME
            )
            if not is_localization_entry:
                continue

            try:
                raw = zf.read(info.filename)
            except Exception:
                continue

            assert localization_parts is not None
            lang = localization_parts[-2][:-6]
            detected_files.append("/".join(localization_parts))
            localization_entries.setdefault(lang, []).append(
                (
                    info.filename,
                    raw.decode("utf-8-sig", errors="replace"),
                )
            )

    if not localization_entries:
        logger.info(
            "[extract][localization] no_files_found root=%s expected_file=%s search_depth=%s",
            _LOCALIZATION_ROOT,
            _LOCALIZABLES_FILENAME,
            2,
        )
        return None

    parsed_by_lang: dict[str, dict[str, str]] = {}
    logger.info(
        "[extract][localization] detected files=%s languages=%s",
        sorted(detected_files),
        sorted(localization_entries),
    )
    for lang, files in sorted(localization_entries.items()):
        merged_entries = parsed_by_lang.setdefault(lang, {})
        for path, content in files:
            parsed = _parse_localizable_strings(content)
            for key, value in parsed.entries.items():
                merged_entries[key] = _pick_shorter_text(merged_entries.get(key), value) or value
            logger.info(
                "[extract][localization] parsed language=%s file=%s lines=%s matched=%s imported=%s empty_values=%s duplicate_keys=%s",
                lang,
                path,
                parsed.total_lines,
                parsed.matched_lines,
                len(parsed.entries),
                parsed.empty_values,
                parsed.duplicate_keys,
            )

    english_entries = parsed_by_lang.get(SOURCE_LANGUAGE)
    if not english_entries:
        logger.info(
            "[extract][localization] skipping import because %s.lproj is missing detected_languages=%s",
            SOURCE_LANGUAGE,
            sorted(parsed_by_lang),
        )
        return None

    english_strings = list(english_entries.keys())
    translations_by_lang: dict[str, dict[str, str]] = {}

    for lang, entries in parsed_by_lang.items():
        if lang == SOURCE_LANGUAGE:
            continue

        lang_translations: dict[str, str] = {}
        for english_key in english_strings:
            value = entries.get(english_key)
            if value:
                lang_translations[english_key] = value

        if lang_translations:
            translations_by_lang[lang] = lang_translations

    logger.info(
        "[extract][localization] ready english_strings=%s languages=%s translation_counts=%s",
        len(english_strings),
        sorted(translations_by_lang),
        _count_translations_by_lang(translations_by_lang),
    )

    return LocalizationImportBundle(
        english_strings=english_strings,
        translations_by_lang=translations_by_lang,
    )


def extract_xcode_project_data(zip_content: bytes) -> XcodeProjectImportData:
    import_data = XcodeProjectImportData(
        swift_strings=extract_strings_from_zip(zip_content),
        localizations=extract_localizations_from_zip(zip_content),
    )
    logger.info(
        "[extract][xcode] summary swift_strings=%s localization_enabled=%s localization_languages=%s localized_english_strings=%s",
        len(import_data.swift_strings),
        import_data.localizations is not None,
        sorted(import_data.localizations.translations_by_lang)
        if import_data.localizations
        else [],
        len(import_data.localizations.english_strings) if import_data.localizations else 0,
    )
    return import_data


def _index_existing_records(
    records: List[StringRecord],
) -> tuple[Dict[str, str], Dict[str, Dict[str, tuple[str, str]]]]:
    keys_by_english: Dict[str, str] = {}
    translations_by_english: Dict[str, Dict[str, tuple[str, str]]] = {}

    for record in records:
        english = record.source.content or ""
        if not english:
            continue

        keys_by_english.setdefault(english, record.key)
        lang_map = translations_by_english.setdefault(english, {})
        for lang, value in (record.translations or {}).items():
            if lang == SOURCE_LANGUAGE:
                continue
            text = _translation_text(value)
            if not is_storable_translation_text(text):
                continue
            current = lang_map.get(lang)
            chosen = _pick_better_translation(current, (text, _translation_fit_state(value)))
            if chosen is not None:
                lang_map[lang] = chosen

    return keys_by_english, translations_by_english


def _transpose_localizations(
    translations_by_lang: Dict[str, Dict[str, str]]
) -> Dict[str, Dict[str, tuple[str, str]]]:
    by_english: Dict[str, Dict[str, tuple[str, str]]] = {}
    for lang, entries in (translations_by_lang or {}).items():
        if lang == SOURCE_LANGUAGE:
            continue
        for english, translation in entries.items():
            if not translation:
                continue
            lang_map = by_english.setdefault(english, {})
            current = lang_map.get(lang)
            chosen = _pick_better_translation(current, (translation, FIT_STATE_FIT))
            if chosen is not None:
                lang_map[lang] = chosen
    return by_english


def _merge_english_strings(swift_strings: List[str], localized_english_strings: List[str]) -> List[str]:
    ordered: List[str] = []
    seen: set[str] = set()

    for english in list(swift_strings) + list(localized_english_strings):
        if english in seen:
            continue
        seen.add(english)
        ordered.append(english)

    return ordered


def _read_cached_translations(
    english_texts: List[str],
    languages: List[str],
    cache: Any | None = None,
) -> Dict[str, Dict[str, str]]:
    cached_with_fit_state = _read_cached_translations_with_fit_state(english_texts, languages, cache=cache)
    return {
        english: {
            lang: text
            for lang, (text, _fit_state) in per_english.items()
        }
        for english, per_english in cached_with_fit_state.items()
    }


def _read_cached_translations_with_fit_state(
    english_texts: List[str],
    languages: List[str],
    cache: Any | None = None,
) -> Dict[str, Dict[str, tuple[str, str]]]:
    cache_client = cache or _get_translation_cache()
    if cache_client is None or not english_texts or not languages:
        logger.info(
            "[extract][localization] cache_read_skipped texts=%s languages=%s has_cache=%s",
            len(english_texts),
            len(languages),
            cache_client is not None,
        )
        return {}

    try:
        if hasattr(cache_client, "get_many_with_fit_state"):
            cached = cache_client.get_many_with_fit_state(english_texts, languages)
        else:
            cached = {
                english: {
                    lang: (text, FIT_STATE_NONE)
                    for lang, text in per_english.items()
                }
                for english, per_english in cache_client.get_many(english_texts, languages).items()
            }
        cached_pairs = sum(
            1
            for per_text in cached.values()
            for text, _fit_state in per_text.values()
            if text
        )
        logger.info(
            "[extract][localization] cache_read texts=%s languages=%s cached_pairs=%s",
            len(english_texts),
            len(languages),
            cached_pairs,
        )
        return cached
    except Exception as exc:
        logger.warning("Failed to read translation cache during Xcode import: %s", exc)
        return {}


def build_localized_records(
    swift_strings: List[str],
    localized_english_strings: List[str],
    localized_translations_by_lang: Dict[str, Dict[str, str]],
    existing_records: List[StringRecord],
    cache: Any | None = None,
) -> List[StringRecord]:
    english_strings = _merge_english_strings(swift_strings, localized_english_strings)
    existing_keys, existing_translations = _index_existing_records(existing_records)
    imported_translations = _transpose_localizations(localized_translations_by_lang)
    logger.info(
        "[extract][localization] merge_start swift_strings=%s localized_english_strings=%s merged_english_strings=%s existing_records=%s imported_languages=%s imported_counts=%s",
        len(swift_strings),
        len(localized_english_strings),
        len(english_strings),
        len(existing_records),
        sorted(localized_translations_by_lang),
        _count_translations_by_lang(localized_translations_by_lang),
    )

    cache_languages = set(TARGET_LANGUAGE_CODES)
    for per_english in imported_translations.values():
        cache_languages.update(per_english.keys())
    for per_english in existing_translations.values():
        cache_languages.update(per_english.keys())

    cached_translations = _read_cached_translations_with_fit_state(
        english_texts=english_strings,
        languages=sorted(lang for lang in cache_languages if lang != SOURCE_LANGUAGE),
        cache=cache,
    )

    records: List[StringRecord] = []
    selected_sources: Counter[str] = Counter()
    translation_counts_by_lang: Counter[str] = Counter()
    translated_records = 0
    for row_index, english in enumerate(english_strings, start=1):
        source = LocalizedString(
            language_code=SOURCE_LANGUAGE,
            content=english,
            font_obj=FontObj(),
            fit_state=FIT_STATE_FIT,
        )

        translations: Dict[str, LocalizedString] = {}
        imported_for_text = imported_translations.get(english, {})
        existing_for_text = existing_translations.get(english, {})
        cached_for_text = cached_translations.get(english, {})
        all_languages = set(imported_for_text) | set(existing_for_text) | set(cached_for_text)

        for lang in sorted(all_languages):
            if lang == SOURCE_LANGUAGE:
                continue
            chosen_entry: tuple[str, str] | None = None
            chosen_source: str | None = None
            for candidate_source, candidate in (
                ("localization_files", imported_for_text.get(lang)),
                ("project_records", existing_for_text.get(lang)),
                ("global_cache", cached_for_text.get(lang)),
            ):
                updated = _pick_better_translation(chosen_entry, candidate)
                if updated != chosen_entry and updated is not None:
                    chosen_entry = updated
                    chosen_source = candidate_source
            if chosen_entry is None or not chosen_entry[0]:
                continue

            translations[lang] = LocalizedString(
                language_code=lang,
                content=chosen_entry[0],
                font_obj=FontObj(),
                fit_state=chosen_entry[1],
            )
            if chosen_source is not None:
                selected_sources[chosen_source] += 1
            translation_counts_by_lang[lang] += 1

        if translations:
            translated_records += 1
        records.append(
            StringRecord(
                key=existing_keys.get(english, uuid.uuid4().hex),
                row_index=row_index,
                source=source,
                translations=translations,
            )
        )

    logger.info(
        "[extract][localization] merge_done records=%s translated_records=%s total_translations=%s source_wins=%s translations_by_lang=%s",
        len(records),
        translated_records,
        sum(translation_counts_by_lang.values()),
        dict(sorted(selected_sources.items())),
        dict(sorted(translation_counts_by_lang.items())),
    )
    return records


def update_translation_cache_with_records(records: List[StringRecord], cache: Any | None = None) -> None:
    cache_client = cache or _get_translation_cache()
    if cache_client is None:
        logger.info("[extract][localization] cache_update_skipped reason=no_cache_client")
        return

    deduped: Dict[tuple[str, str], tuple[str, str]] = {}
    languages: set[str] = set()
    english_texts: List[str] = []

    for record in records:
        english = record.source.content or ""
        if not english:
            continue
        english_texts.append(english)
        for lang, value in (record.translations or {}).items():
            if lang == SOURCE_LANGUAGE:
                continue
            text = _translation_text(value)
            if not text:
                continue
            key = (english, lang)
            current = deduped.get(key)
            chosen = _pick_better_translation(current, (text, _translation_fit_state(value)))
            if chosen is not None:
                deduped[key] = chosen
            languages.add(lang)

    if not deduped:
        logger.info("[extract][localization] cache_update_skipped reason=no_translations")
        return

    logger.info(
        "[extract][localization] cache_update_start candidate_pairs=%s languages=%s",
        len(deduped),
        sorted(languages),
    )
    existing_cache = _read_cached_translations(
        english_texts=sorted(set(english_texts)),
        languages=sorted(languages),
        cache=cache_client,
    )

    updates_with_fit_state: List[tuple[str, str, str, str]] = []
    for (english, lang), (text, fit_state) in deduped.items():
        cached_text = existing_cache.get(english, {}).get(lang)
        best = text if fit_state == FIT_STATE_FIT else _pick_shorter_text(cached_text, text)
        if best == text and text != cached_text:
            updates_with_fit_state.append((english, lang, text, fit_state))
        elif cached_text == text and fit_state == FIT_STATE_FIT:
            updates_with_fit_state.append((english, lang, text, fit_state))

    if not updates_with_fit_state:
        logger.info(
            "[extract][localization] cache_update_skipped reason=no_shorter_values candidate_pairs=%s",
            len(deduped),
        )
        return

    try:
        if hasattr(cache_client, "set_many_with_fit_state"):
            cache_client.set_many_with_fit_state(updates_with_fit_state)
        else:
            cache_client.set_many(
                [(english, lang, text) for english, lang, text, _fit_state in updates_with_fit_state]
            )
        logger.info(
            "[extract][localization] cache_update_done updates=%s languages=%s",
            len(updates_with_fit_state),
            sorted({lang for _, lang, _, _ in updates_with_fit_state}),
        )
    except Exception as exc:
        logger.warning("Failed to update translation cache during Xcode import: %s", exc)

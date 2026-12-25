# translate_and_attach.py
from __future__ import annotations

import time
import logging
import os
import random
import html
from typing import Callable, Dict, List, Tuple
from contextlib import contextmanager
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from models import (
    FIT_STATE_FIT,
    FIT_STATE_NONE,
    LocalizedString,
    SOURCE_LANGUAGE,
    TARGET_LANGUAGE_CODES,
    normalize_fit_state,
)
from backend.services.translation_markers import (
    FAILED_TRANSLATION_MARKERS,
    TEXT_TOO_LONG_TEXT,
    TRANSLATION_FAILED_TEXT,
    is_failed_translation_marker,
    is_storable_translation_text,
)

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Cache configuration
LOCAL_DB_PATH_ENV = "LOCAL_DB_PATH"
TURSO_DATABASE_URL_ENV = "TURSO_DATABASE_URL"
TURSO_AUTH_TOKEN_ENV = "TURSO_AUTH_TOKEN"

# ---- Language code normalization ----
LANGUAGE_ALIAS: Dict[str, str] = {
    "zh-Hans": "zh-CN",   # Simplified Chinese
    "zh-HK":   "zh-TW",   # Traditional Chinese (approx for Hong Kong)
    "nb":      "no",      # Norwegian Bokmål -> Norwegian
}

def normalize_code(lang: str) -> str:
    return LANGUAGE_ALIAS.get(lang, lang)


GOOGLE_TRANSLATE_API_KEY_ENV = "GOOGLE_TRANSLATE_API_KEY"
GOOGLE_TRANSLATE_API_URL = "https://translation.googleapis.com/language/translate/v2"
GOOGLE_TRANSLATE_MAX_TEXTS_PER_REQUEST = 100  # API allows up to 128 "q" values per request

MAX_TEXT_LENGTH = 5000  # sane per-string cap; keeps individual requests small
TRANSLATION_MAX_WORKERS = 4  # target languages translated in parallel
DEBUG_TRANSLATION_OUTPUT = os.getenv("DEBUG_TRANSLATION_OUTPUT", "0") == "1"

def _load_env() -> None:
    if load_dotenv is None:
        return
    env_path = Path(__file__).parent / "backend" / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    else:
        load_dotenv()

_load_env()


def _default_local_db_path() -> str:
    return str(Path(__file__).parent / "backend" / "local.db")


def _resolve_runtime_cache_db_url() -> str:
    return (os.getenv(LOCAL_DB_PATH_ENV) or _default_local_db_path()).strip()


def _requires_auth_token(db_url: str) -> bool:
    normalized = (db_url or "").strip().lower()
    return normalized.startswith("libsql://") or normalized.startswith("https://")

# ---- Translation Cache System ----
class TranslationCache:
    """Turso-backed translation cache (disabled if Turso is unavailable)."""

    TABLE_NAME = "google_translations"
    BATCH_SIZE = 200

    def __init__(self) -> None:
        self.hits = 0
        self.misses = 0
        self.enabled = False
        self._db_url = ""
        self._auth_token = ""
        self._libsql = None
        self._init_client()

    def _init_client(self) -> None:
        self._db_url = _resolve_runtime_cache_db_url()
        self._auth_token = (os.getenv(TURSO_AUTH_TOKEN_ENV) or "").strip()

        if not self._db_url:
            logger.warning(
                "Translation cache disabled: runtime local DB path is not configured.",
            )
            return
        if _requires_auth_token(self._db_url) and not self._auth_token:
            logger.warning(
                "Translation cache disabled: %s is required for remote DB URLs.",
                TURSO_AUTH_TOKEN_ENV,
            )
            return

        try:
            import libsql_experimental as libsql
        except Exception as e:
            logger.warning(f"Translation cache disabled: failed to import libsql_experimental ({e}).")
            return

        self._libsql = libsql
        self.enabled = True
        self._init_db()

    def _disable(self, reason: str) -> None:
        if self.enabled:
            logger.warning(f"Turso cache disabled: {reason}")
        self.enabled = False

    @contextmanager
    def _get_connection(self):
        if not self.enabled or self._libsql is None:
            yield None
            return

        try:
            kwargs = {}
            if self._auth_token:
                kwargs["auth_token"] = self._auth_token
            conn = self._libsql.connect(self._db_url, **kwargs)
        except BaseException as e:
            if isinstance(e, (KeyboardInterrupt, SystemExit)):
                raise
            self._disable(f"failed to connect to runtime cache DB ({e})")
            yield None
            return

        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            if conn is None:
                return
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.TABLE_NAME} (
                    english_text TEXT NOT NULL,
                    lang_code TEXT NOT NULL,
                    translation TEXT NOT NULL,
                    fit_state TEXT NOT NULL DEFAULT 'none',
                    fits INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (english_text, lang_code)
                )
                """
            )
            columns = {
                row[1]
                for row in conn.execute(f"PRAGMA table_info({self.TABLE_NAME})").fetchall()
            }
            added_fit_state = False
            if "fit_state" not in columns:
                conn.execute(
                    f"ALTER TABLE {self.TABLE_NAME} ADD COLUMN fit_state TEXT NOT NULL DEFAULT 'none'"
                )
                added_fit_state = True
            if "fits" not in columns:
                conn.execute(
                    f"ALTER TABLE {self.TABLE_NAME} ADD COLUMN fits INTEGER NOT NULL DEFAULT 0"
                )
            conn.execute(
                f"""
                UPDATE {self.TABLE_NAME}
                SET fit_state = CASE
                    WHEN fits = 1 THEN 'fit'
                    ELSE 'none'
                END
                WHERE fit_state IS NULL
                   OR fit_state NOT IN ('none', 'fit', 'not_fit')
                   OR ?
                """,
                (1 if added_fit_state else 0,),
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{self.TABLE_NAME}_text ON {self.TABLE_NAME}(english_text)"
            )
            conn.commit()

        count = self._count_rows()
        logger.info(f"Translation cache ready with {count} entries")

    def _count_rows(self) -> int:
        if not self.enabled:
            return 0
        with self._get_connection() as conn:
            if conn is None:
                return 0
            cursor = conn.execute(f"SELECT COUNT(*) FROM {self.TABLE_NAME}")
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def get(self, english_text: str, lang_code: str) -> str | None:
        """Get cached translation if exists."""
        if not self.enabled:
            return None

        text = (english_text or "").strip()
        lang = normalize_code((lang_code or "").strip())
        if not text or not lang:
            return None

        with self._get_connection() as conn:
            if conn is None:
                return None
            cursor = conn.execute(
                f"SELECT translation FROM {self.TABLE_NAME} WHERE english_text = ? AND lang_code = ?",
                (text, lang),
            )
            row = cursor.fetchone()

        if row and is_storable_translation_text(row[0]):
            self.hits += 1
            return row[0]

        self.misses += 1
        return None

    def get_many(self, texts: List[str], langs: List[str]) -> Dict[str, Dict[str, str]]:
        """Get cached translations for many texts/langs in one pass."""
        results_with_fit_state = self.get_many_with_fit_state(texts, langs)
        return {
            text: {
                lang: translation
                for lang, (translation, _fit_state) in per_text.items()
            }
            for text, per_text in results_with_fit_state.items()
        }

    def get_many_with_fit_state(
        self,
        texts: List[str],
        langs: List[str],
    ) -> Dict[str, Dict[str, Tuple[str, str]]]:
        """Get cached translations plus fit-state metadata in one pass."""
        if not self.enabled or not texts or not langs:
            return {}

        trimmed_texts = []
        for text in texts:
            trimmed = (text or "").strip()
            if trimmed:
                trimmed_texts.append(trimmed)

        if not trimmed_texts:
            return {}

        normalized_langs: List[str] = []
        normalized_to_raw: Dict[str, List[str]] = {}
        for lang in langs:
            raw = (lang or "").strip()
            if not raw:
                continue
            normalized = normalize_code(raw)
            normalized_to_raw.setdefault(normalized, []).append(raw)
            if normalized not in normalized_langs:
                normalized_langs.append(normalized)

        if not normalized_langs:
            return {}

        results: Dict[str, Dict[str, Tuple[str, str]]] = {}
        with self._get_connection() as conn:
            if conn is None:
                return {}

            for i in range(0, len(trimmed_texts), self.BATCH_SIZE):
                text_chunk = trimmed_texts[i:i + self.BATCH_SIZE]
                text_placeholders = ",".join("?" * len(text_chunk))
                lang_placeholders = ",".join("?" * len(normalized_langs))
                params = tuple(text_chunk + normalized_langs)

                cursor = conn.execute(
                    f"""
                    SELECT english_text, lang_code, translation, fit_state
                    FROM {self.TABLE_NAME}
                    WHERE english_text IN ({text_placeholders})
                    AND lang_code IN ({lang_placeholders})
                    """,
                    params,
                )

                for english_text, lang_code, translation, fit_state in cursor.fetchall():
                    if is_failed_translation_marker(translation):
                        continue
                    for raw_lang in normalized_to_raw.get(lang_code, []):
                        results.setdefault(english_text, {})[raw_lang] = (
                            translation,
                            normalize_fit_state(fit_state),
                        )
                        self.hits += 1

        return results

    def set(self, english_text: str, lang_code: str, translation: str) -> None:
        """Add translation to cache (no-op if disabled)."""
        self.set_many([(english_text, lang_code, translation)])

    def set_many(self, items: List[Tuple[str, str, str]]) -> None:
        """Save multiple translations at once."""
        self.set_many_with_fit_state(
            [(english_text, lang_code, translation, FIT_STATE_NONE) for english_text, lang_code, translation in items]
        )

    def set_many_with_fit_state(self, items: List[Tuple[str, str, str, str]]) -> None:
        """Save multiple translations with fit-state metadata at once."""
        if not self.enabled or not items:
            return

        rows_by_key: Dict[Tuple[str, str], Tuple[str, str]] = {}
        for english_text, lang_code, translation, fit_state in items:
            text = (english_text or "").strip()
            lang = normalize_code((lang_code or "").strip())
            trans = (translation or "").strip()
            if not text or not lang or not is_storable_translation_text(trans):
                continue
            rows_by_key[(text, lang)] = (trans, normalize_fit_state(fit_state))

        if not rows_by_key:
            return

        rows = [
            (
                text,
                lang,
                trans,
                fit_state,
                1 if fit_state == FIT_STATE_FIT else 0,
            )
            for (text, lang), (trans, fit_state) in rows_by_key.items()
        ]

        with self._get_connection() as conn:
            if conn is None:
                return

            for i in range(0, len(rows), self.BATCH_SIZE):
                chunk = rows[i:i + self.BATCH_SIZE]
                placeholders = ",".join(["(?, ?, ?, ?, ?)"] * len(chunk))
                flat_params = [val for row in chunk for val in row]
                sql = (
                    f"INSERT OR REPLACE INTO {self.TABLE_NAME} "
                    f"(english_text, lang_code, translation, fit_state, fits) VALUES {placeholders}"
                )
                conn.execute(sql, tuple(flat_params))

            conn.commit()

    def get_stats(self) -> Dict[str, int]:
        """Get cache statistics."""
        total_entries = self._count_rows() if self.enabled else 0
        hit_rate = (
            self.hits / (self.hits + self.misses) * 100
            if (self.hits + self.misses) > 0
            else 0
        )
        return {
            "total_entries": total_entries,
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": hit_rate,
        }

    def reset_counters(self) -> None:
        self.hits = 0
        self.misses = 0

# ---- LLM Shortening Cache System ----
class LLMShorteningCache:
    """Turso-backed cache for LLM shortening results (disabled if Turso is unavailable)."""

    TABLE_NAME = "llm_shortening_cache"
    BATCH_SIZE = 200

    def __init__(self) -> None:
        self.hits = 0
        self.misses = 0
        self.enabled = False
        self._db_url = ""
        self._auth_token = ""
        self._libsql = None
        self._init_client()

    def _init_client(self) -> None:
        self._db_url = _resolve_runtime_cache_db_url()
        self._auth_token = (os.getenv(TURSO_AUTH_TOKEN_ENV) or "").strip()

        if not self._db_url:
            logger.warning(
                "LLM cache disabled: runtime local DB path is not configured.",
            )
            return
        if _requires_auth_token(self._db_url) and not self._auth_token:
            logger.warning(
                "LLM cache disabled: %s is required for remote DB URLs.",
                TURSO_AUTH_TOKEN_ENV,
            )
            return

        try:
            import libsql_experimental as libsql
        except Exception as e:
            logger.warning(f"LLM cache disabled: failed to import libsql_experimental ({e}).")
            return

        self._libsql = libsql
        self.enabled = True
        self._init_db()

    def _disable(self, reason: str) -> None:
        if self.enabled:
            logger.warning(f"Turso LLM cache disabled: {reason}")
        self.enabled = False

    @contextmanager
    def _get_connection(self):
        if not self.enabled or self._libsql is None:
            yield None
            return

        try:
            kwargs = {}
            if self._auth_token:
                kwargs["auth_token"] = self._auth_token
            conn = self._libsql.connect(self._db_url, **kwargs)
        except BaseException as e:
            if isinstance(e, (KeyboardInterrupt, SystemExit)):
                raise
            self._disable(f"failed to connect to runtime LLM cache DB ({e})")
            yield None
            return

        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            if conn is None:
                return
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.TABLE_NAME} (
                    english_text TEXT NOT NULL,
                    lang_code TEXT NOT NULL,
                    shortened_translation TEXT NOT NULL,
                    fits INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (english_text, lang_code)
                )
                """
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{self.TABLE_NAME}_text ON {self.TABLE_NAME}(english_text)"
            )
            conn.commit()

        count = self._count_rows()
        logger.info(f"LLM cache ready with {count} entries")

    def _count_rows(self) -> int:
        if not self.enabled:
            return 0
        with self._get_connection() as conn:
            if conn is None:
                return 0
            cursor = conn.execute(f"SELECT COUNT(*) FROM {self.TABLE_NAME}")
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    def get(self, english_text: str, lang_code: str) -> Tuple[str, bool] | None:
        """Get cached LLM shortening if exists."""
        if not self.enabled:
            return None

        text = (english_text or "").strip()
        lang = normalize_code((lang_code or "").strip())
        if not text or not lang:
            return None

        with self._get_connection() as conn:
            if conn is None:
                return None
            cursor = conn.execute(
                f"""
                SELECT shortened_translation, fits
                FROM {self.TABLE_NAME}
                WHERE english_text = ? AND lang_code = ?
                """,
                (text, lang),
            )
            row = cursor.fetchone()

        if row and is_storable_translation_text(row[0]):
            self.hits += 1
            return row[0], bool(row[1])

        self.misses += 1
        return None

    def get_many(self, texts: List[str], langs: List[str]) -> Dict[str, Dict[str, Tuple[str, bool]]]:
        """Get cached LLM shortenings for many texts/langs in one pass."""
        if not self.enabled or not texts or not langs:
            return {}

        trimmed_texts = []
        for text in texts:
            trimmed = (text or "").strip()
            if trimmed:
                trimmed_texts.append(trimmed)

        if not trimmed_texts:
            return {}

        normalized_langs: List[str] = []
        normalized_to_raw: Dict[str, List[str]] = {}
        for lang in langs:
            raw = (lang or "").strip()
            if not raw:
                continue
            normalized = normalize_code(raw)
            normalized_to_raw.setdefault(normalized, []).append(raw)
            if normalized not in normalized_langs:
                normalized_langs.append(normalized)

        if not normalized_langs:
            return {}

        results: Dict[str, Dict[str, Tuple[str, bool]]] = {}
        with self._get_connection() as conn:
            if conn is None:
                return {}

            for i in range(0, len(trimmed_texts), self.BATCH_SIZE):
                text_chunk = trimmed_texts[i:i + self.BATCH_SIZE]
                text_placeholders = ",".join("?" * len(text_chunk))
                lang_placeholders = ",".join("?" * len(normalized_langs))
                params = tuple(text_chunk + normalized_langs)

                cursor = conn.execute(
                    f"""
                    SELECT english_text, lang_code, shortened_translation, fits
                    FROM {self.TABLE_NAME}
                    WHERE english_text IN ({text_placeholders})
                    AND lang_code IN ({lang_placeholders})
                    """,
                    params,
                )

                for english_text, lang_code, shortened_translation, fits in cursor.fetchall():
                    if is_failed_translation_marker(shortened_translation):
                        continue
                    for raw_lang in normalized_to_raw.get(lang_code, []):
                        results.setdefault(english_text, {})[raw_lang] = (
                            shortened_translation,
                            bool(fits),
                        )

        return results

    def set(self, english_text: str, lang_code: str, shortened_translation: str, fits: bool) -> None:
        """Add LLM shortening to cache (no-op if disabled)."""
        if not self.enabled:
            return

        text = (english_text or "").strip()
        lang = normalize_code((lang_code or "").strip())
        shortened = (shortened_translation or "").strip()
        if not text or not lang or not is_storable_translation_text(shortened):
            return

        with self._get_connection() as conn:
            if conn is None:
                return
            conn.execute(
                f"""
                INSERT OR REPLACE INTO {self.TABLE_NAME}
                (english_text, lang_code, shortened_translation, fits)
                VALUES (?, ?, ?, ?)
                """,
                (text, lang, shortened, 1 if fits else 0),
            )
            conn.commit()

    def get_stats(self) -> Dict[str, int]:
        """Get cache statistics."""
        total_entries = self._count_rows() if self.enabled else 0
        hit_rate = (
            self.hits / (self.hits + self.misses) * 100
            if (self.hits + self.misses) > 0
            else 0
        )
        return {
            "total_entries": total_entries,
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": hit_rate,
        }

    def reset_counters(self) -> None:
        self.hits = 0
        self.misses = 0

# Global caches
translation_cache = TranslationCache()
llm_shortening_cache = LLMShorteningCache()

def _get_google_api_key() -> str:
    api_key = (os.getenv(GOOGLE_TRANSLATE_API_KEY_ENV) or "").strip()
    if not api_key:
        raise RuntimeError(
            f"{GOOGLE_TRANSLATE_API_KEY_ENV} is not set. Add it to backend/.env to use Google Translate."
        )
    return api_key


def _call_google_translate_api(
    texts: List[str],
    target_language: str,
    source_language: str,
    api_key: str,
    timeout: int = 15,
) -> List[str]:
    """Translate a batch of texts to one target language via the official Cloud Translation API (v2)."""
    response = requests.post(
        GOOGLE_TRANSLATE_API_URL,
        params={"key": api_key},
        json={
            "q": texts,
            "target": target_language,
            "source": source_language,
            "format": "text",
        },
        timeout=timeout,
    )
    response.raise_for_status()
    translations = response.json()["data"]["translations"]
    if len(translations) != len(texts):
        raise RuntimeError("Google Translate API returned an unexpected number of results.")
    # The API can still HTML-escape punctuation (e.g. "&#39;") even with format=text.
    return [html.unescape(item["translatedText"]) for item in translations]

def translate_records_english_to_all(
    records: List,
    languages: List[str] = None,
    item_complete_callback: Callable[[List[Tuple[object, str]]], None] | None = None,
    force_refresh: bool = False,
) -> None:
    """Translate all records using Google Translate with comprehensive caching and batching."""
    selected_languages = TARGET_LANGUAGE_CODES if languages is None else languages
    raw_targets = []
    for lang in selected_languages:
        code = (lang or "").strip()
        if not code or code == SOURCE_LANGUAGE or code in raw_targets:
            continue
        raw_targets.append(code)
    if not raw_targets:
        return

    logger.info(f"Starting Google Translate for {len(records)} records to {len(raw_targets)} languages")
    logger.info("Using comprehensive caching (Google Translate + LLM shortening)")

    translation_cache.reset_counters()
    llm_shortening_cache.reset_counters()

    llm_cache_lookup_enabled = bool(getattr(llm_shortening_cache, "enabled", True))
    if not llm_cache_lookup_enabled:
        logger.info("Skipping batched LLM cache lookup (cache disabled).")

    # Build per-text work items: {text: [ {rec, missing_set}, ... ]}
    text_to_records: Dict[str, List[Dict[str, object]]] = {}
    llm_cache_candidate_pairs = 0
    for rec in records:
        src = rec.source
        if src.language_code != SOURCE_LANGUAGE:
            continue

        english_text = (src.content or "").strip()
        if not english_text:
            continue

        if force_refresh:
            missing_raw = list(raw_targets)
        else:
            missing_raw = []
            for lang in raw_targets:
                existing = rec.translations.get(lang)
                existing_text = (existing.content if existing is not None else "").strip()
                if not existing_text or is_failed_translation_marker(existing_text):
                    missing_raw.append(lang)

        if not missing_raw:
            continue
        remaining = set(missing_raw)
        llm_cache_candidate_pairs += len(remaining)

        if not remaining:
            continue

        text_to_records.setdefault(english_text, []).append({
            "rec": rec,
            "missing": remaining,
        })

    if not text_to_records:
        logger.info("No missing translations after cache checks.")
        return

    if llm_cache_lookup_enabled and not force_refresh:
        llm_cache_results = llm_shortening_cache.get_many(
            list(text_to_records.keys()),
            sorted({lang for infos in text_to_records.values() for info in infos for lang in info["missing"]}),
        )
        llm_cache_hit_pairs = 0
        for text, infos in text_to_records.items():
            text_cache = llm_cache_results.get(text, {})
            if not text_cache:
                continue
            for info in infos:
                rec = info["rec"]
                missing = info["missing"]
                for lang in list(missing):
                    llm_cached_result = text_cache.get(lang)
                    if llm_cached_result is None:
                        continue
                    shortened, fits = llm_cached_result
                    if not fits:
                        continue
                    rec.translations[lang] = LocalizedString(
                        language_code=lang,
                        content=shortened,
                        font_obj=rec.source.font_obj,
                        fits=True,
                        domanually=False,
                    )
                    missing.discard(lang)
                    llm_cache_hit_pairs += 1
        llm_shortening_cache.hits += llm_cache_hit_pairs
        llm_shortening_cache.misses += max(llm_cache_candidate_pairs - llm_cache_hit_pairs, 0)

    texts = list(text_to_records.keys())
    all_missing_langs = sorted({lang for infos in text_to_records.values() for info in infos for lang in info["missing"]})

    # 1) Bulk cache lookup
    if force_refresh:
        cache_results = {}
    elif hasattr(translation_cache, "get_many_with_fit_state"):
        cache_results = translation_cache.get_many_with_fit_state(texts, all_missing_langs)
    else:
        cache_results = {
            text: {
                lang: (translation, FIT_STATE_NONE)
                for lang, translation in per_text.items()
                if not is_failed_translation_marker(translation)
            }
            for text, per_text in translation_cache.get_many(texts, all_missing_langs).items()
        }

    # 2) Apply cached translations and prepare translation jobs
    texts_to_translate: List[Tuple[str, List[str]]] = []
    for text, infos in text_to_records.items():
        text_cache = cache_results.get(text, {})
        if text_cache:
            for info in infos:
                rec = info["rec"]
                missing = info["missing"]
                for lang, cached_entry in text_cache.items():
                    if lang in missing:
                        cached_text, fit_state = cached_entry
                        if is_failed_translation_marker(cached_text):
                            continue
                        rec.translations[lang] = LocalizedString(
                            language_code=lang,
                            content=cached_text,
                            font_obj=rec.source.font_obj,
                            fit_state=fit_state,
                        )
                        missing.discard(lang)

        remaining_langs = sorted({lang for info in infos for lang in info["missing"]})
        if remaining_langs:
            texts_to_translate.append((text, remaining_langs))
            translation_cache.misses += len(remaining_langs)

    # 3) Parallel translation (per target language, batched across texts)
    lang_to_texts: Dict[str, List[str]] = {}
    for text, langs in texts_to_translate:
        for lang in langs:
            lang_to_texts.setdefault(lang, []).append(text)

    def process_translation_only(lang: str, lang_texts: List[str]) -> Tuple[str, Dict[str, str]]:
        results_map: Dict[str, str] = {}
        normalized_lang = normalize_code(lang)

        texts_to_send: List[str] = []
        for text in lang_texts:
            if len(text) > MAX_TEXT_LENGTH:
                logger.warning(
                    "Skipping translation for text length %d (> %d chars).",
                    len(text),
                    MAX_TEXT_LENGTH,
                )
                results_map[text] = TEXT_TOO_LONG_TEXT
            else:
                texts_to_send.append(text)

        if not texts_to_send:
            return lang, results_map

        api_key = _get_google_api_key()
        max_retries = 3
        for i in range(0, len(texts_to_send), GOOGLE_TRANSLATE_MAX_TEXTS_PER_REQUEST):
            chunk = texts_to_send[i:i + GOOGLE_TRANSLATE_MAX_TEXTS_PER_REQUEST]
            translated_chunk = False
            for attempt in range(max_retries + 1):
                try:
                    translated = _call_google_translate_api(chunk, normalized_lang, SOURCE_LANGUAGE, api_key)
                    for src_text, translated_text in zip(chunk, translated):
                        results_map[src_text] = translated_text
                    if DEBUG_TRANSLATION_OUTPUT:
                        sample_text = (results_map.get(chunk[0]) or "")[:120].replace("\n", "\\n")
                        logger.info(
                            "Google Translate sample | lang=%s | src='%s...' | out='%s'",
                            lang,
                            chunk[0][:40].replace("\n", "\\n"),
                            sample_text,
                        )
                    translated_chunk = True
                    break
                except Exception as e:
                    if attempt >= max_retries:
                        logger.error(f"Translation error for lang={lang}: {e}")
                        for src_text in chunk:
                            results_map[src_text] = TRANSLATION_FAILED_TEXT
                        break
                    sleep_time = (2 ** attempt) + random.uniform(0, 1)
                    logger.warning(
                        f"Translation failed for lang={lang} (attempt {attempt+1}/{max_retries}). "
                        f"Retrying in {sleep_time:.2f}s... Error: {e}"
                    )
                    time.sleep(sleep_time)

            if not translated_chunk:
                for src_text in chunk:
                    results_map.setdefault(src_text, TRANSLATION_FAILED_TEXT)

        return lang, results_map

    new_translations_flat: List[Tuple[str, str, str, str]] = []
    langs_translated_count = 0

    if lang_to_texts:
        total_lang_jobs = len(lang_to_texts)
        with ThreadPoolExecutor(max_workers=TRANSLATION_MAX_WORKERS) as executor:
            future_to_lang = {
                executor.submit(process_translation_only, lang, texts): lang
                for (lang, texts) in lang_to_texts.items()
            }

            for future in as_completed(future_to_lang):
                lang, results_map = future.result()
                langs_translated_count += 1
                logger.info(
                    "Translation progress: %d/%d target languages processed",
                    langs_translated_count,
                    total_lang_jobs,
                )

                # Update records
                updated_pairs: List[Tuple[object, str]] = []
                for text, val in results_map.items():
                    for info in text_to_records.get(text, []):
                        rec = info["rec"]
                        missing = info["missing"]
                        if lang in missing:
                            rec.translations[lang] = LocalizedString(
                                language_code=lang,
                                content=val,
                                font_obj=rec.source.font_obj,
                                fit_state=FIT_STATE_NONE,
                            )
                            updated_pairs.append((rec, lang))

                    if val not in FAILED_TRANSLATION_MARKERS:
                        fit_state = FIT_STATE_NONE
                        for info in text_to_records.get(text, []):
                            loc = info["rec"].translations.get(lang)
                            if loc is not None:
                                fit_state = loc.fit_state
                                break
                        new_translations_flat.append((text, lang, val, fit_state))

                if item_complete_callback and updated_pairs:
                    try:
                        item_complete_callback(updated_pairs)
                    except Exception as e:
                        logger.warning(f"Translation item callback failed: {e}")

    # 4) Bulk cache save
    if new_translations_flat:
        logger.info(f"Saving {len(new_translations_flat)} new entries to cache...")
        if hasattr(translation_cache, "set_many_with_fit_state"):
            translation_cache.set_many_with_fit_state(new_translations_flat)
        else:
            translation_cache.set_many(
                [(text, lang, translation) for text, lang, translation, _fit_state in new_translations_flat]
            )

    translation_stats = {
        "hits": translation_cache.hits,
        "misses": translation_cache.misses,
    }
    llm_stats = {
        "hits": llm_shortening_cache.hits,
        "misses": llm_shortening_cache.misses,
    }
    total_hits = translation_stats["hits"] + llm_stats["hits"]
    total_requests = total_hits + translation_stats["misses"] + llm_stats["misses"]
    overall_hit_rate = (total_hits / total_requests * 100) if total_requests else 0.0

    logger.info(f"Google Translate completed for {len(records)} records")
    logger.info(f"=== CACHE SUMMARY ===")
    logger.info(f"Translation Cache: hits=%s misses=%s", translation_stats["hits"], translation_stats["misses"])
    logger.info(f"LLM Shortening Cache: hits=%s misses=%s", llm_stats["hits"], llm_stats["misses"])
    logger.info(f"Overall Cache Performance: hits=%s requests=%s hit_rate=%.1f%%", total_hits, total_requests, overall_hit_rate)

# Function to add LLM shortening to cache (called from shorten_overflows.py)
def cache_llm_shortening(english_text: str, lang_code: str, shortened_translation: str, fits: bool) -> None:
    """Cache a successful LLM shortening result"""
    llm_shortening_cache.set(english_text, lang_code, shortened_translation, fits)

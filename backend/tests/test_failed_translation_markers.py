import unittest

from models import FIT_STATE_NONE, FontObj, LocalizedString, StringRecord


class FailedTranslationMarkerTests(unittest.TestCase):
    def test_translate_treats_failed_marker_as_missing(self):
        import translate_and_attach

        class EmptyCache:
            enabled = False
            hits = 0
            misses = 0

            def reset_counters(self):
                self.hits = 0
                self.misses = 0

            def get_many_with_fit_state(self, texts, langs):
                return {}

            def set_many_with_fit_state(self, items):
                self.saved = list(items)

        original_translation_cache = translate_and_attach.translation_cache
        original_llm_cache = translate_and_attach.llm_shortening_cache
        original_call_api = translate_and_attach._call_google_translate_api
        original_get_key = translate_and_attach._get_google_api_key
        original_targets = translate_and_attach.TARGET_LANGUAGE_CODES

        try:
            translate_and_attach.translation_cache = EmptyCache()
            translate_and_attach.llm_shortening_cache = EmptyCache()
            translate_and_attach.TARGET_LANGUAGE_CODES = ["fr"]
            translate_and_attach._get_google_api_key = lambda: "test-key"
            translate_and_attach._call_google_translate_api = (
                lambda texts, target, source, api_key: ["Recherche Web"] * len(texts)
            )

            font = FontObj()
            record = StringRecord(
                key="search",
                source=LocalizedString("en", "Search The Web", font),
                translations={
                    "fr": LocalizedString(
                        "fr",
                        translate_and_attach.TRANSLATION_FAILED_TEXT,
                        font,
                        fit_state=FIT_STATE_NONE,
                    )
                },
            )

            translate_and_attach.translate_records_english_to_all([record])

            self.assertEqual(record.translations["fr"].content, "Recherche Web")
        finally:
            translate_and_attach.translation_cache = original_translation_cache
            translate_and_attach.llm_shortening_cache = original_llm_cache
            translate_and_attach._call_google_translate_api = original_call_api
            translate_and_attach._get_google_api_key = original_get_key
            translate_and_attach.TARGET_LANGUAGE_CODES = original_targets

    def test_force_refresh_bypasses_translation_cache(self):
        import translate_and_attach

        class FailingCache:
            enabled = False
            hits = 0
            misses = 0

            def reset_counters(self):
                self.hits = 0
                self.misses = 0

            def get_many_with_fit_state(self, texts, langs):
                raise AssertionError("force_refresh should not read translation cache")

            def set_many_with_fit_state(self, items):
                self.saved = list(items)

        class EmptyCache:
            enabled = False
            hits = 0
            misses = 0

            def reset_counters(self):
                self.hits = 0
                self.misses = 0

        original_translation_cache = translate_and_attach.translation_cache
        original_llm_cache = translate_and_attach.llm_shortening_cache
        original_call_api = translate_and_attach._call_google_translate_api
        original_get_key = translate_and_attach._get_google_api_key
        original_targets = translate_and_attach.TARGET_LANGUAGE_CODES

        try:
            translate_and_attach.translation_cache = FailingCache()
            translate_and_attach.llm_shortening_cache = EmptyCache()
            translate_and_attach.TARGET_LANGUAGE_CODES = ["fr"]
            translate_and_attach._get_google_api_key = lambda: "test-key"
            translate_and_attach._call_google_translate_api = (
                lambda texts, target, source, api_key: ["Recherche Web"] * len(texts)
            )

            font = FontObj()
            record = StringRecord(
                key="search",
                source=LocalizedString("en", "Search The Web", font),
                translations={},
            )

            translate_and_attach.translate_records_english_to_all([record], force_refresh=True)

            self.assertEqual(record.translations["fr"].content, "Recherche Web")
        finally:
            translate_and_attach.translation_cache = original_translation_cache
            translate_and_attach.llm_shortening_cache = original_llm_cache
            translate_and_attach._call_google_translate_api = original_call_api
            translate_and_attach._get_google_api_key = original_get_key
            translate_and_attach.TARGET_LANGUAGE_CODES = original_targets

    def test_project_translation_rows_skip_failed_markers(self):
        from backend.storage.turso_store import TursoStore
        import translate_and_attach

        font = FontObj()
        rows = TursoStore._translation_rows_from_record(
            1,
            {
                "fr": LocalizedString("fr", "Recherche Web", font),
                "es": LocalizedString("es", translate_and_attach.TRANSLATION_FAILED_TEXT, font),
            },
            "2026-06-04T00:00:00Z",
        )

        self.assertEqual([row[1] for row in rows], ["fr"])

    def test_cache_update_skips_failed_markers(self):
        import translate_and_attach
        from backend.services.xcode_import_service import update_translation_cache_with_records

        class RecordingCache:
            def __init__(self):
                self.items = None

            def get_many(self, texts, langs):
                return {}

            def set_many_with_fit_state(self, items):
                self.items = list(items)

        font = FontObj()
        cache = RecordingCache()
        records = [
            StringRecord(
                key="search",
                source=LocalizedString("en", "Search The Web", font),
                translations={
                    "fr": LocalizedString("fr", "Recherche Web", font),
                    "es": LocalizedString("es", translate_and_attach.TRANSLATION_FAILED_TEXT, font),
                },
            )
        ]

        update_translation_cache_with_records(records, cache=cache)

        self.assertEqual(cache.items, [("Search The Web", "fr", "Recherche Web", "none")])


if __name__ == "__main__":
    unittest.main()

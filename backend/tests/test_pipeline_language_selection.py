import queue
import sys
import types
import unittest
from unittest.mock import patch

class PipelineLanguageSelectionTests(unittest.TestCase):
    def test_bulk_pipeline_forwards_selected_languages(self):
        translated_languages = None

        def translate(records, languages=None, item_complete_callback=None):
            nonlocal translated_languages
            translated_languages = languages

        fake_translation_module = types.ModuleType("translate_and_attach")
        fake_translation_module.translate_records_english_to_all = translate

        with patch.dict(sys.modules, {"translate_and_attach": fake_translation_module}):
            sys.modules.pop("backend.pipeline_wrapper", None)
            from backend.pipeline_wrapper import run_pipeline

            messages = queue.Queue()
            run_pipeline(
                [{"key": "welcome", "source": {"content": "Welcome"}, "translations": {}}],
                messages,
                {"translation_mode": "google_only", "languages": ["fr", "de"]},
            )

        self.assertEqual(translated_languages, ["fr", "de"])

        emitted_types = []
        while not messages.empty():
            message = messages.get_nowait()
            if isinstance(message, dict):
                emitted_types.append(message.get("type"))
        self.assertIn("COMPLETED", emitted_types)


if __name__ == "__main__":
    unittest.main()

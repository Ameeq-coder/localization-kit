TRANSLATION_FAILED_TEXT = "[Translation failed]"
TEXT_TOO_LONG_TEXT = "[Text too long for translation]"
FAILED_TRANSLATION_MARKERS = {TRANSLATION_FAILED_TEXT, TEXT_TOO_LONG_TEXT}


def is_failed_translation_marker(value: object) -> bool:
    return str(value or "").strip() in FAILED_TRANSLATION_MARKERS


def is_storable_translation_text(value: object) -> bool:
    text = str(value or "").strip()
    return bool(text) and not is_failed_translation_marker(text)

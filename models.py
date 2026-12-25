# models.py
from dataclasses import dataclass, field
from typing import Dict, List, ClassVar, Optional
from uuid import uuid4
from datetime import datetime

# --- User and Project Models ---
@dataclass
class User:
    """Represents a user in the system"""
    username: str
    display_name: str
    created_at: str

@dataclass
class Project:
    """Represents a user's project"""
    id: str                    # UUID
    name: str
    user_username: str
    created_at: str
    updated_at: str
    csv_filename: Optional[str] = None   # Original CSV filename
    record_count: int = 0
    translation_mode: str = "google_only"
    llm_url: Optional[str] = None

# --- Language metadata ---
LANGUAGE_DISPLAY_NAMES: Dict[str, str] = {
    "en": "English",
    "fr": "French",
    "es": "Spanish",
    "zh-Hans": "Chinese",
    "it": "Italian",
    "vi": "Vietnamese",
    "uk": "Ukrainian",
    "ja": "Japanese",
    "ko": "Korean",
    "de": "German",
    "ar": "Arabic",
    "zh-HK": "Hong kong",
    "sw": "Swahili",
    "id": "Indonesian",
    "pl": "Poland",
    "ca": "Catalan",
    "hr": "Croatian",
    "cs": "Czech",
    "da": "Danish",
    "nl": "Dutch",
    "fil": "Filipino",
    "fi": "Finnish",
    "el": "Greek",
    "he": "Hebrew",
    "hi": "Hindi",
    "hu": "Hungarian",
    "ms": "Malay",
    "ne": "Nepali",
    "nb": "Norwegian Bokmal",
    "pt-PT": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "sk": "Slovak",
    "sv": "Swedish",
    "th": "Thai",
    "tr": "Turkish",
    "cy": "Welsh"
}

def display_name(language_code: str) -> str:
    return LANGUAGE_DISPLAY_NAMES.get(language_code, language_code)

SOURCE_LANGUAGE: str = "en"
ALL_LANGUAGE_CODES: List[str] = list(LANGUAGE_DISPLAY_NAMES.keys())
TARGET_LANGUAGE_CODES: List[str] = [code for code in ALL_LANGUAGE_CODES if code != SOURCE_LANGUAGE]

FIT_STATE_NONE = "none"
FIT_STATE_FIT = "fit"
FIT_STATE_NOT_FIT = "not_fit"
FIT_STATES = {
    FIT_STATE_NONE,
    FIT_STATE_FIT,
    FIT_STATE_NOT_FIT,
}


def normalize_fit_state(value: Optional[str]) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in FIT_STATES:
        return normalized
    return FIT_STATE_NONE


def fit_state_from_legacy_flags(
    fits: Optional[bool] = None,
    domanually: Optional[bool] = None,
) -> str:
    if bool(domanually):
        return FIT_STATE_NOT_FIT
    if bool(fits):
        return FIT_STATE_FIT
    return FIT_STATE_NONE

# --- Core models ---
@dataclass
class FontObj:
    DEFAULT_FONT: ClassVar[str] = "SF Pro Regular"
    font: str = DEFAULT_FONT
    font_size: float = 0.0
    available_width: float = 0.0
    available_height: float = 0.0

    def __post_init__(self) -> None:
        if self.font is None or str(self.font).strip() == "":
            self.font = self.DEFAULT_FONT

@dataclass(init=False)
class LocalizedString:
    language_code: str
    content: str
    font_obj: FontObj
    fit_state: str = FIT_STATE_NONE

    def __init__(
        self,
        language_code: str,
        content: str,
        font_obj: FontObj,
        fit_state: str = FIT_STATE_NONE,
        fits: Optional[bool] = None,
        domanually: Optional[bool] = None,
    ) -> None:
        self.language_code = language_code
        self.content = content
        self.font_obj = font_obj
        if fits is not None or domanually is not None:
            legacy_state = fit_state_from_legacy_flags(fits=fits, domanually=domanually)
            if fit_state == FIT_STATE_NONE:
                self.fit_state = legacy_state
            else:
                self.fit_state = normalize_fit_state(fit_state)
        else:
            self.fit_state = normalize_fit_state(fit_state)

    @property
    def fits(self) -> bool:
        return self.fit_state == FIT_STATE_FIT

    @fits.setter
    def fits(self, value: bool) -> None:
        self.fit_state = FIT_STATE_FIT if value else FIT_STATE_NONE

    @property
    def domanually(self) -> bool:
        return self.fit_state == FIT_STATE_NOT_FIT

    @domanually.setter
    def domanually(self, value: bool) -> None:
        self.fit_state = FIT_STATE_NOT_FIT if value else FIT_STATE_NONE

@dataclass
class StringRecord:
    key: str = field(default_factory=lambda: uuid4().hex)
    row_index: int = -1  # Track original CSV row index (0-based)
    source: LocalizedString = None
    translations: Dict[str, LocalizedString] = field(default_factory=dict)
    is_junk: bool = False
    is_included_override: bool = False

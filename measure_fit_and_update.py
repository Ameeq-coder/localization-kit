from __future__ import annotations

import logging
import math
from typing import List

from models import LocalizedString, StringRecord

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

DEFAULT_MAX_OVERFLOW_RATIO = 0.30  # 30% longer than English is the limit

def _normalized_len(text: str) -> int:
    return len((text or "").strip())

def max_allowed_length(source_text: str, max_overflow_ratio: float = DEFAULT_MAX_OVERFLOW_RATIO) -> int:
    """Compute the max allowed translated length based on the English length."""
    src_len = _normalized_len(source_text)
    if src_len == 0:
        return 0
    return int(math.floor(src_len * (1 + max_overflow_ratio)))

def compute_fits_for_localized(
    source_en: LocalizedString,
    localized: LocalizedString,
    max_overflow_ratio: float = DEFAULT_MAX_OVERFLOW_RATIO,
) -> bool:
    """
    Check if the localized string fits by length only.
    Translation must be <= (English length * (1 + max_overflow_ratio)).
    """
    src = (source_en.content or "").strip()
    tgt = (localized.content or "").strip()

    if not src or not tgt:
        return True

    return len(tgt) <= (len(src) * (1 + max_overflow_ratio))

# --- Batch updater ---
def update_fits_flags(records: List[StringRecord]) -> None:
    """Update fits flags for all translations"""
    logger.info(f"Measuring fit for {len(records)} records...")
    
    total_translations = 0
    fits_count = 0
    
    for i, rec in enumerate(records):
        src = rec.source
        for lang, loc in rec.translations.items():
            total_translations += 1
            if loc.fits:
                fits_count += 1
                continue
            fits = compute_fits_for_localized(src, loc)
            loc.fits = fits
            if fits:
                fits_count += 1
        
        if (i + 1) % 10 == 0:  # Log progress every 10 records
            logger.info(f"Measured fit for {i + 1}/{len(records)} records")
    
    logger.info(f"Fit measurement completed: {fits_count}/{total_translations} translations fit ({fits_count/total_translations*100:.1f}%)")

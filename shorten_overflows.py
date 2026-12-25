# shorten_overflows.py
from __future__ import annotations
from translate_and_attach import cache_llm_shortening, llm_shortening_cache

import csv
import json
import time
import logging
import random
from typing import Dict, List, Tuple, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib import request
import urllib.error
import socket
from itertools import cycle

from models import SOURCE_LANGUAGE, LocalizedString, StringRecord, LANGUAGE_DISPLAY_NAMES

# -------------------- Device Configuration --------------------
DEFAULT_LLM_URL = "http://192.168.1.7:1234/v1/chat/completions"
DEFAULT_LLM_MODEL = "openai/gpt-oss-20b"

DEFAULT_DEVICES = [
    {
        "url": DEFAULT_LLM_URL,
        "model": DEFAULT_LLM_MODEL
    }
]

# Add multiple devices here - they will be used in round-robin fashion
DEVICES = [device.copy() for device in DEFAULT_DEVICES]


BATCH_SIZE = 8
OUTPUT_JSON = "final_translations.json"  # Changed from CSV to JSON
OUTPUT_MANUAL_JSON = "manual_review.json"  # Separate file for manual review items

# Remove timeout limits
REQUEST_TIMEOUT = None

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# -------------------- Device Queue System --------------------
class DeviceQueue:
    """Round-robin queue system for multiple LLM devices"""
    
    def __init__(self, devices: List[Dict]):
        self.devices = devices
        self.device_cycle = cycle(devices)
        self.stats = {self._device_key(device): {"requests": 0, "errors": 0} for device in devices}
        logger.info(f"Initialized device queue with {len(devices)} devices:")
        for device in devices:
            logger.info(f"  - {device['url']} ({device['model']})")
    
    def _device_key(self, device: Dict) -> str:
        return f"{device['url']}|{device['model']}"
    
    def get_next_device(self) -> Dict:
        """Get next device in round-robin fashion"""
        device = next(self.device_cycle)
        device_key = self._device_key(device)
        self.stats[device_key]["requests"] += 1
        return device
    
    def record_error(self, device: Dict):
        """Record error for a device"""
        device_key = self._device_key(device)
        self.stats[device_key]["errors"] += 1
    
    def get_stats(self) -> Dict:
        """Get current device statistics"""
        return self.stats.copy()

# Global device queue
device_queue = DeviceQueue(DEVICES)

def configure_llm_devices(llm_url: Optional[str], model: str = DEFAULT_LLM_MODEL) -> None:
    """Configure LLM devices dynamically (overrides default devices for this process)."""
    global DEVICES, device_queue
    if llm_url and llm_url.strip():
        DEVICES = [{"url": llm_url.strip(), "model": model}]
    else:
        DEVICES = [device.copy() for device in DEFAULT_DEVICES]
    device_queue = DeviceQueue(DEVICES)

def build_thinking_messages(en_text: str, current_translation: str, lang_code: str, max_len: int):
    en = (en_text or "").strip()
    tr = (current_translation or "").strip()
    en_len = len(en)
    tr_len = len(tr)

    # soft target: 20% longer than English (tune per language if you want)
    soft_target = int((en_len * 1.2) + 0.999)

    system_content = f"""You are an expert UI Localizer and UX Writer for a macOS app.
Return a natural, concise translation in the SAME target language as the current translation.

CRITICAL RULES:
- Preserve meaning and polarity. Do NOT flip intent (e.g., enable/disable, allow/block, delete/keep, on/off, yes/no).
- Keep placeholders/markup EXACTLY unchanged (e.g., {{name}}, %@, %d, \\n, …, ⌘Q, <b>...</b>). Do not translate or remove them.
- Output MUST be a single line containing ONLY the final text (no quotes, no explanations).

LENGTH GOALS:
- Soft target: ≤ {soft_target} characters (≈ 20% longer than English).
- Hard limit: ≤ {max_len} characters (must never exceed).
- If shortening is needed, prefer shorter native UI phrasing, omit redundant words, and use common shorter synonyms.
"""

    user_content = f"""DATA:
- English ({en_len} chars): {en_text}
- Current ({lang_code}, {tr_len} chars): {current_translation}

TASK:
1) Produce the best UI translation in {lang_code}.
2) Aim for the soft target (≤ {soft_target}) if possible.
3) MUST be ≤ {max_len} characters.
4) If current text is already short and natural, you may keep it. Otherwise shorten.

Return ONLY the final text:"""

    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]

def build_adhoc_messages(
    en_text: str,
    current_translation: str,
    lang_code: str,
    max_len: int,
) -> List[Dict[str, str]]:
    """Build messages for ad-hoc shortening (length-based)"""
    
    system_content = """You are a professional localization expert. Your task is to shorten UI translations to be as concise as possible while preserving the core meaning.

Reasoning: low

CRITICAL REQUIREMENTS:
1. Preserve the ESSENTIAL meaning.
2. Make it AS SHORT AS POSSIBLE while staying within the length limit.
3. Use standard abbreviations if applicable.
4. Output ONLY the final shortened translation (no quotes)."""

    en_len = len((en_text or "").strip())
    tr_len = len((current_translation or "").strip())

    user_content = f"""
ORIGINAL ENGLISH ({en_len} chars): "{en_text}"
CURRENT TRANSLATION ({lang_code}, {tr_len} chars): "{current_translation}"
MAX ALLOWED LENGTH: {max_len} characters

If the current translation exceeds the length limit, shorten it.
If it is already within the limit, return it unchanged.

SHORTENED TRANSLATION:"""

    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content}
    ]

def call_thinking_llm(messages: List[Dict[str, str]], device: Dict) -> str:
    """Call GPT-OSS-20B thinking model using device queue"""
    payload = {
        "model": device["model"],
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": -1,  # No token limit
        "stream": False
    }
    
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        device["url"], 
        data=data, 
        headers={"Content-Type": "application/json"}
    )
    
    try:
        logger.info(f"Sending request to {device['url']} (model: {device['model']})...")
        with request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            body = resp.read().decode("utf-8")
            logger.debug(f"Raw LLM response from {device['url']}: {body}")
            
            j = json.loads(body)
            choices = j.get("choices", [{}])
            if not choices:
                logger.error(f"No choices in LLM response from {device['url']}")
                return ""
                
            first_choice = choices[0]
            message = first_choice.get("message", {})
            content = message.get("content", "")
            
            logger.info(f"Thinking model raw output from {device['url']}: '{content}'")
            
            sanitized = sanitize_thinking_output(content)
            logger.info(f"After sanitization: '{sanitized}'")
            
            return sanitized
    except socket.timeout:
        logger.error(f"Socket timeout from {device['url']}")
        device_queue.record_error(device)
        raise
    except Exception as e:
        logger.error(f"LLM API call failed for {device['url']}: {e}")
        device_queue.record_error(device)
        raise

def sanitize_thinking_output(s: str) -> str:
    """Clean up thinking model output"""
    if not s:
        return ""
    
    text = s.strip()
    
    # Remove quotes and backticks
    text = text.strip('`"\'')
    
    # Remove any explanatory text that might come before/after
    separators = ["\n", " - ", " — ", " | "]
    for sep in separators:
        if sep in text:
            # Take the first part only (the actual translation)
            parts = text.split(sep)
            if parts:
                text = parts[0].strip()
    
    return text

# -------------------- Shortening Logic --------------------
def needs_shortening_pairs(records: List[StringRecord]) -> List[Tuple[StringRecord, str]]:
    """Find all translations that need shortening"""
    pairs: List[Tuple[StringRecord, str]] = []
    for rec in records:
        for lang, loc in rec.translations.items():
            if not loc.fits and not loc.domanually:
                pairs.append((rec, lang))
    return pairs

def attempt_thinking_shorten(rec: StringRecord, lang: str) -> bool:
    """Single attempt with thinking model using device queue and LLM cache"""
    from measure_fit_and_update import compute_fits_for_localized, max_allowed_length, DEFAULT_MAX_OVERFLOW_RATIO
    
    src = rec.source
    loc = rec.translations[lang]
    english_text = src.content
    
    logger.info(f"Thinking model analyzing {lang}: '{loc.content}' -> '{english_text}'")
    
    max_len = max_allowed_length(english_text, DEFAULT_MAX_OVERFLOW_RATIO)

    # Check LLM cache first
    cached_result = llm_shortening_cache.get(english_text, lang)
    
    if cached_result is not None:
        cached_shortening, cached_fits = cached_result
        if cached_fits:
            logger.info(f"LLM Cache HIT (Fits) for '{english_text}' -> {lang}: '{cached_shortening}'")
            loc.content = cached_shortening
            loc.fits = True
            return True
        else:
            logger.info(f"LLM Cache HIT (Does NOT Fit) for '{english_text}' -> {lang}. Skipping retry.")
            return False
    
    # Get next available device (original LLM call logic)
    device = device_queue.get_next_device()
    
    messages = build_thinking_messages(
        en_text=english_text,
        current_translation=loc.content,
        lang_code=lang,
        max_len=max_len,
    )

    try:
        logger.info(f"Starting LLM call for {lang} using {device['url']}...")
        candidate = call_thinking_llm(messages, device)
    except Exception as e:
        logger.error(f"Thinking model call failed for {lang}: {e}")
        return False

    if not candidate:
        logger.warning(f"Empty candidate from thinking model for {lang}")
        return False
        
    if candidate == loc.content:
        logger.warning(f"Thinking model returned same text for {lang}")
        # Cache failure to avoid retrying same thing
        cache_llm_shortening(english_text, lang, candidate, False)
        return False

    # Test candidate fit
    tmp_loc = LocalizedString(
        language_code=lang,
        content=candidate,
        font_obj=loc.font_obj,
        fits=loc.fits,
        domanually=loc.domanually,
    )

    # Use 30% max overflow rule
    fits = compute_fits_for_localized(src, tmp_loc, max_overflow_ratio=DEFAULT_MAX_OVERFLOW_RATIO)

    # Cache result regardless of fit status (so we know if it failed next time)
    cache_llm_shortening(english_text, lang, candidate, fits)

    if fits:
        # Accept new content
        loc.content = candidate
        loc.fits = True
        logger.info(f"✓ Thinking model succeeded for {lang}: '{candidate}' ({len(loc.content)} → {len(candidate)} chars)")
        logger.info(f"Cached LLM shortening for '{english_text}' -> {lang}: '{candidate}' (Fits: Yes)")
        return True

    logger.warning(f"Shortened version still doesn't fit for {lang}: '{candidate}' ({len(candidate)} chars)")
    return False

def process_thinking_item(rec: StringRecord, lang: str) -> None:
    """Process single item with thinking model - ONE ATTEMPT ONLY"""
    logger.info(f"Thinking model processing {lang}")
    
    success = attempt_thinking_shorten(rec, lang)
    
    if not success:
        rec.translations[lang].domanually = True
        logger.warning(f"Marked {lang} for manual review - thinking model could not shorten adequately")

def shorten_adhoc_string(english_text: str, translation: str, lang: str, max_len: int) -> str:
    """Shorten a single string using the LLM with length constraints"""
    cached_result = llm_shortening_cache.get(english_text, lang)
    if cached_result and cached_result[1]:
        return cached_result[0]

    device = device_queue.get_next_device()
    messages = build_adhoc_messages(english_text, translation, lang, max_len)
    
    try:
        candidate = call_thinking_llm(messages, device)
        if candidate:
            fits = len(candidate.strip()) <= max_len if max_len > 0 else True
            cache_llm_shortening(english_text, lang, candidate, fits)
            return candidate
    except Exception as e:
        logger.error(f"Ad-hoc shortening failed for {lang}: {e}")
    
    return translation # Return original if failed

def run_thinking_batches(
    pairs: List[Tuple[StringRecord, str]],
    batch_size: int = BATCH_SIZE,
    progress_callback=None,
    item_complete_callback=None
) -> None:
    """Process with thinking model using a fixed concurrency limit."""
    total = len(pairs)
    if total == 0:
        logger.info("No translations need shortening")
        return

    logger.info(f"Starting thinking model for {total} overflow translations using {len(DEVICES)} devices")
    for d in DEVICES:
        logger.info(f"  - Device: {d['url']} ({d['model']})")
    logger.info(f"Max parallel requests: {batch_size} - Devices will be used in round-robin fashion")
    logger.info("This will take as long as needed - NO TIMEOUTS")
    
    completed = 0
    with ThreadPoolExecutor(max_workers=batch_size) as ex:
        future_to_pair = {ex.submit(process_thinking_item, rec, lang): (rec, lang) for rec, lang in pairs}
        for future in as_completed(future_to_pair):
            pair = future_to_pair[future]
            try:
                future.result()
            except Exception as e:
                logger.error(f"Thinking task failed: {e}")
            finally:
                completed += 1
                if progress_callback:
                    progress_callback(completed, total)
                if item_complete_callback:
                    item_complete_callback(pair)
                if completed % 5 == 0:  # Log progress every 5 items
                    logger.info(f"Thinking progress: {completed}/{total} ({completed/total*100:.1f}%)")
                    
                    # Log device stats periodically
                    stats = device_queue.get_stats()
                    logger.info("Device statistics:")
                    for device_key, stat in stats.items():
                        url = device_key.split("|")[0]
                        logger.info(f"  {url}: {stat['requests']} requests, {stat['errors']} errors")

# -------------------- JSON Output --------------------
def write_final_json(records: List[StringRecord], output_path: str = OUTPUT_JSON) -> None:
    """Write comprehensive JSON with all translations and status"""
    if not records:
        logger.warning("No records to write")
        return
    
    # Build structured JSON output
    output_data = {
        "metadata": {
            "total_strings": len(records),
            "total_languages": len(LANGUAGE_DISPLAY_NAMES),
            "source_language": SOURCE_LANGUAGE,
            "target_languages": [lang for lang in LANGUAGE_DISPLAY_NAMES.keys() if lang != SOURCE_LANGUAGE],
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "device_stats": device_queue.get_stats()
        },
        "strings": []
    }
    
    for record in records:
        source = record.source
        string_data = {
            "key": record.key,
            "english": {
                "text": source.content,
            },
            "translations": {}
        }
        
        # Add translation data for each language
        for lang_code in LANGUAGE_DISPLAY_NAMES.keys():
            # if lang_code == SOURCE_LANGUAGE:
            #     continue
            
            translation = record.translations.get(lang_code)
            lang_name = LANGUAGE_DISPLAY_NAMES.get(lang_code, lang_code)
            
            if translation:
                string_data["translations"][lang_code] = {
                    "language_name": lang_name,
                    "text": translation.content,
                    "fits": translation.fits,
                    "needs_manual_review": translation.domanually,
                }
            else:
                # Special handling for source language if not in translations
                if lang_code == SOURCE_LANGUAGE:
                    string_data["translations"][lang_code] = {
                        "language_name": lang_name,
                        "text": source.content,
                        "fits": True, # Assume source fits
                        "needs_manual_review": False,
                    }
                else:
                    string_data["translations"][lang_code] = {
                        "language_name": lang_name,
                        "text": "",
                        "fits": False,
                        "needs_manual_review": True,
                    }
        
        output_data["strings"].append(string_data)
    
    # Write JSON
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    
    logger.info(f"Output written to {output_path} with {len(records)} records")

def write_manual_review_json(records: List[StringRecord], output_path: str = OUTPUT_MANUAL_JSON) -> None:
    """Write separate JSON file with only items needing manual review"""
    manual_items = []
    
    for record in records:
        source = record.source
        manual_translations = {}
        
        for lang_code, translation in record.translations.items():
            if translation.domanually:
                lang_name = LANGUAGE_DISPLAY_NAMES.get(lang_code, lang_code)
                manual_translations[lang_code] = {
                    "language_name": lang_name,
                    "current_translation": translation.content,
                    "english_source": source.content,
                }
        
        if manual_translations:
            manual_items.append({
                "key": record.key,
                "english_text": source.content,
                "manual_translations": manual_translations
            })
    
    if manual_items:
        manual_data = {
            "metadata": {
                "total_manual_items": len(manual_items),
                "generated_at": time.strftime("%Y-%m-%d %H:%M:%S")
            },
            "items_needing_manual_review": manual_items
        }
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(manual_data, f, ensure_ascii=False, indent=2)
        
        logger.info(f"Manual review items written to {output_path} ({len(manual_items)} items)")
    else:
        logger.info("No items require manual review")

# -------------------- Main Pipeline --------------------
def main():
    import argparse
    import sys
    from convertCSV_to_Models import find_localization_csv, convert_csv_to_string_records
    from translate_and_attach import translate_records_english_to_all
    from measure_fit_and_update import update_fits_flags
    
    parser = argparse.ArgumentParser(
        description="Localization pipeline with multi-device load balancing and JSON output"
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Path to localization CSV file or directory"
    )
    parser.add_argument(
        "--output", 
        default=OUTPUT_JSON,
        help=f"Output JSON path (default: {OUTPUT_JSON})"
    )
    parser.add_argument(
        "--manual-output",
        default=OUTPUT_MANUAL_JSON,
        help=f"Manual review JSON path (default: {OUTPUT_MANUAL_JSON})"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=BATCH_SIZE,
        help=f"Batch size for concurrent processing (default: {BATCH_SIZE})"
    )
    parser.add_argument(
        "--devices-config",
        help="Path to JSON file with devices configuration (overrides built-in DEVICES)"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging for LLM responses"
    )
    
    args = parser.parse_args()
    
    # Load devices from config file if provided
    global device_queue, DEVICES
    if args.devices_config:
        try:
            with open(args.devices_config, 'r') as f:
                DEVICES = json.load(f)
            device_queue = DeviceQueue(DEVICES)
            logger.info(f"Loaded {len(DEVICES)} devices from {args.devices_config}")
        except Exception as e:
            logger.error(f"Failed to load devices config from {args.devices_config}: {e}")
            logger.info("Using built-in device configuration")
    
    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)
        logger.debug("Debug logging enabled")
    
    try:
        # Pipeline steps
        logger.info("Step 1: Loading CSV...")
        csv_file = find_localization_csv(args.path)
        logger.info(f"Found CSV: {csv_file}")
        records = convert_csv_to_string_records(csv_file)
        logger.info(f"Loaded {len(records)} source strings")
        
        logger.info("Step 2: Google Translate...")
        translate_records_english_to_all(records)
        
        logger.info("Step 3: Measuring fit...")
        update_fits_flags(records)
        
        overflow_pairs = needs_shortening_pairs(records)
        logger.info(f"Found {len(overflow_pairs)} translations that need shortening")
        
        if overflow_pairs:
            logger.info("Step 4: Multi-Device LLM Shortening...")
            logger.info(f"Using {len(DEVICES)} devices in round-robin load balancing")
            logger.info("WARNING: This will take AS LONG AS NEEDED with NO TIMEOUTS")
            run_thinking_batches(overflow_pairs, args.batch_size)
            
            logger.info("Step 5: Final measurement...")
            update_fits_flags(records)
        else:
            logger.info("Step 4: No shortening needed")
        
        logger.info("Step 6: Writing JSON output...")
        write_final_json(records, args.output)
        write_manual_review_json(records, args.manual_output)
        
        # Summary with device stats
        total_translations = len(records) * (len(LANGUAGE_DISPLAY_NAMES) - 1)
        final_fits = sum(1 for r in records for t in r.translations.values() if t.fits)
        final_manual = sum(1 for r in records for t in r.translations.values() if t.domanually)
        
        stats = device_queue.get_stats()
        
        logger.info("=== FINAL SUMMARY ===")
        logger.info(f"Total strings: {len(records)}")
        logger.info(f"Total translations: {total_translations}")
        logger.info(f"Final fits: {final_fits}")
        logger.info(f"Manual review needed: {final_manual}")
        logger.info(f"Success rate: {final_fits/total_translations*100:.1f}%")
        logger.info("=== DEVICE STATISTICS ===")
        for device_key, stat in stats.items():
            url, model = device_key.split("|")
            logger.info(f"  {url}:")
            logger.info(f"    Model: {model}")
            logger.info(f"    Requests: {stat['requests']}")
            logger.info(f"    Errors: {stat['errors']}")
            if stat['requests'] > 0:
                logger.info(f"    Error rate: {stat['errors']/stat['requests']*100:.1f}%")
        
    except Exception as e:
        logger.error(f"Pipeline failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()

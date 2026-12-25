import logging
import logging.handlers
from typing import List, Dict, Any
import queue

from models import FIT_STATE_FIT, FIT_STATE_NONE, StringRecord, LocalizedString, FontObj
from translate_and_attach import translate_records_english_to_all

def run_pipeline(records_dicts: List[Dict[str, Any]], msg_queue: queue.Queue, config: Dict[str, Any]):
    """
    Entry point for the subprocess.
    Reconstructs objects, sets up logging, and runs the pipeline.
    """
    # Setup logging to queue
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    h = logging.handlers.QueueHandler(msg_queue)
    root.addHandler(h)
    
    logger = logging.getLogger("pipeline")
    logger.info("Pipeline started in background process")

    try:
        # 1. Reconstruct StringRecord objects from dicts
        records = []
        for r in records_dicts:
            # Reconstruct Source
            src_data = r.get("source", {})
            font_obj = FontObj(
                font=src_data.get("font_family", FontObj.DEFAULT_FONT),
                font_size=float(src_data.get("font_size", 0.0) or 0.0),
                available_width=float(src_data.get("available_width", 0.0) or 0.0),
                available_height=float(src_data.get("available_height", 0.0) or 0.0),
            )
            source_loc = LocalizedString(
                language_code="en", # Assuming source is always en for now
                content=src_data.get("content", ""),
                font_obj=font_obj,
                fit_state=FIT_STATE_FIT,
            )
            
            # Reconstruct Translations (if any exist from previous runs or edits)
            translations = {}
            if "translations" in r:
                for lang, t_data in r["translations"].items():
                     # If text is empty, skip or create empty?
                     # The existing scripts expect LocalizedString objects
                     t_font_obj = FontObj(
                        font=font_obj.font,
                        font_size=font_obj.font_size,
                        available_width=font_obj.available_width,
                        available_height=font_obj.available_height
                     )
                     translations[lang] = LocalizedString(
                         language_code=lang,
                         content=t_data.get("text", ""),
                         font_obj=t_font_obj,
                         fit_state=t_data.get("fit_state", FIT_STATE_NONE),
                     )

            rec = StringRecord(
                key=r.get("key", ""),
                row_index=r.get("row_index", -1),
                source=source_loc,
                translations=translations
            )
            records.append(rec)

        def serialize_records(current_records: List[StringRecord]) -> List[Dict[str, Any]]:
            serialized = []
            for rec in current_records:
                t_dict = {}
                for lang, loc in rec.translations.items():
                    t_dict[lang] = {
                        "language_name": lang,
                        "text": loc.content,
                        "fit_state": loc.fit_state,
                    }
                serialized.append({
                    "key": rec.key,
                    "row_index": rec.row_index,
                    "source": {
                        "content": rec.source.content,
                    },
                    "translations": t_dict
                })
            return serialized

        def build_updates(pairs: List[tuple[StringRecord, str]]) -> List[Dict[str, Any]]:
            updates = []
            for rec, lang in pairs:
                loc = rec.translations.get(lang)
                if loc is None:
                    continue
                updates.append({
                    "key": rec.key,
                    "lang": lang,
                    "translation": {
                        "language_name": lang,
                        "text": loc.content,
                        "fit_state": loc.fit_state,
                    }
                })
            return updates

        # 2. Run Pipeline Steps
        translation_mode = "google_only"
        languages = None
        if isinstance(config, dict):
            translation_mode = config.get("translation_mode", "google_only")
            languages = config.get("languages")
        
        def translation_item_complete_callback(pairs: List[tuple[StringRecord, str]]) -> None:
            updates = build_updates(pairs)
            if updates:
                msg_queue.put({"type": "PARTIAL_RESULT", "updates": updates})

        # Translation
        logger.info("--- Starting Translation ---")
        translate_records_english_to_all(
            records,
            languages=languages,
            item_complete_callback=translation_item_complete_callback,
        )

        # Send initial snapshot so UI can show processed translations immediately
        msg_queue.put({"type": "SNAPSHOT", "data": serialize_records(records)})
        
        logger.info("--- Translation mode: google_only (no additional shortening step) ---")
        msg_queue.put({"type": "COMPLETED"})
        logger.info("Pipeline completed successfully")

    except Exception as e:
        logger.exception("Pipeline failed: %s", e)
        msg_queue.put({"type": "ERROR", "message": str(e)})
    finally:
        root.removeHandler(h)

def run_adhoc_pipeline(text: str, msg_queue: queue.Queue, languages: List[str] = None):
    """
    Background process for ad-hoc string processing.
    
    Args:
        text: English text to translate
        queue: Multiprocessing queue for logging
        languages: Optional list of language codes to translate to. None = all languages.
    """
    # Setup logging to queue
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    h = logging.handlers.QueueHandler(msg_queue)
    root.addHandler(h)
    
    logger = logging.getLogger("adhoc")
    logger.info(f"Ad-hoc processing started for: '{text}'")
    if languages:
        logger.info(f"Target languages: {', '.join(languages)}")
    else:
        logger.info("Target languages: All")

    try:
        from models import StringRecord, LocalizedString, FontObj, LANGUAGE_DISPLAY_NAMES, SOURCE_LANGUAGE
        from translate_and_attach import translate_records_english_to_all
        # 1. Create a dummy record
        font_obj = FontObj()
        
        source_loc = LocalizedString(SOURCE_LANGUAGE, text, font_obj)
        rec = StringRecord(key="adhoc", source=source_loc)
        
        # 2. Translate (with optional language filter)
        logger.info("Translating...")
        translate_records_english_to_all([rec], languages=languages)
        
        # 3. Build response using direct translations only
        final_results = {}
        
        for lang, loc in rec.translations.items():
            lang_name = LANGUAGE_DISPLAY_NAMES.get(lang, lang)
            original = loc.content
            shortened = original
            
            final_results[lang] = {
                "language_name": lang_name,
                "original": original,
                "shortened": shortened,
                "fit_state": loc.fit_state,
            }
            
        msg_queue.put({"type": "RESULT", "data": {
            "english": text,
            "translations": final_results
        }})
        logger.info("Ad-hoc processing completed")

    except Exception as e:
        logger.exception("Ad-hoc failed: %s", e)
        msg_queue.put({"type": "ERROR", "message": str(e)})
    finally:
        root.removeHandler(h)

import threading
import logging
import queue
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.pipeline_wrapper import run_pipeline

router = APIRouter()

# Store active tasks: task_id -> {"queue": queue.Queue, "thread": threading.Thread}
tasks: Dict[str, Dict[str, Any]] = {}


class StartProcessRequest(BaseModel):
    records: List[Dict[str, Any]]
    config: Dict[str, Any] = Field(default_factory=dict)
    project_id: Optional[str] = None
    languages: Optional[List[str]] = None

@router.post("/process/start")
async def start_process(request: StartProcessRequest):
    active_records = [
        record for record in request.records
        if not bool(record.get("is_junk", False))
    ]
    if not active_records:
        raise HTTPException(status_code=400, detail="No active records to process")

    task_id = str(uuid.uuid4())
    config = dict(request.config or {})
    project_id = request.project_id or config.get("project_id")

    if request.languages is not None:
        from models import TARGET_LANGUAGE_CODES

        languages = list(dict.fromkeys(request.languages))
        invalid_languages = [lang for lang in languages if lang not in TARGET_LANGUAGE_CODES]
        if invalid_languages:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported target languages: {', '.join(invalid_languages)}",
            )
        if not languages:
            raise HTTPException(status_code=400, detail="Select at least one target language")
        config["languages"] = languages

    translation_mode = config.get("translation_mode", "google_only")
    llm_url = config.get("llm_url")
    if project_id:
        from backend.services.project_service import ProjectService
        project_service = ProjectService()
        project = project_service.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        translation_mode = project.translation_mode
        if project.llm_url:
            llm_url = project.llm_url

    if translation_mode != "google_only":
        raise HTTPException(status_code=400, detail="Invalid translation mode")

    config["translation_mode"] = translation_mode
    if llm_url:
        config["llm_url"] = llm_url
    
    # Create a thread-safe queue for logs and results
    task_queue = queue.Queue()
    
    # Start the pipeline in a background thread
    t = threading.Thread(target=run_pipeline, args=(active_records, task_queue, config), daemon=True)
    t.start()
    
    tasks[task_id] = {
        "queue": task_queue,
        "thread": t,
        "result": None,
        "status": "running"
    }
    
    return {"task_id": task_id, "message": "Processing started"}

@router.get("/process/{task_id}/status")
async def get_status(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    
    task = tasks[task_id]
    mp_queue = task["queue"]
    
    # Drain queue for new logs/messages
    new_logs = []
    updates = []
    snapshot = None
    try:
        while not mp_queue.empty():
            msg = mp_queue.get_nowait()
            if isinstance(msg, dict) and "type" in msg:
                if msg["type"] == "RESULT":
                    task["result"] = msg["data"]
                    task["status"] = "completed"
                elif msg["type"] == "COMPLETED":
                    task["result"] = None
                    task["status"] = "completed"
                elif msg["type"] == "ERROR":
                    task["status"] = "failed"
                    new_logs.append({"type": "error", "message": msg["message"]})
                elif msg["type"] == "PROGRESS":
                    task["progress"] = {
                        "completed": msg.get("completed", 0),
                        "total": msg.get("total", 0)
                    }
                elif msg["type"] == "SNAPSHOT":
                    snapshot = msg.get("data")
                elif msg["type"] == "PARTIAL_RESULT":
                    updates.extend(msg.get("updates", []))
            elif isinstance(msg, logging.LogRecord):
                new_logs.append({
                    "type": "log", 
                    "level": msg.levelname, 
                    "message": msg.getMessage(),
                    "time": msg.created
                })
            else:
                new_logs.append({"type": "log", "level": "INFO", "message": str(msg)})
    except queue.Empty:
        pass
        
    # Check process status if still marked running
    if task["status"] == "running":
        if not task["thread"].is_alive():
            # Double check queue one last time? 
            # (Already drained above, so if empty and dead, it's done or failed)
            if task["result"] is None:
                 task["status"] = "failed"
                 new_logs.append({"type": "error", "message": "Process terminated unexpectedly"})

    return {
        "status": task["status"],
        "logs": new_logs,
        "result": task["result"] if task["status"] == "completed" else None,
        "snapshot": snapshot,
        "updates": updates,
        "progress": task.get("progress", {"completed": 0, "total": 0})
    }

@router.post("/process/save-results")
async def save_pipeline_results(payload: Dict[str, Any]):
    """
    Persist completed pipeline translations back to the project DB.

    After the pipeline finishes the frontend calls this with the translated
    records so that:
      1. Re-importing the same Xcode zip reuses DB translations instead of
         calling Google Translate again.
      2. The global translation cache is updated with the latest saved
         translations.

    Payload: { "project_id": str, "records": [ ...serialised StringRecord... ] }
    """
    project_id = payload.get("project_id")
    records_data: List[Dict[str, Any]] = payload.get("records") or []

    if not project_id:
        raise HTTPException(status_code=400, detail="project_id is required")
    if not records_data:
        return {"message": "No records to save", "saved": 0}

    from models import FIT_STATE_FIT, FontObj, LocalizedString, StringRecord, SOURCE_LANGUAGE
    from backend.services.translation_markers import is_storable_translation_text
    from backend.services.project_service import ProjectService
    from backend.services.xcode_import_service import update_translation_cache_with_records

    project_service = ProjectService()
    project = project_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Reconstruct StringRecord objects from the serialised frontend payload
    string_records: List[StringRecord] = []
    for r in records_data:
        if r.get("is_junk"):
            continue
        src_data = r.get("source", {})
        font_obj = FontObj()
        source_loc = LocalizedString(
            language_code=SOURCE_LANGUAGE,
            content=src_data.get("content", ""),
            font_obj=font_obj,
            fit_state=FIT_STATE_FIT,
        )
        translations: Dict[str, Any] = {}
        from models import LocalizedString as LS
        for lang, t_data in (r.get("translations") or {}).items():
            text = (t_data.get("text") or "").strip()
            if not is_storable_translation_text(text):
                continue
            translations[lang] = LS(
                language_code=lang,
                content=text,
                font_obj=font_obj,
                fit_state=t_data.get("fit_state", FIT_STATE_FIT),
            )
        rec = StringRecord(
            key=r.get("key", ""),
            row_index=r.get("row_index"),
            source=source_loc,
            translations=translations,
        )
        string_records.append(rec)

    try:
        project_service.save_project_records(project_id, string_records)
        update_translation_cache_with_records(string_records)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save results: {exc}")

    return {"message": "Results saved", "saved": len(string_records)}


@router.post("/process/adhoc")
async def process_adhoc(payload: Dict[str, Any]):
    """
    Ad-hoc string processing with language selection.
    Returns a task_id for polling.
    """
    text = payload.get("text", "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text is required")
    
    # Extract language selection (defaults to None = all languages)
    languages = payload.get("languages", None)

    from backend.pipeline_wrapper import run_adhoc_pipeline
    
    task_id = str(uuid.uuid4())
    task_queue = queue.Queue()
    
    t = threading.Thread(target=run_adhoc_pipeline, args=(text, task_queue, languages), daemon=True)
    t.start()
    
    tasks[task_id] = {
        "queue": task_queue,
        "thread": t,
        "result": None,
        "status": "running"
    }
    
    return {"task_id": task_id, "message": "Ad-hoc processing started"}

@router.post("/process/reprocess-record")
async def reprocess_record(payload: Dict[str, Any]):
    """
    Reprocess a single record by re-translating it.
    """
    record_key = payload.get("key")
    source_text = payload.get("source_text")
    project_id = payload.get("project_id")
    
    if not source_text:
        raise HTTPException(status_code=400, detail="Source text is required")
    
    from models import FIT_STATE_FIT, StringRecord, LocalizedString, FontObj, SOURCE_LANGUAGE
    from translate_and_attach import translate_records_english_to_all

    logger = logging.getLogger(__name__)
    logger.info(f"=== REPROCESS START: '{source_text}' ===")

    translation_mode = "google_only"
    if project_id:
        from backend.services.project_service import ProjectService
        project_service = ProjectService()
        project = project_service.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        translation_mode = project.translation_mode
    
    # Create updated record
    font_obj = FontObj()
    source_loc = LocalizedString(SOURCE_LANGUAGE, source_text, font_obj)
    rec = StringRecord(key=record_key or "temp", source=source_loc)
    
    # Translate
    logger.info("Translating...")
    translate_records_english_to_all([rec], force_refresh=True)
    logger.info(f"Got {len(rec.translations)} translations")
    
    logger.info("Skipping fit measurement and shortening (translation_mode=google_only)")
    logger.info("=== REPROCESS END ===")
    
    # Convert to response format
    translations = {}
    for lang, loc in rec.translations.items():
        translations[lang] = {
            "language_name": lang,
            "text": loc.content,
            "fit_state": loc.fit_state,
        }
    
    return {
        "key": rec.key,
        "source": {
            "content": rec.source.content,
        },
        "translations": translations
    }

@router.post("/process/export-localization")
async def export_localization(records: List[Dict[str, Any]]):
    """
    Export records as iOS/macOS .lproj folders with Localizable.strings files.
    Returns a zip file.
    """
    import tempfile
    import shutil
    import os
    from pathlib import Path
    from fastapi.responses import Response
    
    # Create temp directory
    with tempfile.TemporaryDirectory() as tmp_dir:
        base_path = Path(tmp_dir) / "Localization"
        base_path.mkdir()
        
        # Group translations by language
        translations_by_lang = {}
        
        for record in records:
            if bool(record.get("is_junk", False)):
                continue

            source_text = record.get("source", {}).get("content", "")
            translations = record.get("translations", {})

            if source_text:
                translations_by_lang.setdefault("en", []).append((source_text, source_text))

            for lang, trans_data in translations.items():
                if lang not in translations_by_lang:
                    translations_by_lang[lang] = []
                
                translation_text = trans_data.get("text", "")

                translations_by_lang[lang].append((source_text, translation_text))
        
        # Create .lproj folders and Localizable.strings files
        for lang, trans_pairs in translations_by_lang.items():
            lang_folder = base_path / f"{lang}.lproj"
            lang_folder.mkdir()
            
            strings_file = lang_folder / "Localizable.strings"
            
            with open(strings_file, 'w', encoding='utf-8') as f:
                for source, translation in trans_pairs:
                    # Escape quotes
                    source_escaped = source.replace('"', '\\"')
                    translation_escaped = translation.replace('"', '\\"')
                    f.write(f'"{source_escaped}" = "{translation_escaped}";\n')
        
        # Create zip
        zip_path = Path(tmp_dir) / "Localization"
        shutil.make_archive(str(zip_path), 'zip', base_path)
        
        # Read zip into memory before temp dir is deleted
        zip_file = f"{zip_path}.zip"
        with open(zip_file, 'rb') as f:
            zip_bytes = f.read()
        
    # Return zip as response
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": "attachment; filename=Localization.zip"
        }
    )

@router.post("/process/update-csv-cell")
async def update_csv_cell(payload: Dict[str, Any]):
    """
    Update a specific cell in the CSV file.
    Payload: { "project_id": str, "row_index": int, "column": str, "value": str }
    """
    project_id = payload.get("project_id")
    row_index = payload.get("row_index")
    column = payload.get("column")
    value = payload.get("value")

    if not project_id or row_index is None or not column:
        raise HTTPException(status_code=400, detail="Missing required fields")

    from backend.services.project_service import ProjectService

    project_service = ProjectService()
    try:
        normalized_row_index = int(row_index)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="row_index must be an integer")

    try:
        new_value = project_service.update_source_text(
            project_id=project_id,
            row_index=normalized_row_index,
            column=str(column),
            value=str(value or ""),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to update record: {exc}")

    return {"message": "CSV updated", "new_value": new_value}

@router.post("/process/append-csv-row")
async def append_csv_row(payload: Dict[str, Any]):
    """
    Append a new row to the CSV file.
    Payload: { "project_id": str, "value": str, "column": str }
    Returns: { "row_index": int }
    """
    project_id = payload.get("project_id")
    value = (payload.get("value") or "").strip()
    column = payload.get("column") or "Text"

    if not project_id:
        raise HTTPException(status_code=400, detail="Missing required field: project_id")
    if not value:
        raise HTTPException(status_code=400, detail="Missing required field: value")

    target_col = "Text" if column in ("source_text", "Text") else column
    if target_col != "Text":
        raise HTTPException(status_code=400, detail="Only 'Text' column is supported")

    from backend.services.project_service import ProjectService

    project_service = ProjectService()
    try:
        record = project_service.append_row(project_id, value)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to append record: {exc}")

    return {"message": "CSV row appended", "row_index": record.row_index, "key": record.key}

@router.post("/process/bulk-delete-csv-rows")
async def bulk_delete_csv_rows(payload: Dict[str, Any]):
    """
    Delete multiple rows at once.
    Payload: { "project_id": str, "row_indices": [int] }
    """
    project_id = payload.get("project_id")
    row_indices = payload.get("row_indices", [])

    if not project_id:
        raise HTTPException(status_code=400, detail="Missing required field: project_id")
    if not isinstance(row_indices, list) or not row_indices:
        raise HTTPException(status_code=400, detail="row_indices must be a non-empty list")

    try:
        indices = [int(i) for i in row_indices]
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="All row_indices must be integers")

    from backend.services.project_service import ProjectService

    project_service = ProjectService()
    try:
        total_rows = project_service.delete_rows(project_id, indices)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to delete records: {exc}")

    return {
        "message": f"{len(indices)} rows deleted",
        "deleted_count": len(indices),
        "total_rows": total_rows,
    }

@router.post("/process/manual-update")
async def manual_update(payload: Dict[str, Any]):
    """
    Update a translation manually and mark it as fit by default.
    Payload: { 
        "record_key": str, 
        "lang": str, 
        "new_translation": str,
        "source_text": str
    }
    Returns: { "fit_state": str, "text": str }
    """
    new_translation = payload.get("new_translation", "").strip()
    source_text = payload.get("source_text", "")
    lang = payload.get("lang", "")
    
    if not new_translation or not source_text or not lang:
        raise HTTPException(status_code=400, detail="Missing required fields: new_translation, source_text, lang")
    
    return {
        "fit_state": "fit",
        "text": new_translation
    }

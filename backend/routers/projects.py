from typing import Any, Dict, List

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from models import StringRecord
from backend.services.project_service import ProjectService, RecordStateChange

router = APIRouter()
project_service = ProjectService()

# Request/Response models
class CreateProjectRequest(BaseModel):
    name: str

class UpdateLlmUrlRequest(BaseModel):
    llm_url: str | None = None


class BatchRecordStateItem(BaseModel):
    key: str
    source_content: str


class BatchRecordStateRequest(BaseModel):
    records: List[BatchRecordStateItem]


def serialize_record(rec: StringRecord) -> Dict[str, Any]:
    record_dict: Dict[str, Any] = {
        "key": rec.key,
        "source": {
            "content": rec.source.content,
        },
        "translations": {},
        "is_junk": bool(getattr(rec, "is_junk", False)),
        "is_included_override": bool(getattr(rec, "is_included_override", False)),
    }

    if hasattr(rec, "row_index"):
        record_dict["row_index"] = rec.row_index

    for lang, trans in rec.translations.items():
        if isinstance(trans, dict):
            record_dict["translations"][lang] = trans
        else:
            record_dict["translations"][lang] = {
                "text": trans.content if hasattr(trans, "content") else str(trans),
                "fit_state": trans.fit_state if hasattr(trans, "fit_state") else "none",
                "language_name": trans.language_code if hasattr(trans, "language_code") else lang,
            }

    return record_dict

# ==================== Project CRUD ====================

@router.get("/users/{username}/projects")
async def get_user_projects(username: str):
    """Get all projects for a user"""
    projects = project_service.get_user_projects(username)
    
    return [
        {
            "id": p.id,
            "name": p.name,
            "user_username": p.user_username,
            "created_at": p.created_at,
            "updated_at": p.updated_at,
            "csv_filename": p.csv_filename,
            "record_count": p.record_count,
            "translation_mode": p.translation_mode,
            "llm_url": p.llm_url
        }
        for p in projects
    ]

@router.post("/users/{username}/projects")
async def create_project(username: str, request: CreateProjectRequest):
    """Create a new project for a user"""
    if not request.name or not request.name.strip():
        raise HTTPException(status_code=400, detail="Project name is required")

    project = project_service.create_project(username, request.name.strip())
    
    return {
        "id": project.id,
        "name": project.name,
        "user_username": project.user_username,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "csv_filename": project.csv_filename,
        "record_count": project.record_count,
        "translation_mode": project.translation_mode,
        "llm_url": project.llm_url
    }

@router.get("/projects/{project_id}")
async def get_project(project_id: str):
    """Get a specific project"""
    project = project_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    return {
        "id": project.id,
        "name": project.name,
        "user_username": project.user_username,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "csv_filename": project.csv_filename,
        "record_count": project.record_count,
        "translation_mode": project.translation_mode,
        "llm_url": project.llm_url,
    }

@router.put("/projects/{project_id}/llm-url")
async def update_llm_url(project_id: str, request: UpdateLlmUrlRequest):
    """Update project's LLM URL"""
    llm_url = (request.llm_url or "").strip()
    if llm_url == "":
        llm_url = None

    project = project_service.update_llm_url(project_id, llm_url)

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    return {
        "id": project.id,
        "name": project.name,
        "llm_url": project.llm_url
    }

@router.delete("/projects/{project_id}")
async def delete_project(project_id: str):
    """Delete a project and all its data"""
    success = project_service.delete_project(project_id)
    
    if not success:
        raise HTTPException(status_code=404, detail="Project not found")
    
    return {"message": "Project deleted successfully"}

# ==================== Project CSV & Records ====================

@router.post("/projects/{project_id}/upload-csv")
async def upload_csv_to_project(project_id: str, file: UploadFile = File(...)):
    """Upload a CSV file to a project"""
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="File must be a CSV")

    try:
        content = await file.read()
        records = project_service.save_project_csv(project_id, content, file.filename)
        serialized_records = [serialize_record(rec) for rec in records]
        
        return {
            "message": "CSV uploaded successfully",
            "filename": file.filename,
            "record_count": len(records),
            "records": serialized_records
        }

    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process CSV: {str(e)}")

@router.post("/projects/{project_id}/upload-xcode")
async def upload_xcode_project(project_id: str, file: UploadFile = File(...)):
    """Upload a zipped Xcode project and extract strings from .swift files"""
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="File must be a .zip archive")

    try:
        content = await file.read()
        records = project_service.import_xcode_project(project_id, content, file.filename)
        serialized_records = [serialize_record(rec) for rec in records]

        return {
            "message": "Xcode project imported successfully",
            "filename": file.filename,
            "record_count": len(records),
            "records": serialized_records,
        }

    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to process Xcode project: {str(e)}"
        )

@router.get("/projects/{project_id}/records")
async def get_project_records(project_id: str):
    """Get all records for a project"""
    try:
        records = project_service.get_project_records(project_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return [serialize_record(rec) for rec in records]

@router.post("/projects/{project_id}/records/mark-junk-batch")
async def mark_project_records_as_junk(
    project_id: str,
    request: BatchRecordStateRequest,
):
    try:
        updates = project_service.mark_records_as_junk(
            project_id,
            [
                RecordStateChange(key=item.key, source_content=item.source_content)
                for item in request.records
            ],
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to mark records as junk: {exc}")

    return {
        "count": len(updates),
        "records": updates,
    }


@router.post("/projects/{project_id}/records/include-batch")
async def include_project_records(
    project_id: str,
    request: BatchRecordStateRequest,
):
    try:
        updates = project_service.include_records_for_project(
            project_id,
            [
                RecordStateChange(key=item.key, source_content=item.source_content)
                for item in request.records
            ],
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to include records: {exc}")

    return {
        "count": len(updates),
        "records": updates,
    }

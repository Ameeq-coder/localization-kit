from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.services.sync_service import RemotePushSyncService

router = APIRouter()


@router.post("/sync/push-remote")
async def push_remote_sync():
    try:
        service = RemotePushSyncService()
        return service.push_to_remote()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to sync remote database: {exc}")

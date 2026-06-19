import asyncio
import logging
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from .. import storage
from ..services.sync_engine import run_sync_in_background

logger = logging.getLogger(__name__)
router = APIRouter()


class SyncRequest(BaseModel):
    dry_run: bool = False


@router.post("/run")
async def trigger_sync(body: SyncRequest, request: Request):
    lock: asyncio.Lock = request.app.state.sync_lock
    if lock.locked():
        raise HTTPException(409, "A sync is already in progress")

    async def _run():
        async with lock:
            await run_sync_in_background(trigger="manual", dry_run=body.dry_run)

    asyncio.create_task(_run())
    return {"message": "Sync started", "dry_run": body.dry_run}


@router.get("/status")
async def sync_status(request: Request):
    lock: asyncio.Lock = request.app.state.sync_lock
    runs = await storage.read_runs()
    return {
        "is_running": lock.locked(),
        "last_run": runs[0] if runs else None,
    }


@router.get("/runs")
async def list_runs(skip: int = 0, limit: int = 20):
    runs = await storage.read_runs()
    return {"total": len(runs), "items": runs[skip: skip + limit]}


@router.get("/runs/{run_id}/events")
async def get_run_events(run_id: int):
    events = await storage.read_events(run_id=run_id, limit=5000)
    return {"items": events}

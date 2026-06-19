import asyncio
import logging
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from ..database import get_db
from ..models.sync_run import SyncRun, SyncEvent
from ..services.sync_engine import run_sync_in_background

logger = logging.getLogger(__name__)
router = APIRouter()


class SyncRequest(BaseModel):
    dry_run: bool = False


@router.post("/run")
async def trigger_sync(body: SyncRequest, request: Request):
    lock: asyncio.Lock = request.app.state.sync_lock
    if lock.locked():
        raise HTTPException(status_code=409, detail="A sync is already in progress")

    async def _run():
        async with lock:
            await run_sync_in_background(trigger="manual", dry_run=body.dry_run)

    asyncio.create_task(_run())
    return {"message": "Sync started", "dry_run": body.dry_run}


@router.get("/status")
async def sync_status(request: Request, db: AsyncSession = Depends(get_db)):
    lock: asyncio.Lock = request.app.state.sync_lock
    is_running = lock.locked()

    result = await db.execute(select(SyncRun).order_by(desc(SyncRun.started_at)).limit(1))
    last_run = result.scalar_one_or_none()

    return {
        "is_running": is_running,
        "last_run": _run_to_dict(last_run) if last_run else None,
    }


@router.get("/runs")
async def list_runs(skip: int = 0, limit: int = 20, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(SyncRun).order_by(desc(SyncRun.started_at)).offset(skip).limit(limit)
    )
    runs = result.scalars().all()

    count_result = await db.execute(select(SyncRun))
    total = len(count_result.scalars().all())

    return {"total": total, "items": [_run_to_dict(r) for r in runs]}


@router.get("/runs/{run_id}/events")
async def get_run_events(run_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(SyncEvent)
        .where(SyncEvent.sync_run_id == run_id)
        .order_by(SyncEvent.created_at)
    )
    events = result.scalars().all()
    return {"items": [_event_to_dict(e) for e in events]}


def _run_to_dict(r: SyncRun) -> dict:
    return {
        "id": r.id,
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        "trigger": r.trigger,
        "dry_run": r.dry_run,
        "status": r.status,
        "devices_total": r.devices_total,
        "devices_created": r.devices_created,
        "devices_updated": r.devices_updated,
        "devices_skipped": r.devices_skipped,
        "checkouts_done": r.checkouts_done,
        "conflicts_found": r.conflicts_found,
        "errors_count": r.errors_count,
    }


def _event_to_dict(e: SyncEvent) -> dict:
    return {
        "id": e.id,
        "sync_run_id": e.sync_run_id,
        "jc_system_id": e.jc_system_id,
        "event_type": e.event_type,
        "old_value": e.old_value,
        "new_value": e.new_value,
        "detail": e.detail,
        "dry_run": e.dry_run,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }

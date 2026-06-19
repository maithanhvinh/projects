import csv
import io
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from ..database import get_db
from ..models.sync_run import SyncEvent

router = APIRouter()


@router.get("/events")
async def list_events(
    skip: int = 0,
    limit: int = 100,
    event_type: str | None = None,
    jc_system_id: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    q = select(SyncEvent).order_by(desc(SyncEvent.created_at))

    if event_type:
        q = q.where(SyncEvent.event_type.ilike(f"%{event_type}%"))
    if jc_system_id:
        q = q.where(SyncEvent.jc_system_id == jc_system_id)

    result = await db.execute(q.offset(skip).limit(limit))
    events = result.scalars().all()

    return {"items": [_event_to_dict(e) for e in events]}


@router.get("/export")
async def export_events(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(SyncEvent).order_by(desc(SyncEvent.created_at)).limit(10000)
    )
    events = result.scalars().all()

    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=["id", "sync_run_id", "jc_system_id", "event_type",
                    "old_value", "new_value", "detail", "dry_run", "created_at"],
    )
    writer.writeheader()
    for e in events:
        writer.writerow(_event_to_dict(e))

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=sync_events.csv"},
    )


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

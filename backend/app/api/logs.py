import csv
import io
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from .. import storage

router = APIRouter()


@router.get("/events")
async def list_events(
    skip: int = 0,
    limit: int = 100,
    event_type: str | None = None,
    jc_system_id: str | None = None,
):
    events = await storage.read_events(
        limit=skip + limit,
        event_type=event_type,
        jc_system_id=jc_system_id,
    )
    return {"items": events[skip:]}


@router.get("/export")
async def export_events():
    events = await storage.read_events(limit=100_000)
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=["run_id", "jc_system_id", "event_type",
                    "old_value", "new_value", "detail", "dry_run", "created_at"],
        extrasaction="ignore",
    )
    writer.writeheader()
    for e in events:
        writer.writerow(e)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=sync_events.csv"},
    )

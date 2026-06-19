import asyncio
import logging
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func

from ..database import get_db
from ..models.device_mapping import DeviceMapping
from ..models.sync_run import SyncEvent
from ..services.sync_engine import build_engine_from_db

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("")
async def list_devices(
    skip: int = 0,
    limit: int = 50,
    filter: str = Query(default="all", pattern="^(all|conflict|error|unmatched)$"),
    db: AsyncSession = Depends(get_db),
):
    q = select(DeviceMapping).order_by(desc(DeviceMapping.last_synced_at))

    if filter == "conflict":
        q = q.where(DeviceMapping.conflict_flag == True)
    elif filter == "error":
        q = q.where(DeviceMapping.last_sync_result == "error")
    elif filter == "unmatched":
        q = q.where(DeviceMapping.snipeit_asset_id == None)

    count_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(count_q)).scalar()

    result = await db.execute(q.offset(skip).limit(limit))
    devices = result.scalars().all()

    return {"total": total, "items": [_mapping_to_dict(d) for d in devices]}


@router.get("/stats")
async def device_stats(db: AsyncSession = Depends(get_db)):
    total = (await db.execute(select(func.count()).select_from(DeviceMapping))).scalar()
    conflicts = (await db.execute(
        select(func.count()).select_from(DeviceMapping).where(DeviceMapping.conflict_flag == True)
    )).scalar()
    errors = (await db.execute(
        select(func.count()).select_from(DeviceMapping).where(DeviceMapping.last_sync_result == "error")
    )).scalar()
    unmatched = (await db.execute(
        select(func.count()).select_from(DeviceMapping).where(DeviceMapping.snipeit_asset_id == None)
    )).scalar()
    ok = (await db.execute(
        select(func.count()).select_from(DeviceMapping).where(DeviceMapping.last_sync_result == "ok")
    )).scalar()

    return {
        "total": total,
        "ok": ok,
        "conflicts": conflicts,
        "errors": errors,
        "unmatched": unmatched,
    }


@router.get("/{jc_system_id}")
async def get_device(jc_system_id: str, db: AsyncSession = Depends(get_db)):
    mapping = await DeviceMapping.get_by_jc_id(db, jc_system_id)
    if not mapping:
        raise HTTPException(status_code=404, detail="Device not found")

    events_result = await db.execute(
        select(SyncEvent)
        .where(SyncEvent.jc_system_id == jc_system_id)
        .order_by(desc(SyncEvent.created_at))
        .limit(50)
    )
    events = events_result.scalars().all()

    return {
        **_mapping_to_dict(mapping),
        "recent_events": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "old_value": e.old_value,
                "new_value": e.new_value,
                "detail": e.detail,
                "dry_run": e.dry_run,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in events
        ],
    }


class OverrideAssetBody(BaseModel):
    snipeit_asset_id: int


@router.patch("/{jc_system_id}/override-asset")
async def override_asset(
    jc_system_id: str, body: OverrideAssetBody, db: AsyncSession = Depends(get_db)
):
    mapping = await DeviceMapping.get_by_jc_id(db, jc_system_id)
    if not mapping:
        raise HTTPException(status_code=404, detail="Device not found")
    mapping.snipeit_asset_id = body.snipeit_asset_id
    mapping.last_sync_result = None
    await db.commit()
    return {"message": "Asset override saved", "snipeit_asset_id": body.snipeit_asset_id}


@router.post("/{jc_system_id}/resolve-conflict")
async def resolve_conflict(jc_system_id: str, db: AsyncSession = Depends(get_db)):
    mapping = await DeviceMapping.get_by_jc_id(db, jc_system_id)
    if not mapping:
        raise HTTPException(status_code=404, detail="Device not found")
    mapping.conflict_flag = False
    mapping.conflict_detail = None
    await db.commit()
    return {"message": "Conflict cleared — next sync will re-evaluate and checkout if needed"}


@router.post("/{jc_system_id}/force-sync")
async def force_sync(jc_system_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    mapping = await DeviceMapping.get_by_jc_id(db, jc_system_id)
    if not mapping:
        raise HTTPException(status_code=404, detail="Device not found")

    lock: asyncio.Lock = request.app.state.sync_lock
    if lock.locked():
        raise HTTPException(status_code=409, detail="A full sync is in progress — try again after it finishes")

    from ..database import AsyncSessionLocal
    from ..models.sync_run import SyncRun
    from datetime import datetime, timezone

    async def _run():
        async with AsyncSessionLocal() as fresh_db:
            try:
                engine = await build_engine_from_db(fresh_db, dry_run=False)
                systems = await engine.jc.list_all_systems()
                jc_device = next((s for s in systems if s["id"] == jc_system_id), None)
                if not jc_device:
                    logger.warning(f"force-sync: device {jc_system_id} not found in JumpCloud")
                    return
                jc_user_map = await engine.jc.build_user_map()
                si_user_map = await engine.si.build_user_map()

                run = SyncRun(trigger="force-single", dry_run=False, status="running", devices_total=1)
                fresh_db.add(run)
                await fresh_db.commit()
                await fresh_db.refresh(run)
                await engine._sync_device(run, jc_device, jc_user_map, si_user_map)
                run.status = "completed"
                run.finished_at = datetime.now(timezone.utc)
                await fresh_db.commit()
            except Exception:
                logger.exception(f"Force sync failed for {jc_system_id}")

    asyncio.create_task(_run())
    return {"message": f"Force sync started for {jc_system_id}"}


def _mapping_to_dict(m: DeviceMapping) -> dict:
    return {
        "id": m.id,
        "jc_system_id": m.jc_system_id,
        "jc_serial_number": m.jc_serial_number,
        "jc_display_name": m.jc_display_name,
        "jc_os": m.jc_os,
        "jc_user_id": m.jc_user_id,
        "jc_user_email": m.jc_user_email,
        "jc_user_display": m.jc_user_display,
        "snipeit_asset_id": m.snipeit_asset_id,
        "snipeit_asset_tag": m.snipeit_asset_tag,
        "snipeit_asset_name": m.snipeit_asset_name,
        "snipeit_user_id": m.snipeit_user_id,
        "snipeit_user_email": m.snipeit_user_email,
        "last_synced_at": m.last_synced_at.isoformat() if m.last_synced_at else None,
        "last_sync_result": m.last_sync_result,
        "sync_error_detail": m.sync_error_detail,
        "conflict_flag": m.conflict_flag,
        "conflict_detail": m.conflict_detail,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }

import asyncio
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from .. import storage
from ..services.sync_engine import build_engine_from_config

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("")
async def list_devices(skip: int = 0, limit: int = 50, filter: str = "all"):
    mappings = await storage.read_mappings()
    items = list(mappings.values())

    if filter == "conflict":
        items = [m for m in items if m.get("conflict_flag")]
    elif filter == "error":
        items = [m for m in items if m.get("last_sync_result") == "error"]
    elif filter == "unmatched":
        items = [m for m in items if not m.get("snipeit_asset_id")]

    items.sort(key=lambda m: m.get("last_synced_at") or "", reverse=True)
    return {"total": len(items), "items": items[skip: skip + limit]}


@router.get("/stats")
async def device_stats():
    mappings = await storage.read_mappings()
    items = list(mappings.values())
    return {
        "total": len(items),
        "ok": sum(1 for m in items if m.get("last_sync_result") == "ok"),
        "conflicts": sum(1 for m in items if m.get("conflict_flag")),
        "errors": sum(1 for m in items if m.get("last_sync_result") == "error"),
        "unmatched": sum(1 for m in items if not m.get("snipeit_asset_id")),
    }


@router.get("/{jc_system_id}")
async def get_device(jc_system_id: str):
    mappings = await storage.read_mappings()
    if jc_system_id not in mappings:
        raise HTTPException(404, "Device not found")
    events = await storage.read_events(jc_system_id=jc_system_id, limit=50)
    return {**mappings[jc_system_id], "recent_events": events}


class OverrideBody(BaseModel):
    snipeit_asset_id: int


@router.patch("/{jc_system_id}/override-asset")
async def override_asset(jc_system_id: str, body: OverrideBody):
    mappings = await storage.read_mappings()
    if jc_system_id not in mappings:
        raise HTTPException(404, "Device not found")
    mapping = mappings[jc_system_id]
    mapping["snipeit_asset_id"] = body.snipeit_asset_id
    mapping["last_sync_result"] = None
    await storage.write_mapping(jc_system_id, mapping)
    return {"message": "Asset override saved"}


@router.post("/{jc_system_id}/resolve-conflict")
async def resolve_conflict(jc_system_id: str):
    mappings = await storage.read_mappings()
    if jc_system_id not in mappings:
        raise HTTPException(404, "Device not found")
    mapping = mappings[jc_system_id]
    mapping["conflict_flag"] = False
    mapping["conflict_detail"] = None
    await storage.write_mapping(jc_system_id, mapping)
    return {"message": "Conflict cleared — next sync will re-evaluate"}


@router.post("/{jc_system_id}/force-sync")
async def force_sync(jc_system_id: str, request: Request):
    mappings = await storage.read_mappings()
    if jc_system_id not in mappings:
        raise HTTPException(404, "Device not found")

    lock: asyncio.Lock = request.app.state.sync_lock
    if lock.locked():
        raise HTTPException(409, "A full sync is in progress — try again after it finishes")

    async def _run():
        try:
            engine = await build_engine_from_config(dry_run=False)
            systems = await engine.jc.list_all_systems()
            jc_device = next((s for s in systems if s["id"] == jc_system_id), None)
            if not jc_device:
                logger.warning(f"force-sync: {jc_system_id} not found in JumpCloud")
                return
            jc_user_map = await engine.jc.build_user_map()
            si_user_map = await engine.si.build_user_map()

            run_id = await storage.next_run_id()
            run = {
                "id": run_id, "trigger": "force-single", "dry_run": False,
                "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": None, "devices_total": 1,
                "devices_created": 0, "devices_updated": 0, "devices_skipped": 0,
                "checkouts_done": 0, "conflicts_found": 0, "errors_count": 0,
            }
            await storage.write_run(run)
            current_mappings = await storage.read_mappings()
            await engine._sync_device(run, jc_device, jc_user_map, si_user_map, current_mappings)
            run["status"] = "completed"
            run["finished_at"] = datetime.now(timezone.utc).isoformat()
            await storage.write_run(run)
        except Exception:
            logger.exception(f"Force sync failed for {jc_system_id}")

    asyncio.create_task(_run())
    return {"message": f"Force sync started for {jc_system_id}"}

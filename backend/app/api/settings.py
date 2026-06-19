from fastapi import APIRouter, HTTPException
from .. import storage
from ..services.jumpcloud import JumpCloudClient
from ..services.snipeit import SnipeITClient

router = APIRouter()

MASKED = "••••••••"
SENSITIVE = {"jc_api_key", "snipeit_api_key"}
EDITABLE = {
    "jc_api_key", "snipeit_base_url", "snipeit_api_key", "snipeit_jc_field_id",
    "sync_interval_minutes", "auto_resolve_conflicts", "dry_run_mode",
    "default_snipeit_status_id", "default_snipeit_model_id", "default_snipeit_category_id",
}


@router.get("")
async def get_settings():
    cfg = await storage.read_config()
    for k in SENSITIVE:
        if cfg.get(k):
            cfg[k] = MASKED
    return cfg


@router.patch("")
async def update_settings(body: dict):
    updates = {}
    for key, value in body.items():
        if key not in EDITABLE:
            raise HTTPException(400, f"Unknown config key: {key}")
        if value == MASKED:
            continue  # client sent the mask back — don't overwrite the real value
        updates[key] = str(value)

    await storage.write_config(updates)

    if "sync_interval_minutes" in updates:
        try:
            from ..scheduler import reschedule
            reschedule(int(updates["sync_interval_minutes"]))
        except Exception:
            pass

    return {"message": "Settings saved"}


@router.post("/test-connections")
async def test_connections():
    cfg = await storage.read_config()
    results = {}

    try:
        jc = JumpCloudClient(cfg.get("jc_api_key", ""))
        results["jumpcloud"] = {"ok": await jc.ping(), "error": None}
    except Exception as e:
        results["jumpcloud"] = {"ok": False, "error": str(e)}

    try:
        si = SnipeITClient(
            cfg.get("snipeit_base_url", ""),
            cfg.get("snipeit_api_key", ""),
            int(cfg.get("snipeit_jc_field_id") or 0),
        )
        results["snipeit"] = {"ok": await si.ping(), "error": None}
    except Exception as e:
        results["snipeit"] = {"ok": False, "error": str(e)}

    return results

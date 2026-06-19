from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models.app_config import AppConfig, SENSITIVE_KEYS
from ..config import get_settings
from ..services.jumpcloud import JumpCloudClient
from ..services.snipeit import SnipeITClient

router = APIRouter()
settings = get_settings()

MASKED = "••••••••"

EDITABLE_KEYS = {
    "jc_api_key",
    "snipeit_base_url",
    "snipeit_api_key",
    "snipeit_jc_field_id",
    "sync_interval_minutes",
    "auto_resolve_conflicts",
    "dry_run_mode",
    "default_snipeit_status_id",
    "default_snipeit_model_id",
    "default_snipeit_category_id",
}


@router.get("")
async def get_settings_all(db: AsyncSession = Depends(get_db)):
    cfg = await AppConfig.get_all(db)
    # Mask sensitive values
    for key in SENSITIVE_KEYS:
        if cfg.get(key):
            cfg[key] = MASKED
    return cfg


@router.patch("")
async def update_settings(body: dict, db: AsyncSession = Depends(get_db)):
    for key, value in body.items():
        if key not in EDITABLE_KEYS:
            raise HTTPException(status_code=400, detail=f"Unknown or non-editable config key: {key}")
        # Don't overwrite the real value if the masked placeholder is sent back
        if value == MASKED:
            continue
        await AppConfig.set(db, key, str(value))

    # Reschedule sync job with new interval if it changed
    if "sync_interval_minutes" in body and body["sync_interval_minutes"] != MASKED:
        try:
            from ..scheduler import reschedule
            reschedule(int(body["sync_interval_minutes"]))
        except Exception:
            pass

    return {"message": "Settings updated"}


@router.post("/test-connections")
async def test_connections(db: AsyncSession = Depends(get_db)):
    cfg = await AppConfig.get_all(db)

    jc_key = cfg.get("jc_api_key") or settings.jc_api_key
    si_url = cfg.get("snipeit_base_url") or settings.snipeit_base_url
    si_key = cfg.get("snipeit_api_key") or settings.snipeit_api_key
    si_field = int(cfg.get("snipeit_jc_field_id") or settings.snipeit_jc_field_id or 0)

    results = {}

    try:
        jc = JumpCloudClient(jc_key)
        results["jumpcloud"] = {"ok": await jc.ping(), "error": None}
    except Exception as e:
        results["jumpcloud"] = {"ok": False, "error": str(e)}

    try:
        si = SnipeITClient(si_url, si_key, si_field)
        results["snipeit"] = {"ok": await si.ping(), "error": None}
    except Exception as e:
        results["snipeit"] = {"ok": False, "error": str(e)}

    return results

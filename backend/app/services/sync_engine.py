import asyncio
import logging
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from .jumpcloud import JumpCloudClient
from .snipeit import SnipeITClient
from ..models.device_mapping import DeviceMapping
from ..models.sync_run import SyncRun, SyncEvent
from ..models.app_config import AppConfig
from ..database import AsyncSessionLocal
from ..config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Factory ────────────────────────────────────────────────────────────────────

async def build_engine_from_db(db: AsyncSession, dry_run: bool = False) -> "SyncEngine":
    cfg = await AppConfig.get_all(db)

    jc_key = cfg.get("jc_api_key") or settings.jc_api_key
    si_url = cfg.get("snipeit_base_url") or settings.snipeit_base_url
    si_key = cfg.get("snipeit_api_key") or settings.snipeit_api_key
    si_field_id = int(cfg.get("snipeit_jc_field_id") or settings.snipeit_jc_field_id or 0)
    auto_resolve = cfg.get("auto_resolve_conflicts", "false").lower() == "true"
    default_status = int(cfg.get("default_snipeit_status_id") or 1)
    default_model = int(cfg.get("default_snipeit_model_id") or 1)

    jc = JumpCloudClient(jc_key)
    si = SnipeITClient(si_url, si_key, si_field_id)

    return SyncEngine(
        jc=jc,
        si=si,
        db=db,
        dry_run=dry_run,
        auto_resolve_conflicts=auto_resolve,
        default_status_id=default_status,
        default_model_id=default_model,
    )


async def run_sync_in_background(trigger: str, dry_run: bool) -> None:
    """Entry point for APScheduler and background task runner."""
    async with AsyncSessionLocal() as db:
        try:
            engine = await build_engine_from_db(db, dry_run=dry_run)
            await engine.run(trigger=trigger)
        except Exception:
            logger.exception("Background sync failed")


# ── Core engine ────────────────────────────────────────────────────────────────

class SyncEngine:
    def __init__(
        self,
        jc: JumpCloudClient,
        si: SnipeITClient,
        db: AsyncSession,
        dry_run: bool = False,
        auto_resolve_conflicts: bool = False,
        default_status_id: int = 1,
        default_model_id: int = 1,
    ):
        self.jc = jc
        self.si = si
        self.db = db
        self.dry_run = dry_run
        self.auto_resolve_conflicts = auto_resolve_conflicts
        self.default_status_id = default_status_id
        self.default_model_id = default_model_id

    async def run(self, trigger: str = "manual") -> SyncRun:
        run = SyncRun(trigger=trigger, dry_run=self.dry_run, status="running")
        self.db.add(run)
        await self.db.commit()
        await self.db.refresh(run)

        logger.info(f"Sync run #{run.id} started — trigger={trigger} dry_run={self.dry_run}")

        try:
            jc_devices = await self.jc.list_all_systems()
            jc_user_map = await self.jc.build_user_map()   # {user_id: user}
            si_user_map = await self.si.build_user_map()   # {email: user}

            run.devices_total = len(jc_devices)
            await self.db.commit()

            for jc_device in jc_devices:
                await self._sync_device(run, jc_device, jc_user_map, si_user_map)

            run.status = "completed"
        except Exception as e:
            logger.exception(f"Sync run #{run.id} failed")
            run.status = "failed"
            await self._log(run, None, "error", detail=str(e))
        finally:
            run.finished_at = datetime.now(timezone.utc)
            await self.db.commit()

        logger.info(
            f"Sync run #{run.id} {run.status} — "
            f"created={run.devices_created} updated={run.devices_updated} "
            f"skipped={run.devices_skipped} checkouts={run.checkouts_done} "
            f"conflicts={run.conflicts_found} errors={run.errors_count}"
        )
        return run

    # ── Per-device sync ────────────────────────────────────────────────────────

    async def _sync_device(
        self,
        run: SyncRun,
        jc_device: dict,
        jc_user_map: dict,
        si_user_map: dict,
    ) -> None:
        jc_id = jc_device["id"]
        serial = (jc_device.get("serialNumber") or "").strip() or None
        name = jc_device.get("displayName") or jc_device.get("hostname") or f"device-{jc_id[:8]}"
        os_name = (jc_device.get("os") or {}).get("name") if isinstance(jc_device.get("os"), dict) else jc_device.get("os")

        mapping = await DeviceMapping.get_by_jc_id(self.db, jc_id)
        if not mapping:
            mapping = DeviceMapping(jc_system_id=jc_id)
            self.db.add(mapping)

        # ── Find Snipe-IT asset ──────────────────────────────────────────────
        si_asset: dict | None = None

        if mapping.snipeit_asset_id:
            si_asset = await self.si.get_asset(mapping.snipeit_asset_id)
            if si_asset is None:
                logger.warning(f"Asset {mapping.snipeit_asset_id} missing in Snipe-IT — will recreate")
                mapping.snipeit_asset_id = None

        if si_asset is None and serial:
            try:
                si_asset = await self.si.find_by_serial(serial)
                if si_asset:
                    await self._log(run, mapping, "asset_matched_serial", detail=f"serial={serial}")
            except ValueError as e:
                mapping.last_sync_result = "error"
                mapping.sync_error_detail = str(e)
                await self._log(run, mapping, "error", detail=str(e))
                run.errors_count += 1
                await self.db.commit()
                return

        if si_asset is None:
            si_asset = await self.si.find_by_jc_system_id(jc_id)
            if si_asset:
                await self._log(run, mapping, "asset_matched_jc_field", detail=f"jc_id={jc_id}")

        if si_asset is None:
            # Create new asset
            tag = f"JC-{serial[-6:].upper()}" if serial else f"JC-{jc_id[:8].upper()}"
            payload = {
                "name": name,
                "asset_tag": tag,
                "serial": serial,
                "model_id": self.default_model_id,
                "status_id": self.default_status_id,
                "custom_fields": self.si.build_custom_fields_payload(jc_id),
            }
            if serial is None:
                del payload["serial"]

            if not self.dry_run:
                si_asset = await self.si.create_asset(payload)
            await self._log(
                run, mapping, "asset_created" + (" [DRY RUN]" if self.dry_run else ""),
                new_value=str(si_asset.get("id") if si_asset else "?"),
                detail=f"name={name} tag={tag}",
            )
            run.devices_created += 1
        else:
            # Check for rename
            if si_asset.get("name") != name:
                if not self.dry_run:
                    await self.si.update_asset(si_asset["id"], {"name": name})
                await self._log(
                    run, mapping, "asset_renamed" + (" [DRY RUN]" if self.dry_run else ""),
                    old_value=si_asset.get("name"), new_value=name,
                )
                run.devices_updated += 1
            else:
                run.devices_skipped += 1

            # Ensure custom field is up to date
            if not self.dry_run and si_asset.get("id") and self.si.jc_field_id:
                cf = self.si.build_custom_fields_payload(jc_id)
                current_val = None
                for field in (si_asset.get("custom_fields") or {}).values():
                    if isinstance(field, dict) and field.get("value") == jc_id:
                        current_val = jc_id
                        break
                if current_val != jc_id:
                    await self.si.update_asset(si_asset["id"], {"custom_fields": cf})

        # Update mapping with Snipe-IT asset data
        if si_asset and si_asset.get("id"):
            mapping.snipeit_asset_id = si_asset["id"]
            mapping.snipeit_asset_name = si_asset.get("name")
            mapping.snipeit_asset_tag = si_asset.get("asset_tag")

        mapping.jc_serial_number = serial
        mapping.jc_display_name = name
        mapping.jc_os = os_name

        # ── Checkout phase ────────────────────────────────────────────────────
        if si_asset and si_asset.get("id"):
            try:
                bound_users = await self.jc.get_system_users(jc_id)
                await self._handle_checkout(run, mapping, si_asset, bound_users, jc_user_map, si_user_map)
            except Exception as e:
                logger.warning(f"Checkout phase failed for {jc_id}: {e}")
                await self._log(run, mapping, "error", detail=f"checkout phase: {e}")
                run.errors_count += 1

        mapping.last_synced_at = datetime.now(timezone.utc)
        mapping.last_sync_result = "dry_run" if self.dry_run else "ok"
        mapping.sync_error_detail = None
        await self.db.commit()

    async def _handle_checkout(
        self,
        run: SyncRun,
        mapping: DeviceMapping,
        si_asset: dict,
        bound_users: list[dict],
        jc_user_map: dict,
        si_user_map: dict,
    ) -> None:
        if not bound_users:
            return

        jc_user = jc_user_map.get(bound_users[0]["id"])
        if not jc_user:
            await self._log(
                run, mapping, "user_not_found",
                detail=f"JC user id={bound_users[0]['id']} not in user map",
            )
            return

        email = (jc_user.get("email") or "").strip().lower()
        if not email:
            await self._log(run, mapping, "user_not_found", detail="JC user has no email")
            return

        si_user = si_user_map.get(email)
        if not si_user:
            await self._log(
                run, mapping, "user_not_found",
                detail=f"Email '{email}' not found in Snipe-IT (LDAP sync may not have run)",
            )
            return

        mapping.jc_user_id = jc_user["id"]
        mapping.jc_user_email = email
        mapping.jc_user_display = f"{jc_user.get('firstname', '')} {jc_user.get('lastname', '')}".strip()
        mapping.snipeit_user_id = si_user["id"]
        mapping.snipeit_user_email = email

        assigned = si_asset.get("assigned_to")

        if not assigned:
            if not self.dry_run:
                await self.si.checkout(si_asset["id"], si_user["id"])
            await self._log(
                run, mapping, "checkout_done" + (" [DRY RUN]" if self.dry_run else ""),
                new_value=email,
            )
            run.checkouts_done += 1

        elif assigned.get("type") == "user" and assigned.get("id") == si_user["id"]:
            pass  # Already correct — idempotent no-op

        else:
            old_desc = f"type={assigned.get('type')} id={assigned.get('id')} name={assigned.get('name')}"
            if self.auto_resolve_conflicts:
                if not self.dry_run:
                    await self.si.checkin(si_asset["id"], note="Auto-resolved conflict by sync portal")
                    await self.si.checkout(si_asset["id"], si_user["id"])
                await self._log(
                    run, mapping, "conflict_auto_resolved" + (" [DRY RUN]" if self.dry_run else ""),
                    old_value=old_desc, new_value=email,
                )
                mapping.conflict_flag = False
                mapping.conflict_detail = None
            else:
                mapping.conflict_flag = True
                mapping.conflict_detail = (
                    f"Asset {si_asset['id']} assigned to [{old_desc}] "
                    f"but JumpCloud says it should be '{email}'"
                )
                await self._log(
                    run, mapping, "conflict_flagged",
                    old_value=old_desc, new_value=email,
                    detail=mapping.conflict_detail,
                )
                run.conflicts_found += 1

    async def _log(
        self,
        run: SyncRun,
        mapping: DeviceMapping | None,
        event_type: str,
        old_value: str | None = None,
        new_value: str | None = None,
        detail: str | None = None,
    ) -> None:
        event = SyncEvent(
            sync_run_id=run.id,
            device_map_id=mapping.id if mapping and mapping.id else None,
            jc_system_id=mapping.jc_system_id if mapping else None,
            event_type=event_type,
            old_value=old_value,
            new_value=new_value,
            detail=detail,
            dry_run=self.dry_run,
        )
        self.db.add(event)
        logger.info(
            f"[{event_type}] {mapping.jc_system_id if mapping else 'N/A'} "
            f"| {old_value or ''} → {new_value or ''} {detail or ''}"
        )

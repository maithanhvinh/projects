import logging
from datetime import datetime, timezone

from .jumpcloud import JumpCloudClient
from .snipeit import SnipeITClient
from .. import storage

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Factory ────────────────────────────────────────────────────────────────────

async def build_engine_from_config(dry_run: bool = False) -> "SyncEngine":
    cfg = await storage.read_config()
    return SyncEngine(
        jc=JumpCloudClient(cfg.get("jc_api_key", "")),
        si=SnipeITClient(
            cfg.get("snipeit_base_url", ""),
            cfg.get("snipeit_api_key", ""),
            int(cfg.get("snipeit_jc_field_id") or 0),
        ),
        dry_run=dry_run,
        auto_resolve_conflicts=cfg.get("auto_resolve_conflicts", "false") == "true",
        default_status_id=int(cfg.get("default_snipeit_status_id") or 1),
        default_model_id=int(cfg.get("default_snipeit_model_id") or 1),
    )


async def run_sync_in_background(trigger: str, dry_run: bool) -> None:
    try:
        engine = await build_engine_from_config(dry_run=dry_run)
        await engine.run(trigger=trigger)
    except Exception:
        logger.exception("Background sync failed")


# ── Engine ─────────────────────────────────────────────────────────────────────

class SyncEngine:
    def __init__(
        self,
        jc: JumpCloudClient,
        si: SnipeITClient,
        dry_run: bool = False,
        auto_resolve_conflicts: bool = False,
        default_status_id: int = 1,
        default_model_id: int = 1,
    ):
        self.jc = jc
        self.si = si
        self.dry_run = dry_run
        self.auto_resolve_conflicts = auto_resolve_conflicts
        self.default_status_id = default_status_id
        self.default_model_id = default_model_id

    async def run(self, trigger: str = "manual") -> dict:
        run_id = await storage.next_run_id()
        run = {
            "id": run_id,
            "trigger": trigger,
            "dry_run": self.dry_run,
            "status": "running",
            "started_at": _now(),
            "finished_at": None,
            "devices_total": 0,
            "devices_created": 0,
            "devices_updated": 0,
            "devices_skipped": 0,
            "checkouts_done": 0,
            "conflicts_found": 0,
            "errors_count": 0,
        }
        await storage.write_run(run)
        logger.info(f"Sync #{run_id} started — trigger={trigger} dry_run={self.dry_run}")

        try:
            jc_devices = await self.jc.list_all_systems()
            jc_user_map = await self.jc.build_user_map()
            si_user_map = await self.si.build_user_map()

            run["devices_total"] = len(jc_devices)
            await storage.write_run(run)

            mappings = await storage.read_mappings()  # load once; _sync_device updates in-place
            for jc_device in jc_devices:
                try:
                    await self._sync_device(run, jc_device, jc_user_map, si_user_map, mappings)
                except Exception as e:
                    jc_id = jc_device.get("id") or jc_device.get("_id") or "unknown"
                    logger.warning(f"Skipping device {jc_id}: {e}")
                    await self._log(run, jc_id, "error", detail=f"device skipped: {e}")
                    run["errors_count"] += 1

            run["status"] = "completed"
        except Exception as e:
            logger.exception(f"Sync #{run_id} failed at top level")
            run["status"] = "failed"
            await self._log(run, None, "error", detail=str(e))
            run["errors_count"] += 1
        finally:
            run["finished_at"] = _now()
            await storage.write_run(run)

        logger.info(
            f"Sync #{run_id} {run['status']} — "
            f"created={run['devices_created']} updated={run['devices_updated']} "
            f"checkouts={run['checkouts_done']} conflicts={run['conflicts_found']} "
            f"errors={run['errors_count']}"
        )
        return run

    # ── Per-device ─────────────────────────────────────────────────────────────

    async def _sync_device(
        self,
        run: dict,
        jc_device: dict,
        jc_user_map: dict,
        si_user_map: dict,
        mappings: dict,
    ) -> None:
        jc_id = jc_device.get("id") or jc_device.get("_id") or ""
        if not jc_id:
            raise ValueError("Device has no id field")
        serial = (jc_device.get("serialNumber") or "").strip() or None
        name = (
            jc_device.get("displayName")
            or jc_device.get("hostname")
            or f"device-{jc_id[:8]}"
        )
        os_val = (
            jc_device.get("os", {}).get("name")
            if isinstance(jc_device.get("os"), dict)
            else jc_device.get("os")
        )

        mapping: dict = mappings.get(jc_id, {"jc_system_id": jc_id, "created_at": _now()})

        # ── Find Snipe-IT asset ────────────────────────────────────────────────
        si_asset: dict | None = None

        if mapping.get("snipeit_asset_id"):
            si_asset = await self.si.get_asset(mapping["snipeit_asset_id"])
            if si_asset is None:
                logger.warning(f"Asset {mapping['snipeit_asset_id']} gone from Snipe-IT — will recreate")
                mapping["snipeit_asset_id"] = None

        if si_asset is None and serial:
            try:
                si_asset = await self.si.find_by_serial(serial)
                if si_asset:
                    await self._log(run, jc_id, "asset_matched_serial", detail=f"serial={serial}")
            except ValueError as e:
                mapping.update(last_sync_result="error", sync_error_detail=str(e))
                await self._log(run, jc_id, "error", detail=str(e))
                run["errors_count"] += 1
                await storage.write_mapping(jc_id, mapping)
                mappings[jc_id] = mapping
                return

        if si_asset is None:
            si_asset = await self.si.find_by_jc_system_id(jc_id)
            if si_asset:
                await self._log(run, jc_id, "asset_matched_jc_field")

        if si_asset is None:
            # Create new asset
            tag = f"JC-{serial[-6:].upper()}" if serial else f"JC-{jc_id[:8].upper()}"
            payload: dict = {
                "name": name,
                "asset_tag": tag,
                "model_id": self.default_model_id,
                "status_id": self.default_status_id,
                "custom_fields": self.si.build_custom_fields_payload(jc_id),
            }
            if serial:
                payload["serial"] = serial

            if not self.dry_run:
                si_asset = await self.si.create_asset(payload)

            await self._log(
                run, jc_id,
                "asset_created" + (" [DRY RUN]" if self.dry_run else ""),
                new_value=str(si_asset.get("id") if si_asset else "?"),
                detail=f"name={name} tag={tag}",
            )
            run["devices_created"] += 1
        else:
            if si_asset.get("name") != name:
                if not self.dry_run:
                    await self.si.update_asset(si_asset["id"], {"name": name})
                await self._log(
                    run, jc_id,
                    "asset_renamed" + (" [DRY RUN]" if self.dry_run else ""),
                    old_value=si_asset.get("name"), new_value=name,
                )
                run["devices_updated"] += 1
            else:
                run["devices_skipped"] += 1

            # Keep JC system ID custom field up to date
            if not self.dry_run and si_asset.get("id") and self.si.jc_field_id:
                await self.si.update_asset(
                    si_asset["id"],
                    {"custom_fields": self.si.build_custom_fields_payload(jc_id)},
                )

        if si_asset and si_asset.get("id"):
            mapping["snipeit_asset_id"] = si_asset["id"]
            mapping["snipeit_asset_name"] = si_asset.get("name")
            mapping["snipeit_asset_tag"] = si_asset.get("asset_tag")

        mapping.update(jc_serial_number=serial, jc_display_name=name, jc_os=os_val)

        # ── Checkout ───────────────────────────────────────────────────────────
        if si_asset and si_asset.get("id"):
            try:
                bound_users = await self.jc.get_system_users(jc_id)
                await self._handle_checkout(run, mapping, si_asset, bound_users, jc_user_map, si_user_map)
            except Exception as e:
                logger.warning(f"Checkout error for {jc_id}: {e}")
                await self._log(run, jc_id, "error", detail=f"checkout: {e}")
                run["errors_count"] += 1

        mapping["last_synced_at"] = _now()
        mapping["last_sync_result"] = "dry_run" if self.dry_run else "ok"
        mapping.pop("sync_error_detail", None)

        await storage.write_mapping(jc_id, mapping)
        mappings[jc_id] = mapping

    async def _handle_checkout(
        self,
        run: dict,
        mapping: dict,
        si_asset: dict,
        bound_users: list,
        jc_user_map: dict,
        si_user_map: dict,
    ) -> None:
        if not bound_users:
            return

        jc_user = jc_user_map.get(bound_users[0]["id"])
        if not jc_user:
            await self._log(run, mapping["jc_system_id"], "user_not_found",
                            detail=f"JC user id={bound_users[0]['id']} not in user map")
            return

        email = (jc_user.get("email") or "").strip().lower()
        if not email:
            return

        si_user = si_user_map.get(email)
        if not si_user:
            await self._log(run, mapping["jc_system_id"], "user_not_found",
                            detail=f"'{email}' not in Snipe-IT — LDAP sync may not have run yet")
            return

        mapping.update(
            jc_user_id=jc_user["id"],
            jc_user_email=email,
            jc_user_display=f"{jc_user.get('firstname','')} {jc_user.get('lastname','')}".strip(),
            snipeit_user_id=si_user["id"],
            snipeit_user_email=email,
        )

        assigned = si_asset.get("assigned_to")

        if not assigned:
            if not self.dry_run:
                await self.si.checkout(si_asset["id"], si_user["id"])
            await self._log(
                run, mapping["jc_system_id"],
                "checkout_done" + (" [DRY RUN]" if self.dry_run else ""),
                new_value=email,
            )
            run["checkouts_done"] += 1

        elif assigned.get("type") == "user" and assigned.get("id") == si_user["id"]:
            pass  # Already correct — idempotent no-op

        else:
            old = f"type={assigned.get('type')} id={assigned.get('id')} name={assigned.get('name')}"
            if self.auto_resolve_conflicts:
                if not self.dry_run:
                    await self.si.checkin(si_asset["id"], note="Auto-resolved by sync portal")
                    await self.si.checkout(si_asset["id"], si_user["id"])
                await self._log(
                    run, mapping["jc_system_id"],
                    "conflict_auto_resolved" + (" [DRY RUN]" if self.dry_run else ""),
                    old_value=old, new_value=email,
                )
                mapping["conflict_flag"] = False
                mapping["conflict_detail"] = None
            else:
                mapping["conflict_flag"] = True
                mapping["conflict_detail"] = (
                    f"Asset {si_asset['id']} assigned to [{old}] but JC says '{email}'"
                )
                await self._log(run, mapping["jc_system_id"], "conflict_flagged",
                                old_value=old, new_value=email,
                                detail=mapping["conflict_detail"])
                run["conflicts_found"] += 1

    async def _log(
        self,
        run: dict,
        jc_id: str | None,
        event_type: str,
        old_value: str | None = None,
        new_value: str | None = None,
        detail: str | None = None,
    ) -> None:
        await storage.append_event({
            "run_id": run["id"],
            "jc_system_id": jc_id,
            "event_type": event_type,
            "old_value": old_value,
            "new_value": new_value,
            "detail": detail,
            "dry_run": self.dry_run,
            "created_at": _now(),
        })
        logger.info(f"[{event_type}] {jc_id} | {old_value or ''} → {new_value or ''} {detail or ''}")

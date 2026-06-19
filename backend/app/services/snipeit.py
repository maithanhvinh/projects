import asyncio
import logging
from typing import Optional
import httpx

logger = logging.getLogger(__name__)

WRITE_DELAY = 0.6  # seconds between write calls to stay under Snipe-IT rate limits


class SnipeITClient:
    def __init__(self, base_url: str, api_key: str, jc_field_id: int):
        if not base_url:
            raise ValueError("Snipe-IT base URL is not configured")
        if not api_key:
            raise ValueError("Snipe-IT API key is not configured")
        self.base = base_url.rstrip("/") + "/api/v1"
        self.jc_field_id = jc_field_id
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _request(self, method: str, path: str, **kwargs) -> dict:
        url = f"{self.base}{path}"
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=30) as client:
                    r = await client.request(method, url, headers=self._headers, **kwargs)
                if r.status_code == 429:
                    wait = 2 ** (attempt + 1)
                    logger.warning(f"Rate limited by Snipe-IT, waiting {wait}s")
                    await asyncio.sleep(wait)
                    continue
                r.raise_for_status()
                return r.json()
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise
                last_exc = e
                await asyncio.sleep(2 ** attempt)
            except httpx.RequestError as e:
                last_exc = e
                await asyncio.sleep(2 ** attempt)
        raise RuntimeError(f"Snipe-IT request failed after 3 attempts: {method} {path}") from last_exc

    # ── Asset lookups ──────────────────────────────────────────────────────────

    async def find_by_serial(self, serial: str) -> Optional[dict]:
        """Find asset by serial number. Raises ValueError if ambiguous."""
        data = await self._request("GET", "/hardware", params={"serial": serial, "limit": 5})
        rows = data.get("rows", [])
        if len(rows) > 1:
            raise ValueError(f"Ambiguous serial match: '{serial}' returned {len(rows)} assets")
        return rows[0] if rows else None

    async def find_by_jc_system_id(self, jc_id: str) -> Optional[dict]:
        """Search using the JumpCloud System ID custom field value."""
        if not self.jc_field_id:
            return None
        data = await self._request("GET", "/hardware", params={"search": jc_id, "limit": 20})
        field_key = f"_snipeit_jc_system_id_{self.jc_field_id}"
        for asset in data.get("rows", []):
            cf = asset.get("custom_fields", {})
            for field in cf.values():
                if isinstance(field, dict) and field.get("value") == jc_id:
                    return asset
            # Also check by DB column key directly
            if asset.get(field_key) == jc_id:
                return asset
        return None

    async def get_asset(self, asset_id: int) -> Optional[dict]:
        try:
            return await self._request("GET", f"/hardware/{asset_id}")
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            raise

    # ── Asset writes ───────────────────────────────────────────────────────────

    async def create_asset(self, payload: dict) -> dict:
        await asyncio.sleep(WRITE_DELAY)
        data = await self._request("POST", "/hardware", json=payload)
        logger.info(f"Snipe-IT: created asset id={data.get('payload', {}).get('id')} name={payload.get('name')}")
        return data.get("payload", data)

    async def update_asset(self, asset_id: int, payload: dict) -> dict:
        await asyncio.sleep(WRITE_DELAY)
        data = await self._request("PATCH", f"/hardware/{asset_id}", json=payload)
        return data.get("payload", data)

    async def checkout(self, asset_id: int, user_id: int, note: str = "") -> dict:
        await asyncio.sleep(WRITE_DELAY)
        return await self._request("POST", f"/hardware/{asset_id}/checkout", json={
            "checkout_to_type": "user",
            "assigned_user": user_id,
            "note": note or "Auto-synced from JumpCloud",
        })

    async def checkin(self, asset_id: int, note: str = "") -> dict:
        await asyncio.sleep(WRITE_DELAY)
        return await self._request("POST", f"/hardware/{asset_id}/checkin", json={
            "note": note or "Checked in by JC sync portal",
        })

    # ── User lookups ───────────────────────────────────────────────────────────

    async def build_user_map(self) -> dict[str, dict]:
        """Returns {email_lower: user_dict} for all Snipe-IT users."""
        users: dict[str, dict] = {}
        offset, limit = 0, 500
        while True:
            data = await self._request("GET", "/users", params={"limit": limit, "offset": offset})
            batch = data.get("rows", [])
            for u in batch:
                if u.get("email"):
                    users[u["email"].strip().lower()] = u
            if len(batch) < limit:
                break
            offset += limit
        logger.info(f"Snipe-IT: fetched {len(users)} users total")
        return users

    # ── Helpers ────────────────────────────────────────────────────────────────

    def build_custom_fields_payload(self, jc_system_id: str) -> dict:
        """Build custom_fields dict for create/update calls."""
        if not self.jc_field_id:
            return {}
        return {f"_snipeit_jc_system_id_{self.jc_field_id}": jc_system_id}

    async def ping(self) -> bool:
        try:
            await self._request("GET", "/hardware", params={"limit": 1})
            return True
        except Exception:
            return False

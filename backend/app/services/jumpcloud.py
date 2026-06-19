import logging
import httpx

logger = logging.getLogger(__name__)

BASE_V1 = "https://console.jumpcloud.com/api"
BASE_V2 = "https://console.jumpcloud.com/api/v2"


class JumpCloudClient:
    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("JumpCloud API key is not configured")
        self._headers = {
            "x-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _get(self, url: str, params: dict | None = None) -> dict | list:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(url, headers=self._headers, params=params)
            r.raise_for_status()
            return r.json()

    async def list_all_systems(self) -> list[dict]:
        """Paginate through all JumpCloud systems."""
        systems, skip, limit = [], 0, 100
        fields = (
            "id,displayName,hostname,serialNumber,os,active,agentVersion,"
            "arch,created,lastContact,organization"
        )
        while True:
            data = await self._get(
                f"{BASE_V2}/systems",
                params={"limit": limit, "skip": skip, "fields": fields},
            )
            batch = data if isinstance(data, list) else data.get("results", [])
            systems.extend(batch)
            logger.debug(f"Fetched {len(batch)} systems (skip={skip})")
            if len(batch) < limit:
                break
            skip += limit
        logger.info(f"JumpCloud: fetched {len(systems)} systems total")
        return systems

    async def get_system_users(self, system_id: str) -> list[dict]:
        """Get users bound to a system via JC associations."""
        data = await self._get(f"{BASE_V2}/systems/{system_id}/users")
        return data if isinstance(data, list) else data.get("results", [])

    async def build_user_map(self) -> dict[str, dict]:
        """Returns {user_id: user_dict} for all JumpCloud users."""
        users: dict[str, dict] = {}
        skip, limit = 0, 100
        while True:
            data = await self._get(
                f"{BASE_V1}/systemusers",
                params={
                    "limit": limit,
                    "skip": skip,
                    "fields": "id,email,username,firstname,lastname",
                },
            )
            batch = data.get("results", [])
            for u in batch:
                users[u["id"]] = u
            if len(batch) < limit:
                break
            skip += limit
        logger.info(f"JumpCloud: fetched {len(users)} users total")
        return users

    async def ping(self) -> bool:
        """Quick connectivity check."""
        try:
            data = await self._get(f"{BASE_V2}/systems", params={"limit": 1})
            return True
        except Exception:
            return False

from sqlalchemy import Column, String, Boolean, DateTime, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from ..database import Base

DEFAULTS = {
    "sync_interval_minutes": "60",
    "auto_resolve_conflicts": "false",
    "dry_run_mode": "false",
    "default_snipeit_status_id": "1",
    "default_snipeit_model_id": "1",
    "default_snipeit_category_id": "1",
    # API credentials (initially blank — set via Settings UI)
    "jc_api_key": "",
    "snipeit_base_url": "",
    "snipeit_api_key": "",
    "snipeit_jc_field_id": "0",
}

SENSITIVE_KEYS = {"jc_api_key", "snipeit_api_key"}


class AppConfig(Base):
    __tablename__ = "app_config"

    key = Column(String, primary_key=True)
    value = Column(String, default="")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @classmethod
    async def get_all(cls, db: AsyncSession) -> dict[str, str]:
        result = await db.execute(select(cls))
        rows = result.scalars().all()
        return {row.key: (row.value or "") for row in rows}

    @classmethod
    async def get(cls, db: AsyncSession, key: str, default: str = "") -> str:
        result = await db.execute(select(cls).where(cls.key == key))
        row = result.scalar_one_or_none()
        return row.value if row and row.value is not None else default

    @classmethod
    async def set(cls, db: AsyncSession, key: str, value: str) -> None:
        result = await db.execute(select(cls).where(cls.key == key))
        row = result.scalar_one_or_none()
        if row:
            row.value = value
        else:
            db.add(cls(key=key, value=value))
        await db.commit()

    @classmethod
    async def seed_defaults(cls, db: AsyncSession) -> None:
        existing = await cls.get_all(db)
        for key, value in DEFAULTS.items():
            if key not in existing:
                db.add(cls(key=key, value=value))
        await db.commit()

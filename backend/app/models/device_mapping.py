from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from ..database import Base


class DeviceMapping(Base):
    __tablename__ = "device_mapping"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # JumpCloud identifiers
    jc_system_id = Column(String, unique=True, nullable=False, index=True)
    jc_serial_number = Column(String, index=True)
    jc_display_name = Column(String)
    jc_os = Column(String)
    jc_model = Column(String)
    jc_manufacturer = Column(String)
    jc_hardware_uuid = Column(String)

    # JumpCloud assigned user (current)
    jc_user_id = Column(String)
    jc_user_email = Column(String)
    jc_user_display = Column(String)

    # Snipe-IT identifiers
    snipeit_asset_id = Column(Integer)
    snipeit_asset_tag = Column(String)
    snipeit_asset_name = Column(String)

    # Snipe-IT checked-out user (current)
    snipeit_user_id = Column(Integer)
    snipeit_user_email = Column(String)

    # Sync metadata
    last_synced_at = Column(DateTime(timezone=True))
    last_sync_result = Column(String)  # 'ok' | 'error' | 'conflict' | 'dry_run'
    sync_error_detail = Column(Text)
    conflict_flag = Column(Boolean, default=False, index=True)
    conflict_detail = Column(Text)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @classmethod
    async def get_by_jc_id(cls, db: AsyncSession, jc_id: str) -> "DeviceMapping | None":
        result = await db.execute(select(cls).where(cls.jc_system_id == jc_id))
        return result.scalar_one_or_none()

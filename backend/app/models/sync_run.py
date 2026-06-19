from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, JSON, ForeignKey, func
from ..database import Base


class SyncRun(Base):
    __tablename__ = "sync_run"

    id = Column(Integer, primary_key=True, autoincrement=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True))
    trigger = Column(String)  # 'scheduled' | 'manual' | 'startup'
    dry_run = Column(Boolean, default=False)
    status = Column(String)  # 'running' | 'completed' | 'failed'
    devices_total = Column(Integer, default=0)
    devices_created = Column(Integer, default=0)
    devices_updated = Column(Integer, default=0)
    devices_skipped = Column(Integer, default=0)
    checkouts_done = Column(Integer, default=0)
    conflicts_found = Column(Integer, default=0)
    errors_count = Column(Integer, default=0)
    summary = Column(JSON)


class SyncEvent(Base):
    __tablename__ = "sync_event"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sync_run_id = Column(Integer, ForeignKey("sync_run.id", ondelete="CASCADE"), index=True)
    device_map_id = Column(Integer, ForeignKey("device_mapping.id"), nullable=True)
    jc_system_id = Column(String, index=True)
    event_type = Column(String, index=True)
    old_value = Column(Text)
    new_value = Column(Text)
    detail = Column(Text)
    api_request = Column(JSON)
    api_response = Column(JSON)
    dry_run = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

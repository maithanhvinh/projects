import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, update

from .database import AsyncSessionLocal
from .models.app_config import AppConfig
from .models.sync_run import SyncRun
from .scheduler import start_scheduler
from .api import sync, devices, logs
from .api import settings as settings_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Seed default config
    async with AsyncSessionLocal() as db:
        await AppConfig.seed_defaults(db)

        # Mark any stale "running" syncs as failed (from a previous crash)
        await db.execute(
            update(SyncRun)
            .where(SyncRun.status == "running")
            .values(status="failed", finished_at=datetime.now(timezone.utc))
        )
        await db.commit()

        interval = int(await AppConfig.get(db, "sync_interval_minutes", "60"))

    # Start background sync scheduler
    scheduler = start_scheduler(interval_minutes=interval)

    # Shared lock to prevent concurrent syncs
    app.state.sync_lock = asyncio.Lock()

    logger.info("JC-Snipe portal ready")
    yield

    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")


app = FastAPI(
    title="JumpCloud ↔ Snipe-IT Sync Portal",
    description="Synchronises JumpCloud devices with Snipe-IT assets",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(sync.router,            prefix="/api/sync",     tags=["sync"])
app.include_router(devices.router,         prefix="/api/devices",  tags=["devices"])
app.include_router(logs.router,            prefix="/api/logs",     tags=["logs"])
app.include_router(settings_router.router, prefix="/api/settings", tags=["settings"])


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "jc-snipeit-portal"}

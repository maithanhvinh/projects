import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import storage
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
    cfg = await storage.read_config()
    interval = int(cfg.get("sync_interval_minutes") or 60)
    scheduler = start_scheduler(interval_minutes=interval)
    app.state.sync_lock = asyncio.Lock()
    logger.info(f"JC-Snipe portal ready — data: {storage.DATA_DIR.resolve()}")
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(
    title="JumpCloud ↔ Snipe-IT Sync Portal",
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
    return {"status": "ok"}

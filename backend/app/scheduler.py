import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from .services.sync_engine import run_sync_in_background

logger = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None
JOB_ID = "scheduled_sync"


def start_scheduler(interval_minutes: int = 60) -> AsyncIOScheduler:
    global _scheduler
    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(
        _run_scheduled_sync,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id=JOB_ID,
        replace_existing=True,
        misfire_grace_time=60,
    )
    _scheduler.start()
    logger.info(f"Scheduler started — sync every {interval_minutes} minutes")
    return _scheduler


def reschedule(interval_minutes: int) -> None:
    if _scheduler and _scheduler.get_job(JOB_ID):
        _scheduler.reschedule_job(
            JOB_ID,
            trigger=IntervalTrigger(minutes=interval_minutes),
        )
        logger.info(f"Sync rescheduled to every {interval_minutes} minutes")


async def _run_scheduled_sync() -> None:
    logger.info("Scheduled sync starting")
    await run_sync_in_background(trigger="scheduled", dry_run=False)

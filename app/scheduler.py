"""APScheduler host for the optional historical-data and forecast jobs.

There is no live price refresh any more. The scheduler runs only when FORECAST_JOBS_ENABLED=true:
  * daily:   collect newly published historical days, rebuild the ML datasets, publish forecasts
  * monthly: also re-run the walk-forward test and retrain before publishing
See app/forecast_jobs.py for the steps.
"""
from __future__ import annotations

import logging

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    APSCHEDULER_AVAILABLE = True
except ImportError:  # dashboard can still run when optional scheduled jobs are not installed
    BackgroundScheduler = None
    CronTrigger = None
    APSCHEDULER_AVAILABLE = False

from .config import settings

logger = logging.getLogger(__name__)

class _NoopScheduler:
    """Health-compatible fallback; scheduled forecast jobs require APScheduler."""
    running = False
    def start(self): self.running = True
    def shutdown(self, wait=False): self.running = False
    def add_job(self, *args, **kwargs):
        raise RuntimeError("APScheduler is required when FORECAST_JOBS_ENABLED=true")


scheduler = BackgroundScheduler(timezone="UTC") if APSCHEDULER_AVAILABLE else _NoopScheduler()


def start_scheduler() -> None:
    if scheduler.running:
        return
    if settings.forecast_jobs_enabled:
        if not APSCHEDULER_AVAILABLE:
            logger.error("FORECAST_JOBS_ENABLED is true but APScheduler is not installed; scheduled jobs are disabled")
            return
        from .forecast_jobs import daily_job, monthly_job
        scheduler.add_job(daily_job, CronTrigger(hour=settings.forecast_publish_hour_utc, minute=0),
                          id="forecast_daily", replace_existing=True, max_instances=1, coalesce=True,
                          misfire_grace_time=3600)
        scheduler.add_job(monthly_job, CronTrigger(day=settings.forecast_retrain_day,
                                                   hour=settings.forecast_publish_hour_utc, minute=30),
                          id="forecast_monthly", replace_existing=True, max_instances=1, coalesce=True,
                          misfire_grace_time=6 * 3600)
        logger.info("Forecast jobs scheduled: daily %02d:00 UTC, retrain on day %s", settings.forecast_publish_hour_utc,
                    settings.forecast_retrain_day)
    scheduler.start()
    logger.info("Scheduler started (forecast jobs %s)", "enabled" if settings.forecast_jobs_enabled else "disabled")
    if not APSCHEDULER_AVAILABLE:
        logger.warning("APScheduler is not installed; dashboard works, but scheduled forecast jobs are unavailable")


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)

"""Scheduled forecast pipeline: keeps forecasts_publish.csv fresh and retrains the model monthly.

Each step is the same CLI command you would type by hand, run one after another in a child process so a long
walk-forward run cannot block the web server. The first failing step stops the run and nothing later is
executed, so a failed retrain never publishes forecasts from a half-updated model.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .config import BASE_DIR
from .services import forecast_view

logger = logging.getLogger(__name__)

STATUS_FILE = "forecast_job_status.json"
COLLECT = ("collect", "scripts.historical_data", ["collect"])          # incremental: days already stored are skipped
PREPARE = ("prepare-ml", "scripts.historical_data", ["prepare-ml"])
WALKFORWARD = ("walkforward", "scripts.forecast", ["walkforward"])
TRAIN = ("train-final", "scripts.forecast", ["train-final"])
PUBLISH = ("publish", "scripts.forecast", ["predict", "--publish"])

DAILY = [COLLECT, PREPARE, PUBLISH]                          # new data -> new forecasts from the saved model
MONTHLY = [COLLECT, PREPARE, WALKFORWARD, TRAIN, PUBLISH]    # retrain, re-test every crop, then publish

_lock = threading.Lock()


def _run_cli(module: str, args: list[str], timeout: int) -> tuple[int, str]:
    p = subprocess.run([sys.executable, "-m", module, *args], cwd=BASE_DIR, capture_output=True, text=True,
                       timeout=timeout)
    return p.returncode, (p.stdout + p.stderr)


def run_pipeline(name: str, steps=DAILY, *, runner: Callable[[str, list[str], int], tuple[int, str]] | None = None,
                 ml_dir: Path | None = None, timeout: int = 4 * 3600) -> dict | None:
    """Run the steps in order. Returns the status dict, or None if another pipeline run is in progress."""
    if not _lock.acquire(blocking=False):
        logger.info("Forecast job %s skipped (another run is in progress)", name)
        return None
    runner = runner or _run_cli
    status = {"job": name, "started_at": datetime.now(timezone.utc).isoformat(), "finished_at": None,
              "status": "running", "failed_step": None, "steps": []}
    try:
        for step, module, args in steps:
            try:
                code, out = runner(module, args, timeout)
            except Exception as exc:  # noqa: BLE001 - timeout, missing interpreter, ...
                code, out = 1, f"{type(exc).__name__}: {exc}"
            status["steps"].append({"name": step, "returncode": code, "tail": out.strip()[-600:]})
            if code != 0:
                status["status"], status["failed_step"] = "failed", step
                break
        else:
            status["status"] = "success"
    finally:
        status["finished_at"] = datetime.now(timezone.utc).isoformat()
        try:
            path = Path(ml_dir or forecast_view.ML_DIR) / STATUS_FILE
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(status, indent=2), encoding="utf-8")
        except OSError:
            logger.exception("Could not write %s", STATUS_FILE)
        _lock.release()
    if status["status"] == "failed":
        logger.error("Forecast job %s failed at step %s: %s", name, status["failed_step"],
                     status["steps"][-1]["tail"][-300:])
    else:
        logger.info("Forecast job %s finished", name)
    return status


def daily_job() -> None:
    run_pipeline("daily", DAILY)


def monthly_job() -> None:
    run_pipeline("monthly", MONTHLY)

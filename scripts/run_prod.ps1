# Production-style server (no reload). Run from the project root:  .\scripts\run_prod.ps1
# IMPORTANT: keep a SINGLE worker. The optional forecast jobs (FORECAST_JOBS_ENABLED) run in an in-process
# APScheduler, so multiple workers would each run their own copy of the daily/monthly jobs.
$ErrorActionPreference = "Stop"
. .\venv\Scripts\Activate.ps1
$env:APP_ENV = "production"
$env:DOCS_ENABLED = "false"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers --log-level info

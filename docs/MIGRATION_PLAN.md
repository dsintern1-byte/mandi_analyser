# MandiLens: live-price removal, migration plan (Part 1)

Goal: turn MandiLens into a **historical commodity price prediction and market intelligence platform**.
Part 1 (this document) removes only the live-price functionality. The dashboard is not redesigned yet.

## 1. What the inspection found

| Finding | Consequence |
|---|---|
| The uploaded zip contains **no `data/historical/` folder** and **no trained model files**. Only `data/mandi_prices.csv` (55 rows, 2026-11-26) exists. `.gitignore` excludes `data/historical/`, so the six per-commodity CSV sets and `ml/` models never reached the zip. | Nothing was deleted or altered. They live on your machine, so keep that folder when you apply this change. Nothing here fabricates data to fill the gap. |
| The current dashboard (`queries.py`, `/api/kpis`, `/api/trends`, MSP, districts, weekly PDF) reads **MySQL** (`mandi_prices`, `msp_rates`). That table was filled by the live refresh. | The SQL layer is **shared**, not live-only. It stays until the dashboard is moved onto the CSVs (Part 2). Until then the dashboard shows whatever is already in MySQL (`scripts/import_csv.py` can still load a CSV into it). |
| The one APScheduler instance hosts two kinds of jobs: the 3-hourly live refresh **and** the optional historical collect, prepare-ml and forecast jobs (`forecast_jobs.py`). | Remove only the refresh job. The scheduler, APScheduler and `forecast_jobs.py` stay. |
| `app/historical/forecast.py` imports `app/services/msp.py` (MSP features). `msp.py` imports SQLAlchemy and `models.MspRate`. | `msp.py`, SQLAlchemy and `MspRate` are protected shared components. |
| The historical collector has its own HTTP client (`historical/client.py`) and does not use `app/sources/`. | The live source layer can be removed without touching historical collection. |
| Every package in `requirements.txt` is still used by something that stays. | **No dependency is removed.** |
| The React app (`frontend/src/App.jsx`) is the only wired frontend. `frontend/js/*` and `frontend/src/components/*` are not referenced by `index.html` or `App.jsx`. | They are orphaned, not live code. Left untouched and flagged for Part 2. |

## 2. Live-only functionality identified

* **Live fetching:** `app/sources/*` (data.gov.in current feed, variety feed, dharun mirror, e-NAM verifier, retry/HTTP client), `app/services/api_client.py`, the fetch half of `app/services/ingest.py`, `fatch_mandi_data.py`, `data_detector.py`, `test_alternative.py`.
* **Automatic refresh:** the `mandi_refresh` APScheduler job (every `REFRESH_INTERVAL_HOURS`), `_first_run_time`, the refresh lock and `run_refresh`.
* **Manual refresh and backfill:** `POST /api/refresh`, `GET /api/refresh/status`, `POST /api/history/backfill` (rolling-30-day mirror backfill).
* **Live monitoring:** `GET /api/sources`, `GET /api/fetch-logs`, `services/source_status.py`, `services/verify.py`, the refresh and freshness fields of `/health` and `/api/freshness`.
* **Live-only DB tables:** `fetch_logs`, `source_fetch_logs`, `price_verifications`. These are audit trails of fetch runs and nothing else reads them.
* **Live UI (React):** Refresh buttons, "Data monitoring" page, "Backfill last 14 days", 5-minute freshness polling.
* **Live settings:** `MANDI_API_URL`, `API_*`, `DATA_GOV_*` (live resource ids), `LEGACY_SOURCE_*`, `ENAM_*`, `SOURCE_*`, `MERGE_ALL_SOURCES`, `REFRESH_INTERVAL_HOURS`, `MANUAL_REFRESH_COOLDOWN_SECONDS`.

## 3. Dependency check (what other features use the live code)

| Live item | Used by a feature that must stay? | Decision |
|---|---|---|
| `ingest.utcnow` | `queries.py`, `scripts/import_csv.py`, tests | **Keep** |
| `ingest.upsert_prices[_detailed]` (insert, dedupe by record hash, never overwrite with a missing price, never store 0, source-priority rules) | `scripts/import_csv.py`, duplicate-handling guarantee | **Keep**, strip only the fetch orchestration around it |
| `services/validation.py` (`validate_record`, `make_record_hash`, `ALLOWED_COMMODITIES`) | dashboard filters, CSV import, validation tests | **Keep** (not live-specific) |
| `models.RecordSource` | weekly report "source attribution" of already-stored rows | **Keep** |
| `models.FetchLog / SourceFetchLog / PriceVerification` | only freshness/health/refresh code being removed | **Remove from ORM and `schema.sql`.** Tables already in an existing MySQL database are **not dropped**. |
| `scheduler.py` | `forecast_jobs` (historical collect, prepare-ml, publish) | **Trim** to forecast jobs only |
| `analytics.freshness_status` | only health and live freshness | **Remove** |
| `queries.freshness` | `/api/kpis`, `/api/freshness`, React header | **Keep as a coverage summary** (records, first and latest price date), with no refresh fields |
| `historical/probe.py` + `HistSettings.mirror_url` | historical diagnostics (proves the mirror's 30-day limit) | **Keep** |
| `scripts/diagnose_datagov.py` | historical collection diagnostic | **Keep** |
| `scripts/import_csv.py` | feeds the SQL-backed dashboard from a CSV | **Keep** (retire in Part 2 if the dashboard reads CSV directly) |
| `app/config.py` live fields | nothing outside the removed code | **Remove**. `extra="ignore"` means old `.env` files still load. |

## 4. File-by-file plan

### Remove (live-only, no remaining dependents)
| File | Why |
|---|---|
| `app/sources/` (`__init__`, `base`, `datagov`, `enam`, `http`, `legacy`, `registry`) | Live source layer |
| `app/services/api_client.py` | Client for the live mirror |
| `app/services/verify.py` | e-NAM cross-check of live prices |
| `app/services/source_status.py` | Live source health panel |
| `scripts/check_sources.py` | Live source diagnostic |
| `fatch_mandi_data.py`, `data_detector.py`, `test_alternative.py` | Stand-alone live fetch scripts (nothing imports them; `data/mandi_prices.csv` itself is kept) |
| `tests/test_api_client.py`, `test_sources.py`, `test_sources_endpoint.py`, `test_multisource_ingest.py`, `test_ingest.py`, `test_ingest_multi.py` | Test only the removed code. The guarantees that survive (no duplicates, missing is never 0, never deleted, source priority) move to a new `tests/test_upsert.py`. |

### Trim or edit (shared files)
| File | Change |
|---|---|
| `app/services/ingest.py` | Keep `utcnow`, `_same_price`, `upsert_prices_detailed`, `upsert_prices`. Remove `run_refresh`, `_run`, `_collect`, `_Breaker`, `_source_log`, `log_to_dict`, `is_refresh_running`, `insert_historical_prices`, `run_historical_backfill`, and the source/verify imports. |
| `app/scheduler.py` | Remove the refresh job, `next_run_time`, `_first_run_time`. Keep the scheduler and the two opt-in forecast jobs. |
| `app/main.py` | Remove `/api/refresh`, `/api/refresh/status`, `/api/fetch-logs` and the refresh fields of `/health`. Keep `/health*`, `/api/prices/latest`, `/api/stats`, lifespan (DB check and MSP seed), static/SPA serving. |
| `app/routes/dashboard.py` | Remove `/api/sources`, `/api/history/backfill` and their imports. `/api/freshness` and the `freshness` block in `/api/kpis` become a coverage summary. Everything else (kpis, trends, compare, districts, MSP, reports, weekly, forecast) is unchanged. |
| `app/services/queries.py` | `freshness()` rewritten to coverage only. No other function changes. |
| `app/services/analytics.py` | Remove `freshness_status`. |
| `app/models.py` | Remove `FetchLog`, `SourceFetchLog`, `PriceVerification`. |
| `app/config.py` | Remove the live-source, refresh and cooldown settings. |
| `app/services/pdf_report.py` | Replace the footnote that describes the live mirror and its 30-day window. |
| `sql/schema.sql` | Remove the three live-audit tables. |
| `.env.example` | Remove live settings, add a note on the historical ones. |
| `scripts/run_prod.ps1` | Fix the comment (single worker is still needed for the scheduler). |
| `frontend/src/App.jsx` | Remove refresh buttons and polling, the Monitoring page and nav entry, and the Backfill action. Show coverage in place of live status. No redesign. |
| `README.md` | Remove live collection, source and refresh documentation. Describe the historical-first platform. |
| `tests/test_dashboard.py`, `test_stage5.py`, `test_endpoints.py`, `test_analytics.py`, `test_stage1_models.py`, `test_historical.py` | Drop assertions about removed endpoints. Add checks that they are gone. |

### Keep unchanged (protected)
`data/mandi_prices.csv`; all of `app/historical/*`; `app/forecast_jobs.py`; `app/services/forecast_view.py`, `msp.py`, `validation.py`; `app/commodities.py`; `app/database.py`; `app/models.py` (`MandiPrice`, `MspRate`, `RecordSource`); `scripts/historical_data.py`, `forecast.py`, `accuracy.py`, `noise_check.py`, `shrink_check.py`, `diagnose_datagov.py`, `import_csv.py`, `init_db.py`, `seed_msp.py`; `requirements.txt`; the legacy `frontend/js`, `css`, `vendor` files and `frontend/src/components/*` (orphaned, to be retired in Part 2).
Protected files are checksummed before and after to prove this.

## 5. Deliberately left for later parts
* The dashboard still queries MySQL. Moving it onto the CSVs is Part 2.
* The orphaned legacy frontend (`frontend/js`, `css`, `vendor`) and unused `src/components/*` still mention refresh and sources. They are not served by the current index, so they cannot call the removed endpoints.
* Old MySQL tables `fetch_logs`, `source_fetch_logs` and `price_verifications` in an existing database are untouched. Drop them manually when you are sure you no longer want the audit history.

## 6. Result and verification (Part 1 completed)

| Check | Result |
|---|---|
| Test suite before the change | 350 tests, all passing |
| Test suite after the change | 235 tests, all passing. 124 tests were live-fetch only and were removed with their code. The historical, forecast, walk-forward, calibration, MSP, validation, commodity and dashboard-query tests are unchanged. 13 new tests (`tests/test_upsert.py`) re-prove duplicate handling, "missing is never 0", source priority and "nothing is deleted" on the retained write path. |
| Protected files (26: `data/mandi_prices.csv`, all of `app/historical/`, `forecast_jobs.py`, `forecast_view.py`, `msp.py`, `validation.py`, `commodities.py`, the forecast and analysis scripts) | SHA-256 identical before and after |
| Dangling references | AST check: no import of a removed module or name anywhere in `app/`, `scripts/`, `tests/` |
| Removed endpoints | `/api/refresh`, `/api/refresh/status`, `/api/fetch-logs`, `/api/sources`, `/api/history/backfill` are gone (a test asserts 404/405). 29 API routes remain. |
| Scheduler | Starts with no jobs by default. With `FORECAST_JOBS_ENABLED=true` it registers exactly `forecast_daily` and `forecast_monthly`. No refresh job exists. |
| Sample CSV through the retained write path | 55 of 55 rows valid, 0 rejected. Loading it twice stores 55 rows then 0 (no duplicates). |
| React app | `App.jsx` parses cleanly (esbuild). **The full Vite build was not run**: `npm install` is blocked in this environment, so run `npm install && npm run build` in `frontend/` once. |
| Environment note | Tests were run with the pure-Python packages from the bundled Windows venv and a small ASGI stand-in for `TestClient`, because `httpx` could not be installed. Run `python -m pytest tests` on your machine to confirm. |

### Not touched, on purpose
* The six commodity CSV sets and any trained models were not in the zip (see section 1). Nothing was created to replace them.
* No dependency was removed from `requirements.txt`.
* `.gitignore` still excludes `data/historical/`. Back that folder up separately.

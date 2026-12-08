# MandiLens: Historical Commodity Price Prediction & Market Intelligence

A data-driven platform for analysing, comparing and forecasting historical Wheat, Bajra, Maize, Mustard, Soybean and Gram (Chana)
mandi prices across Rajasthan, India.

> **Live price fetching has been removed.** MandiLens no longer polls any API for "today's" prices, has no 3-hourly refresh and
> no manual-refresh or backfill button. Historical CSV files are the primary data source. See `docs/MIGRATION_PLAN.md` for exactly
> what was removed and what was kept. The dashboard reads the historical CSV files. A read-only in-memory SQLite index is built at startup for fast analytics; no MySQL server is required.

## Project Overview

### Key Features

- **Historical data collection (CSV):** one request per commodity and day from data.gov.in, stored as `data/historical/prices/<commodity>_<year>.csv`.
- **Validation and duplicate handling:** Rajasthan only, requested commodity only, plausible Rs/quintal ranges, one record per
  date + state + district + market + commodity + variety + grade; rejected rows and conflicts are logged, never silently dropped.
- **ML forecasting:** about one-week-ahead modal price per market, walk-forward tested, published only for crops that beat "price stays the same", with calibrated 80% ranges.
- **MSP-based and district-based features:** the forecast model uses the gap to the Minimum Support Price and each market's position within its district.
- **Dashboard analytics:** KPIs, trends, market and district comparison, MSP comparison, weekly PDF, filtered historical/forecast PDF and CSV reports.
- **Optional scheduled jobs:** daily collect, prepare and publish, and a monthly retrain (`FORECAST_JOBS_ENABLED=true`).

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Frontend | React + Vite, Recharts |
| Primary data | CSV files (`data/historical/`) |
| Dashboard store | Historical CSV files; read-only in-memory SQLite analytics index |
| Data processing / ML | Pandas, NumPy, scikit-learn, joblib |
| Scheduler | APScheduler (forecast jobs only) |
| Reports | ReportLab |
| Testing | Pytest |

## Dashboard data loading

The dashboard expects files named `<commodity>_<year>.csv` in `data/historical/prices/` for Wheat, Bajra, Maize, Mustard, Soybean and Gram. It exposes `/api/data/status` with loaded-file count, coverage dates, rejected rows and duplicate rows. Dashboard analytics use a read-only SQLite index built from these files at process startup; they do not write to the CSV archive. The latest file additions are loaded after restarting FastAPI.

## Data

Historical records come from the data.gov.in "Variety-wise Daily Market Prices Data of Commodity" resource (Agmarknet) through
`app/historical/`. Prices are in Indian Rupees per quintal (100 kg). Nothing is generated, interpolated or simulated; a day the
API cannot supply is reported as failed or missing. Data availability depends on the provider. Needs a free `DATA_GOV_API_KEY`.

## Project Architecture

```
mandilens/
├── app/
│   ├── main.py                 # FastAPI app, CSV health checks, serves the frontend
│   ├── config.py, database.py, models.py, scheduler.py, forecast_jobs.py
│   ├── routes/dashboard.py     # CSV-backed analytics, MSP, reports, /api/forecast
│   ├── services/               # csv_store, queries, analytics, msp, validation, forecast_view, pdf_report
│   └── historical/             # CSV collection, validation, ML prep, forecasting, walk-forward, calibration
├── frontend/                   # React + Vite dashboard
├── scripts/                    # historical_data.py, forecast.py, import_csv.py, init_db.py, seed_msp.py, analysis helpers
├── data/                       # mandi_prices.csv (sample) and data/historical/ (collected CSVs, ML outputs; gitignored)
├── docs/MIGRATION_PLAN.md
├── sql/schema.sql
└── tests/
```

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git
cd data_finding
```

### 2. Create a virtual environment

```powershell
python -m venv venv
venv\Scripts\activate
```

### 3. Install dependencies

```powershell
pip install -r requirements.txt
```

### 4. Historical CSV dashboard (no MySQL setup required)

The dashboard, historical collection, ML and forecast commands use files. The dashboard reads `data/historical/prices/*.csv` and seeds the built-in MSP reference in its temporary in-memory analytics index. No MySQL server or credentials are required.

Keep your existing `data/historical/prices/` folder in place. At startup, MandiLens validates and loads the CSV files into a read-only in-memory SQLite index for fast filtering and aggregation. The CSV files remain the source of truth and are never modified by dashboard requests. Restart the app after adding new yearly CSV files.

### 5. Build the React dashboard

```powershell
cd frontend
npm install
npm run build
cd ..
```

### 6. Start the server (API + dashboard together)

```powershell
.\scripts\run_dev.ps1
```

The helper builds the React frontend if `frontend/dist/index.html` is missing, then starts FastAPI.

or, without the helper script:

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

Backend URL:

`http://localhost:8000`

API documentation:

`http://localhost:8000/docs`

### 7. Open the dashboard

The dashboard is served by FastAPI itself (no Node/Vite needed). Open:

`http://localhost:8000`



## Dashboard Analytics

The dashboard is designed to provide:

- Average modal price
- Lowest minimum price
- Highest maximum price
- Reporting market count
- Price percentage change
- Historical price trends
- Market-wise and district-wise comparisons
- Filtered mandi price records
- Commodity-wise comparison (latest prices, history in ₹ or rebased index)
- District-wise analysis for one commodity, and a district × commodity matrix
- MSP comparison: price vs Minimum Support Price per commodity, and which markets/districts are below it
- CSV reports: commodity summary, district analysis, MSP comparison, price history

Commodities with no data are shown as "no data" (never zero or guessed), and an MSP is shown only when one
is on record for the price date.

## MSP (Minimum Support Price)

MSP is stored in the `msp_rates` table (created and seeded automatically on startup, or with
`python -m scripts.init_db`). A price is compared with the MSP of the marketing season its date falls in:
rabi crops (Wheat, Mustard, Gram) 1 Apr–31 Mar, kharif crops (Bajra, Soybean) 1 Oct–30 Sep.
Built-in values: RMS 2024-25 to 2027-28 (rabi) and KMS 2025-26, 2026-27 (kharif; Bajra = hybrid, Soybean = yellow).
When a new MSP is announced, add one row, no code change:

```sql
INSERT INTO msp_rates (commodity, season, applies_from, applies_to, msp, source)
VALUES ('Bajra', 'KMS 2027-28', '2027-10-01', '2028-09-30', 0 /* announced value */, 'CCEA approval, <date>');
```

Rows in the table override the built-in values for the same commodity and season. MSP applies to government
procurement; mandi prices are shown against it for reference.

## Data accuracy rules

- Rajasthan only; rows for other states are rejected.
- A row must belong to the commodity that was requested (Gram never receives Gram Dal, Black Gram or Wheat rows).
- API spellings ("Soyabean", "Bajra(Pearl Millet/Cumbu)", "Bengal Gram(Gram)(Whole)") are stored under one canonical name.
- Prices outside a wide plausible range per commodity (possible ₹/kg or ₹/ton unit errors) are rejected.
- Duplicates are prevented by a unique hash of date, state, district, market, commodity, variety and grade.
- A commodity or day the API has nothing for is reported as missing, never filled in; an API error marks the run "partial".

## API Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /` | The dashboard |
| `GET /docs` | Interactive API docs (disable with `DOCS_ENABLED=false`) |
| `GET /health` | Service status: historical CSV availability, scheduler, version, uptime |
| `GET /health/live`, `/health/ready` | Liveness and readiness probes |
| `GET /api/filters`, `/api/kpis`, `/api/trends`, `/api/markets/compare` | Dashboard analytics (KPIs and trends include MSP) |
| `GET /api/commodities` | Supported commodities with data availability |
| `GET /api/compare/commodities`, `/api/compare/trends` | Cross-commodity comparison and history |
| `GET /api/districts/analysis` (needs `commodity`), `/api/districts/matrix` | District-wise analysis |
| `GET /api/msp`, `/api/msp/breakdown` (needs `commodity`) | MSP comparison |
| `GET /api/export/report?kind=commodity_summary\|district_analysis\|msp\|history` | CSV reports |
| `GET /api/prices`, `/api/prices/latest`, `/api/stats` | Stored price records and totals |
| `GET /api/export/csv` | CSV export of the current filters |
| `GET /api/freshness` | Coverage of the stored history: record count, first and latest price date |
| `GET /api/forecast` | Published price forecasts, read from `data/historical/ml/forecasts_publish.csv` |
| `GET /api/weekly/summary`, `/api/weekly/report.pdf` | Weekly commodity movement and the PDF report |

Removed with the live pipeline: `POST /api/refresh`, `GET /api/refresh/status`, `GET /api/fetch-logs`, `GET /api/sources`, `POST /api/history/backfill`.

## Testing

Run the test suite:

```powershell
python -m pytest tests -v
```

Tests that need no database server run against in-memory SQLite (see `tests/conftest.py`).

## Future Enhancements

- Machine learning-based mandi price forecasting
- Seasonal price trend analysis
- Commodity demand and supply analysis
- Market-wise price alerts
- District-level agricultural insights
- Advanced statistical reporting
- Cloud deployment and production monitoring

## Project Objective

The objective is to build a reliable agricultural market analytics platform that transforms mandi price data into meaningful insights and supports better data-driven decision
---

## React dashboard frontend (redesigned)

The React + Vite dashboard in `frontend/src` uses FastAPI endpoints backed by historical CSV data.

### Development

Run the FastAPI backend in one terminal using the existing project instructions. In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/health` requests to `http://127.0.0.1:8000`.

### Production / serve React through FastAPI

```bash
cd frontend
npm install
npm run build
```

Then start FastAPI using the existing command. FastAPI serves the compiled React app from `frontend/dist` at `/` and its fingerprinted assets from `/assets`. If `frontend/dist` does not exist, the original static frontend remains the fallback.

### API configuration

For same-origin production hosting, leave `VITE_API_BASE_URL` empty. For a separately hosted frontend, set `VITE_API_BASE_URL` in `frontend/.env` to the FastAPI origin, for example `https://your-api.example.com`, and configure the backend CORS allowlist for the frontend origin.

### Frontend sections

- Overview and latest price records
- Price analysis and historical trends
- Six-commodity comparison and MSP position
- Mandi and district comparison
- District analysis and district × commodity coverage matrix
- Multi-commodity price/index trends
- CSV report downloads

All dashboard data is loaded from the existing `/api/*` endpoints. The UI does not substitute invented market prices for unavailable backend data.


## Weekly reporting

The weekly report anchors its current seven-day window to the latest stored date in the selected scope and compares it with the
immediately preceding seven calendar days. Missing period averages are labelled as insufficient data; no dates are filled or
interpolated. `reportlab` is required for the PDF and the bundled DejaVu Sans font keeps the rupee symbol readable.


## Historical data collection (CSV only)

**Nothing here reads or writes SQL.** This is the primary data pipeline. Code: `app/historical/`, CLI:
`scripts/historical_data.py`, tests: `tests/test_historical.py`.

### Which source can supply 2024-2026?

| Source | Verdict |
|---|---|
| `api.dharun.dev/v1/mandi` | **Not usable for history.** Its docs state `date` must be within the last 30 days and only 30 days are kept. `probe` re-checks this with real requests. |
| data.gov.in "Variety-wise Daily Market Prices Data of Commodity" (`35985678-0d79-46b4-9ed6-6f13308a1d24`) | The resource other projects report multi-year history from, filterable per day with `Arrival_Date`. **Must be verified from your machine with `probe`**; it is reported to refuse non-Indian IPs. |

Needs `DATA_GOV_API_KEY` in `.env` (a free data.gov.in key).

### Workflow

```powershell
python -m scripts.historical_data probe        # 1. proves what the API really returns for 2024/2025/2026
python -m scripts.historical_data collect      # 2. Wheat, Bajra, Maize, Mustard, Soybean, Gram, Rajasthan, 2024-01-01 .. today
python -m scripts.historical_data status       # 3. rows, dates, gaps, failed days
python -m scripts.historical_data prepare-ml   # 4. validate + build ML / report datasets
python -m scripts.historical_data retention plan     # 5. preview deletions (deletes nothing)
```

`collect` options: `--from/--to YYYY-MM-DD`, `--commodity Maize` (repeatable), `--force`.
All settings are `HIST_*` environment variables (see `app/historical/settings.py`), e.g.
`HIST_START_DATE`, `HIST_REQUEST_DELAY`, `HIST_RETRIES`, `HIST_BASE_URL`, `HIST_DATA_DIR`.

### How it behaves

- **Date filtering:** one request per (date, commodity) using `filters[Arrival_Date]`; every returned row must
  carry that date, state and commodity or it is rejected. If the API ignores the date filter the run aborts.
- **Pagination:** follows rows actually returned and the reported `total`; a day that cannot be read in full is
  marked failed, never stored half-read.
- **Retries/errors:** exponential backoff (honours `Retry-After`) for timeouts, 429, 5xx; 401/403 abort at once;
  the run stops after `HIST_MAX_CONSECUTIVE_FAILURES` failures in a row; API keys are redacted everywhere.
- **Resumable:** `data/historical/state/checkpoint.csv` remembers finished days; re-runs skip them and retry failures.
- **Storage:** `data/historical/prices/<commodity>_<year>.csv`. Duplicate key = date + state + district + market +
  commodity + variety + grade. Existing rows are never changed; a same-key row with different prices is kept as
  stored and logged in `quality/conflicts.csv`. Rejected rows and their reasons go to `quality/rejected.csv`.
- **Honest verdicts:** `COMPLETE` needs real stored rows and zero failed days; otherwise `PARTIAL`, `ABORTED` or `NO DATA`.

### Validation and ML preparation

Stage 1 (before storing): Rajasthan only, requested commodity only, parseable date, positive numeric
min/max/modal prices inside a plausible Rs/quintal range (catches Rs/kg and Rs/tonne mistakes).
Stage 2 (`prepare-ml`): min <= modal <= max, no duplicate keys, outliers (modal beyond 1.5x its commodity-month
median, groups of 5+) flagged and excluded from training but kept in the raw CSVs. Outputs in `data/historical/ml/`:
`training_dataset.csv`, `daily_commodity_summary.csv`, `flagged_outliers.csv`, `rejected_for_ml.csv`,
`quality_report.md/.json`. Each commodity is `READY` only with enough rows and distinct dates
(`HIST_ML_MIN_ROWS`, `HIST_ML_MIN_DAYS`). Nothing is filled or interpolated.

### Retention policy (never deletes without your confirmation)

- Deletion can only be applied on/after `HIST_RETENTION_DELETE_AFTER` (default `12-26`, i.e. 26 December).
- Eligible rows: dated before `today - HIST_RETENTION_KEEP_DAYS` (default 730 = a rolling 2 years).
- `retention plan` lists exactly what is eligible and prints a token tied to the current files and cutoff.
- `retention apply` needs you to type `DELETE <token>` (or pass `--token`); it refuses in non-interactive runs
  without a token, and refuses if the files changed since the plan. A backup is copied to
  `data/historical/_retention_backup/` first (`HIST_RETENTION_BACKUP=false` disables it).
- Collection and `prepare-ml` never delete. Re-run `prepare-ml` after a deletion.


### Probe output and dependency pins

`python -m scripts.historical_data probe` tests data.gov.in and the Dharun mirror independently (`--only datagov` / `--only dharun` to run one). It prints real HTTP status, response time, errors and record counts, and marks a source `WORKING` only when it returned valid mandi price records. Dharun keeps only the last 30 days, so it is reported as a live feed and never used for history. `requirements.txt` pins `chardet<6` with `urllib3`/`charset-normalizer` ranges to avoid `RequestsDependencyWarning` with `requests==2.32.3`.

### data.gov.in and the User-Agent

data.gov.in does not answer requests sent with the default `python-requests` User-Agent (they hang until the timeout), while the same request with a curl-style agent returns in about a second. The historical client sends `curl/8.4.0`. Override with `HIST_USER_AGENT` in `.env`. `python -m scripts.diagnose_datagov` tests each filter combination separately.


### Forecasting (train on history, test on held-out data)

```
pip install -r requirements.txt
python -m scripts.historical_data prepare-ml
python -m scripts.forecast backtest        # train before 2026-12-01, test on the rest; writes ml/forecast_report.md
python -m scripts.forecast train-final     # after the backtest: train on ALL data
python -m scripts.forecast predict         # ~7-day-ahead forecast per market -> ml/forecasts_latest.csv
```

The model predicts the change from each market's latest price, and is always compared with "price stays the same". Samples are split by target date and features only use past reports (`tests/test_forecast.py` proves both).

#### Walk-forward backtest (is the model going stale? which crops are proven?)

```powershell
python -m scripts.forecast walkforward                                   # monthly folds from 2025-07-01 (a few minutes)
python -m scripts.forecast walkforward --first-test 2026-01-01 --step-months 2   # faster
```

For each month, a model is trained only on data known before that month and used for forecasts issued in it;
a second model trained once and never refreshed is scored on the same forecasts. "Better"/"worse" than
"price stays the same" is declared only when the 95% bootstrap interval (resampling calendar weeks) excludes
zero. A crop is marked SUPPORTED only if it is better in that sense and beat the baseline in at least 60% of
months. Output: `ml/walkforward_report.md`, `.json`, `walkforward_predictions.csv`. Tests: `tests/test_walkforward.py`
(including a leakage check and a check that real, learnable patterns are detected while random walks never
come out "better").

#### Publishing: proven crops only, calibrated price ranges

```powershell
python -m scripts.forecast walkforward          # refresh the evidence (monthly)
python -m scripts.forecast train-final          # retrain on all data (retraining measurably helps)
python -m scripts.forecast predict --publish    # -> ml/forecasts_publish.csv
```

- `--supported-only` keeps only crops the last walk-forward run marked SUPPORTED; it refuses to run if that report
  is missing, older than 45 days behind the data, or for a different horizon.
- `--calibrated-ranges` adds `range_low_80` / `range_high_80`: a split-conformal correction (per crop) computed from the
  realised out-of-sample forecasts of the last ~6 months. The walk-forward report shows the coverage this actually
  achieved month by month. Use the range only where `range_status` is `calibrated (80%)`; the older
  `likely_low_p10` / `likely_high_p90` columns are not calibrated.
- `forecasts_latest.csv` (all crops, internal) is never changed by publishing. Tests: `tests/test_calibration.py`.

## Price forecast page

The dashboard has a **Price forecast** page (sidebar). It only *displays* forecasts; it never trains or predicts.
Create or refresh them with the existing CLI, then reload the page:

```powershell
python -m scripts.forecast predict --publish
```

The page reads `data/historical/ml/forecasts_publish.csv` through `GET /api/forecast`: crops that beat "price stays the
same" in the walk-forward test, 80% ranges only where calibrated, and forecasts withheld by the date/size filters are
counted but not shown. If the file does not exist the page says so instead of showing anything made up. It follows the
global Commodity / District / Mandi filters (date filters do not apply). Rebuild the React app (`npm run build` in
`frontend`) after pulling this change.

### Automatic forecast updates (optional)

Add this to `.env` to let the app's scheduler keep forecasts fresh:

```
FORECAST_JOBS_ENABLED=true
FORECAST_PUBLISH_HOUR_UTC=3
FORECAST_RETRAIN_DAY=2
```

- **Every day** (03:00 UTC by default): `historical_data collect` (only days not yet stored), `prepare-ml`, then
  `forecast predict --publish`.
- **Once a month** (day 2, 03:30 UTC): the same, plus `forecast walkforward` and `forecast train-final` before
  publishing, so each crop is re-tested and the model retrained on the newest data. Retraining helped by about 3.7%
  in your 2026-12-04 backtest.
- Steps run in a separate process, in order. The first failure stops the run, so a failed retrain never publishes
  forecasts from a half-updated model. The result is saved to `data/historical/ml/forecast_job_status.json` and shown at
  the bottom of the Price forecast page.
- The first run needs history already collected and a trained model. Do those once by hand, as above, before turning
  the jobs on.

On the Price forecast page, crops that are not published (no proven edge) are listed under "No reliable forecast"
with the test result, instead of leaving the page blank. The page has its own crop selector, so crops outside the
dashboard's five (such as Maize) can be viewed.

## Six-commodity forecast diagnostics

The Price Forecast page shows the evidence for **all six supported crops**, including crops whose forecasts are withheld. The publication gate remains unchanged: a crop is published only when the 95% calendar-week block-bootstrap interval for improvement over the no-change baseline is above zero and the model beats the baseline in at least 60% of counted test months.

To create a detailed data-coverage and reliability report from the latest prepared dataset and existing walk-forward results:

```powershell
python -m scripts.commodity_diagnostics
```

This writes `data/historical/ml/commodity_forecast_diagnostics.md` and `.json`. It does not train a model, change publication decisions, or modify historical price CSVs. To refresh the underlying evidence first, run:

```powershell
python -m scripts.historical_data prepare-ml
python -m scripts.forecast walkforward --first-test 2025-07-01 --step-months 1 --horizon 7 --boot 2000
python -m scripts.commodity_diagnostics
```

A positive improvement estimate by itself is not enough to publish a crop. If its 95% interval includes zero, the evidence is inconclusive and the crop remains withheld. Do not remove the reliability gate merely to increase forecast coverage.

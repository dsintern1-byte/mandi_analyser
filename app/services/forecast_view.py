"""Read the published price forecasts (written by `python -m scripts.forecast predict --publish`) for the dashboard.

Nothing here trains or predicts: it only reads files under data/historical/ml. The dashboard never shows a
forecast that the publish step withheld, and a price range is shown only where it was calibrated.
"""
from __future__ import annotations

import csv
import json
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median

from ..historical.settings import BASE_DIR

ML_DIR = BASE_DIR / "data" / "historical" / "ml"
PUBLISH_FILE = "forecasts_publish.csv"
WITHHELD_FILE = "forecasts_withheld.csv"
REPORT_FILE = "walkforward_report.json"
CALIBRATED = "calibrated (80%)"


def _num(text):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return None if v != v else v          # NaN -> None


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_forecasts(commodity: str | None = None, district: str | None = None, market: str | None = None,
                   ml_dir: Path | None = None) -> dict:
    ml = Path(ml_dir) if ml_dir else ML_DIR
    path = ml / PUBLISH_FILE
    if not path.exists():
        return {"available": False, "rows": [], "summary": [], "withheld_count": 0,
                "reason": f"No published forecasts yet. Run `python -m scripts.forecast predict --publish` "
                          f"(see the README) to create {PUBLISH_FILE}."}
    try:
        raw = _read(path)
    except (OSError, csv.Error) as exc:
        return {"available": False, "rows": [], "summary": [], "withheld_count": 0,
                "reason": f"{PUBLISH_FILE} could not be read: {exc}"}

    rows = []
    for r in raw:
        last, pred, chg = _num(r.get("last_modal_price")), _num(r.get("predicted_modal_price")), _num(r.get("expected_change_pct"))
        if not r.get("commodity") or last is None or pred is None:
            continue
        ok = (r.get("range_status") or "").strip() == CALIBRATED
        lo, hi = (_num(r.get("range_low_80")), _num(r.get("range_high_80"))) if ok else (None, None)
        last_date = r.get("last_report_date") or None
        forecast_date = r.get("forecast_for_date") or None
        horizon_days = None
        try:
            if last_date and forecast_date:
                horizon_days = (date.fromisoformat(forecast_date) - date.fromisoformat(last_date)).days
        except ValueError:
            horizon_days = None
        rows.append({
            "commodity": r["commodity"], "district": r.get("district") or "", "market": r.get("market") or "",
            "last_report_date": last_date, "last_price": last,
            "forecast_for_date": forecast_date, "forecast_horizon_days": horizon_days, "predicted_price": pred,
            "expected_change_pct": chg if chg is not None else round((pred / last - 1) * 100, 2) if last else None,
            "range_low_80": lo, "range_high_80": hi,
            "range_status": None if ok else (r.get("range_status") or "no range"),
            })

    published = {r["commodity"] for r in rows}
    want = (commodity or "").strip().lower()

    def keep(r):
        return ((not want or r["commodity"].lower() == want) and (not district or r["district"] == district)
                and (not market or r["market"] == market))
    rows = sorted((r for r in rows if keep(r)), key=lambda r: (r["commodity"], r["district"], r["market"]))

    summary = []
    for c in sorted({r["commodity"] for r in rows}):
        g = [r for r in rows if r["commodity"] == c]
        ch = [r["expected_change_pct"] for r in g if r["expected_change_pct"] is not None]
        input_dates = sorted(r["last_report_date"] for r in g if r["last_report_date"])
        target_dates = sorted(r["forecast_for_date"] for r in g if r["forecast_for_date"])
        horizons = [r["forecast_horizon_days"] for r in g if r["forecast_horizon_days"] is not None]
        summary.append({"commodity": c, "markets": len(g),
                        "avg_last_price": round(sum(r["last_price"] for r in g) / len(g), 0),
                        "avg_predicted_price": round(sum(r["predicted_price"] for r in g) / len(g), 0),
                        "median_change_pct": round(median(ch), 2) if ch else None,
                        "rising": sum(1 for x in ch if x > 0), "falling": sum(1 for x in ch if x < 0),
                        "latest_input_date": max(input_dates) if input_dates else None,
                        "forecast_date_start": min(target_dates) if target_dates else None,
                        "forecast_date_end": max(target_dates) if target_dates else None,
                        "horizon_days_min": min(horizons) if horizons else None,
                        "horizon_days_max": max(horizons) if horizons else None})

    withheld = 0
    wpath = ml / WITHHELD_FILE
    if wpath.exists():
        try:
            withheld = sum(1 for r in _read(wpath) if not want or (r.get("commodity") or "").lower() == want)
        except (OSError, csv.Error):
            withheld = 0

    evidence = {}
    performance = {}
    rpath = ml / REPORT_FILE
    if rpath.exists():
        try:
            rep = json.loads(rpath.read_text(encoding="utf-8"))
            evidence = {c: {"decision": v.get("decision"), "months_beaten": v.get("months_beaten"),
                            "months_counted": v.get("months_counted"), "n": v.get("n"),
                            "weeks": v.get("weeks"), "mae_model": v.get("mae_a"), "mae_baseline": v.get("mae_b"),
                            "improvement_pct": v.get("improvement_pct"),
                            "confidence_low_pct": v.get("ci_low_pct"),
                            "confidence_high_pct": v.get("ci_high_pct"),
                            "verdict": v.get("verdict")}
                        for c, v in rep.get("by_commodity", {}).items()}
            overall = rep.get("overall", {})
            retrained = overall.get("retrained_vs_naive", {})
            direction = overall.get("direction_retrained", {})
            performance = {
            "evaluation_data_last_day": rep.get("data_last_day"),
            "evaluation_generated": rep.get("generated"),
            "n": retrained.get("n"), "weeks": retrained.get("weeks"),
            "mae_model": retrained.get("mae_a"), "mae_baseline": retrained.get("mae_b"),
            "improvement_pct": retrained.get("improvement_pct"),
            "confidence_low_pct": retrained.get("ci_low_pct"),
            "confidence_high_pct": retrained.get("ci_high_pct"),
            "verdict": retrained.get("verdict"),
            "direction_accuracy_pct": direction.get("accuracy_pct"),
            "range_coverage_pct": overall.get("range_coverage_retrained_pct"),
        }
        except (OSError, ValueError, AttributeError):
            evidence = {}

    crops = []
    for c in sorted(set(evidence) | published):
        ev = evidence.get(c, {})
        crops.append({"commodity": c, "published": c in published, "months_beaten": ev.get("months_beaten"),
                      "months_counted": ev.get("months_counted"), "n": ev.get("n"),
                      "mae_model": ev.get("mae_model"), "mae_baseline": ev.get("mae_baseline"),
                      "improvement_pct": ev.get("improvement_pct"),
                      "confidence_low_pct": ev.get("confidence_low_pct"),
                      "confidence_high_pct": ev.get("confidence_high_pct"), "verdict": ev.get("verdict"),
                      "decision": ev.get("decision") or ("published" if c in published else "not tested")})

    job = None
    jpath = ml / "forecast_job_status.json"
    if jpath.exists():
        try:
            j = json.loads(jpath.read_text(encoding="utf-8"))
            job = {k: j.get(k) for k in ("job", "status", "failed_step", "finished_at")}
        except (OSError, ValueError, AttributeError):
            job = None

    dates = sorted({r["forecast_for_date"] for r in rows if r["forecast_for_date"]})
    return {"available": True, "reason": None, "rows": rows, "summary": summary, "withheld_count": withheld,
            "forecast_dates": dates, "evidence": evidence, "performance": performance, "crops": crops, "job": job,
            "generated_at": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
            "note": "Model estimates of each market's modal price about a week after its last report, in ₹ per quintal. "
                    "Only crops that beat 'price stays the same' in the walk-forward test are published; "
                    "ranges are shown only where calibrated to 80%. These are estimates, not guarantees."}

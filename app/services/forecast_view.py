"""Read the published price forecasts (written by `python -m scripts.forecast predict --publish`) for the dashboard.

Nothing here trains or predicts: it only reads files under data/historical/ml. The dashboard never shows a
forecast that the publish step withheld, and a price range is shown only where it was calibrated.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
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
        rows.append({
            "commodity": r["commodity"], "district": r.get("district") or "", "market": r.get("market") or "",
            "last_report_date": r.get("last_report_date") or None, "last_price": last,
            "forecast_for_date": r.get("forecast_for_date") or None, "predicted_price": pred,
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
        summary.append({"commodity": c, "markets": len(g),
                        "avg_last_price": round(sum(r["last_price"] for r in g) / len(g), 0),
                        "avg_predicted_price": round(sum(r["predicted_price"] for r in g) / len(g), 0),
                        "median_change_pct": round(median(ch), 2) if ch else None,
                        "rising": sum(1 for x in ch if x > 0), "falling": sum(1 for x in ch if x < 0)})

    withheld = 0
    wpath = ml / WITHHELD_FILE
    if wpath.exists():
        try:
            withheld = sum(1 for r in _read(wpath) if not want or (r.get("commodity") or "").lower() == want)
        except (OSError, csv.Error):
            withheld = 0

    evidence = {}
    rpath = ml / REPORT_FILE
    if rpath.exists():
        try:
            rep = json.loads(rpath.read_text(encoding="utf-8"))
            evidence = {c: {"decision": v.get("decision"), "months_beaten": v.get("months_beaten"),
                            "months_counted": v.get("months_counted")}
                        for c, v in rep.get("by_commodity", {}).items()}
        except (OSError, ValueError, AttributeError):
            evidence = {}

    crops = []
    for c in sorted(set(evidence) | published):
        ev = evidence.get(c, {})
        crops.append({"commodity": c, "published": c in published, "months_beaten": ev.get("months_beaten"),
                      "months_counted": ev.get("months_counted"),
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
            "forecast_dates": dates, "evidence": evidence, "crops": crops, "job": job,
            "generated_at": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
            "note": "Model estimates of each market's modal price about a week after its last report, in ₹ per quintal. "
                    "Only crops that beat 'price stays the same' in the walk-forward test are published; "
                    "ranges are shown only where calibrated to 80%. These are estimates, not guarantees."}

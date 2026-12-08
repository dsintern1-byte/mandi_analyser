"""Create a six-commodity forecast coverage and reliability report from existing walk-forward results.

This script does not train models, alter source-price CSVs, or change publication decisions.
Run `python -m scripts.forecast walkforward` first when the walk-forward report is stale.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd

from app.historical.settings import load_settings


def explain(v: dict) -> str:
    decision = str(v.get("decision", ""))
    lo, hi = v.get("ci_low_pct"), v.get("ci_high_pct")
    beaten, total = v.get("months_beaten", 0), v.get("months_counted", 0)
    if decision.startswith("SUPPORTED"):
        return "Published: the 95% interval is above zero and the model beat the no-change baseline in enough test months."
    if lo is not None and hi is not None and lo <= 0 <= hi:
        return (f"Withheld: the 95% improvement interval ({lo:+.2f}% to {hi:+.2f}%) includes zero, "
                f"so the apparent {v.get('improvement_pct', 0):+.2f}% gain is not statistically clear. "
                f"It beat the baseline in {beaten}/{total} counted months.")
    if str(v.get("verdict", "")).startswith("WORSE"):
        return f"Withheld: model MAE is worse than the no-change baseline ({v.get('improvement_pct', 0):+.2f}% improvement)."
    if total and beaten / total < 0.6:
        return f"Withheld: it beat the baseline in {beaten}/{total} months, below the 60% rule."
    return "Withheld: the available walk-forward evidence does not meet every publication condition."


def main() -> int:
    cfg = load_settings()
    ml = Path(cfg.ml_dir)
    dataset = ml / "training_dataset.csv"
    report_path = ml / "walkforward_report.json"
    if not dataset.exists():
        raise FileNotFoundError(f"{dataset} not found; run `python -m scripts.historical_data prepare-ml` first")
    if not report_path.exists():
        raise FileNotFoundError(f"{report_path} not found; run `python -m scripts.forecast walkforward` first")

    data = pd.read_csv(dataset, usecols=["date", "commodity", "district", "market"])
    data["date"] = pd.to_datetime(data["date"], errors="coerce")
    data = data.dropna(subset=["date", "commodity", "district", "market"])
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    by_crop = rep.get("by_commodity", {})
    data_last_day = data["date"].max().date() if len(data) else None
    evaluation_last_day = date.fromisoformat(rep["data_last_day"]) if rep.get("data_last_day") else None
    report_lag_days = (data_last_day - evaluation_last_day).days if data_last_day and evaluation_last_day else None
    published_path = ml / "forecasts_publish.csv"
    published = set(pd.read_csv(published_path, usecols=["commodity"])["commodity"].dropna().unique()) if published_path.exists() else set()

    rows = []
    for crop in ("Wheat", "Bajra", "Maize", "Mustard", "Soybean", "Gram"):
        g = data[data["commodity"].astype(str).str.casefold() == crop.casefold()]
        v = by_crop.get(crop, {})
        rows.append({
            "commodity": crop,
            "prepared_daily_rows": int(len(g)),
            "districts": int(g["district"].nunique()),
            "markets": int(g[["district", "market"]].drop_duplicates().shape[0]),
            "first_record_date": g["date"].min().date().isoformat() if len(g) else None,
            "latest_record_date": g["date"].max().date().isoformat() if len(g) else None,
            "walkforward_observations": v.get("n"),
            "walkforward_weeks": v.get("weeks"),
            "model_mae_rs_per_quintal": v.get("mae_a"),
            "no_change_mae_rs_per_quintal": v.get("mae_b"),
            "improvement_pct": v.get("improvement_pct"),
            "improvement_ci_95_low_pct": v.get("ci_low_pct"),
            "improvement_ci_95_high_pct": v.get("ci_high_pct"),
            "months_beaten": v.get("months_beaten"),
            "months_counted": v.get("months_counted"),
            "verdict": v.get("verdict", "NO WALK-FORWARD EVIDENCE"),
            "published": crop in published,
            "reason": explain(v) if v else "Withheld: no commodity-specific walk-forward result is available.",
        })

    out = {
        "generated": date.today().isoformat(),
        "walkforward_generated": rep.get("generated"),
        "walkforward_data_last_day": rep.get("data_last_day"),
        "training_data_last_day": data_last_day.isoformat() if data_last_day else None,
        "walkforward_report_lag_days": report_lag_days,
        "walkforward_first_test": rep.get("first_test"),
        "horizon_days": rep.get("horizon_days"),
        "n_forecasts": rep.get("n_forecasts"),
        "n_folds": rep.get("n_folds"),
        "publication_rule": "Publish only when the 95% block-bootstrap interval for improvement is above zero and at least 60% of counted months beat the no-change baseline.",
        "commodities": rows,
    }
    (ml / "commodity_forecast_diagnostics.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    lines = ["# MandiLens: six-commodity forecast diagnostics", "",
             f"Generated: {out['generated']}", f"Walk-forward report generated: {out['walkforward_generated']}",
             f"Walk-forward data end: {out['walkforward_data_last_day']}",
             f"Latest prepared training data: {out['training_data_last_day']} (walk-forward report lag: {out['walkforward_report_lag_days']} day(s))",
             f"Horizon: {out['horizon_days']} days", f"Evaluated forecasts: {out['n_forecasts']:,}",
             f"Walk-forward folds: {out['n_folds']}", "",
             "The model is compared with the no-change baseline (last observed price). Positive improvement means lower MAE. A crop is published only when its 95% week-block-bootstrap interval is above zero and it beats the baseline in at least 60% of counted months.", "",
             "| Crop | Prepared daily rows | Districts | Markets | Test rows | Model MAE | Baseline MAE | Improvement | 95% interval | Months beaten | Published |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        def fmt(x, digits=2): return "—" if x is None else f"{x:.{digits}f}"
        ci = "—" if r["improvement_ci_95_low_pct"] is None else f"{fmt(r['improvement_ci_95_low_pct'])}% to {fmt(r['improvement_ci_95_high_pct'])}%"
        months = "—" if r["months_counted"] is None else f"{r['months_beaten']}/{r['months_counted']}"
        lines.append(f"| {r['commodity']} | {r['prepared_daily_rows']:,} | {r['districts']} | {r['markets']} | {r['walkforward_observations'] or '—'} | {fmt(r['model_mae_rs_per_quintal'])} | {fmt(r['no_change_mae_rs_per_quintal'])} | {fmt(r['improvement_pct'])}% | {ci} | {months} | {'Yes' if r['published'] else 'No'} |")
    lines += ["", "## Commodity-by-commodity findings", ""]
    for r in rows:
        lines += [f"### {r['commodity']}", "", r["reason"], "",
                  f"Prepared daily coverage: {r['prepared_daily_rows']:,} rows across {r['markets']} markets and {r['districts']} districts ({r['first_record_date']} to {r['latest_record_date']}).", ""]
    lines += ["## Interpretation", "", "A positive point estimate alone is not sufficient evidence. If the confidence interval includes zero, the observed improvement may be sampling variation. No model or publication gate is changed by this report. A model change should be adopted only after a new, leakage-safe walk-forward comparison demonstrates a repeatable improvement.", ""]
    (ml / "commodity_forecast_diagnostics.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved: {ml / 'commodity_forecast_diagnostics.md'}")
    print(f"Saved: {ml / 'commodity_forecast_diagnostics.json'}")
    for r in rows:
        print(f"{r['commodity']}: rows={r['prepared_daily_rows']:,}, markets={r['markets']}, "
              f"MAE={r['model_mae_rs_per_quintal']}, baseline={r['no_change_mae_rs_per_quintal']}, "
              f"improvement={r['improvement_pct']}%, published={r['published']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

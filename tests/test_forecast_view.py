import json

from fastapi.testclient import TestClient

from app import main
from app.services import forecast_view

HEADER = ("commodity,district,market,last_report_date,last_modal_price,forecast_for_date,predicted_modal_price,"
          "likely_low_p10,likely_high_p90,expected_change_pct,range_low_80,range_high_80,range_status\n")


def write(ml, rows, withheld=None, report=None):
    ml.mkdir(parents=True, exist_ok=True)
    (ml / "forecasts_publish.csv").write_text(HEADER + rows, encoding="utf-8")
    if withheld:
        (ml / "forecasts_withheld.csv").write_text("commodity,market\n" + withheld, encoding="utf-8")
    if report:
        (ml / "walkforward_report.json").write_text(json.dumps(report), encoding="utf-8")


def test_missing_file_is_reported_not_faked(tmp_path):
    out = forecast_view.load_forecasts(ml_dir=tmp_path)
    assert out["available"] is False and out["rows"] == [] and "predict --publish" in out["reason"]


def test_filters_summary_and_calibrated_range_only(tmp_path):
    write(tmp_path,
          "Wheat,Jaipur,Chomu,2026-12-01,2500,2026-12-08,2550,2400,2700,2.0,2450,2650,calibrated (80%)\n"
          "Wheat,Kota,Kota,2026-12-01,2600,2026-12-08,2574,2400,2800,-1.0,,,no range: too little recent evidence\n"
          "Gram,Jaipur,Chomu,2026-12-01,5000,2026-12-08,5100,4800,5300,2.0,4900,5300,calibrated (80%)\n",
          withheld="Wheat,X\nGram,Y\n",
          report={"by_commodity": {"Wheat": {"decision": "SUPPORTED: beat 'price stays the same'",
                                              "months_beaten": 8, "months_counted": 10, "n": 120,
                                              "mae_a": 80, "mae_b": 90, "improvement_pct": 11.1,
                                              "ci_low_pct": 2.0, "ci_high_pct": 19.0, "verdict": "BETTER"}}})
    out = forecast_view.load_forecasts("Wheat", ml_dir=tmp_path)
    assert [r["market"] for r in out["rows"]] == ["Chomu", "Kota"]
    assert out["rows"][0]["range_low_80"] == 2450 and out["rows"][1]["range_low_80"] is None
    assert out["rows"][1]["range_status"].startswith("no range")
    assert out["summary"][0]["markets"] == 2 and out["summary"][0]["median_change_pct"] == 0.5
    assert out["rows"][0]["forecast_horizon_days"] == 7
    assert out["summary"][0]["latest_input_date"] == "2026-12-01"
    assert out["summary"][0]["forecast_date_start"] == "2026-12-08"
    assert out["summary"][0]["horizon_days_min"] == out["summary"][0]["horizon_days_max"] == 7
    assert out["withheld_count"] == 1 and out["evidence"]["Wheat"]["months_beaten"] == 8
    assert out["evidence"]["Wheat"]["confidence_low_pct"] == 2.0
    assert forecast_view.load_forecasts("Wheat", district="Kota", ml_dir=tmp_path)["rows"][0]["market"] == "Kota"
    assert forecast_view.load_forecasts("wheat", ml_dir=tmp_path)["rows"][0]["market"] == "Chomu"
    crops = {c["commodity"]: c for c in out["crops"]}
    assert crops["Wheat"]["published"] and crops["Wheat"]["months_beaten"] == 8


def test_unsupported_crop_listed_with_evidence(tmp_path):
    write(tmp_path, "Maize,Jaipur,Chomu,2026-12-01,2000,2026-12-08,2040,1900,2100,2.0,,,no range\n",
          report={"by_commodity": {"Maize": {"decision": "SUPPORTED", "months_beaten": 15, "months_counted": 17},
                                   "Wheat": {"decision": "NOT SUPPORTED: no proven edge", "months_beaten": 12,
                                             "months_counted": 17}}})
    crops = {c["commodity"]: c for c in forecast_view.load_forecasts(ml_dir=tmp_path)["crops"]}
    assert crops["Maize"]["published"] is True
    assert crops["Wheat"]["published"] is False and crops["Wheat"]["months_counted"] == 17


def test_endpoint(monkeypatch, tmp_path):
    write(tmp_path, "Wheat,Jaipur,Chomu,2026-12-01,2500,2026-12-08,2550,2400,2700,2.0,,,no range\n")
    monkeypatch.setattr(forecast_view, "ML_DIR", tmp_path)
    c = TestClient(main.app)
    assert c.get("/api/forecast", params={"commodity": "Wheat"}).json()["rows"][0]["predicted_price"] == 2550
    assert c.get("/api/forecast", params={"commodity": "maize"}).json()["rows"] == []
    assert c.get("/api/forecast").json()["available"] is True


def test_pipeline_stops_at_first_failure_and_records_status(tmp_path):
    from app import forecast_jobs as fj
    ran = []

    def runner(module, args, timeout):
        ran.append(args[0])
        return (1, "boom") if args[0] == "walkforward" else (0, "ok")
    st = fj.run_pipeline("monthly", fj.MONTHLY, runner=runner, ml_dir=tmp_path)
    assert ran == ["collect", "prepare-ml", "walkforward"]          # train-final and publish never ran
    assert st["status"] == "failed" and st["failed_step"] == "walkforward"
    saved = json.loads((tmp_path / "forecast_job_status.json").read_text())
    assert saved["failed_step"] == "walkforward"
    ok = fj.run_pipeline("daily", fj.DAILY, runner=lambda m, a, t: (0, "fine"), ml_dir=tmp_path)
    assert ok["status"] == "success" and [s["name"] for s in ok["steps"]] == ["collect", "prepare-ml", "publish"]


def test_all_commodity_evidence_is_exposed_even_when_not_published(tmp_path):
    write(tmp_path, "Bajra,Jaipur,Chomu,2026-12-01,2000,2026-12-08,2020,1900,2100,1.0,,,no range\n",
          report={"by_commodity": {
              "Bajra": {"decision": "SUPPORTED", "months_beaten": 14, "months_counted": 17,
                        "n": 1000, "mae_a": 60, "mae_b": 65, "improvement_pct": 7.7,
                        "ci_low_pct": 2.0, "ci_high_pct": 12.0, "verdict": "BETTER"},
              "Wheat": {"decision": "NOT SUPPORTED", "months_beaten": 12, "months_counted": 17,
                        "n": 2000, "mae_a": 50, "mae_b": 51, "improvement_pct": 1.9,
                        "ci_low_pct": -2.0, "ci_high_pct": 5.0, "verdict": "NOT DISTINGUISHABLE"}}})
    out = forecast_view.load_forecasts(ml_dir=tmp_path)
    crops = {c["commodity"]: c for c in out["crops"]}
    assert crops["Wheat"]["published"] is False
    assert crops["Wheat"]["mae_model"] == 50
    assert crops["Wheat"]["confidence_low_pct"] == -2.0
    assert crops["Bajra"]["published"] is True

import pytest
from fastapi.testclient import TestClient

from app import main
from app.services.csv_store import get_csv_db


@pytest.fixture()
def client(session_factory, monkeypatch):
    def override():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_csv_db] = override
    monkeypatch.setattr(main, "csv_status", lambda: {"available": True})
    # No `with TestClient(...)`, so lifespan/scheduler are not started in tests.
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["historical_csv"] is True


def test_health_degraded_when_db_down(client, monkeypatch):
    def boom():
        raise RuntimeError("CSV unavailable")
    monkeypatch.setattr(main, "csv_status", boom)
    assert client.get("/health").json()["status"] == "degraded"


def test_empty_database_endpoints(client):
    assert client.get("/api/stats").json()["total_records"] == 0


def test_weekly_pdf_endpoint_returns_pdf(client):
    response = client.get("/api/weekly/report.pdf")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF")


def test_filtered_forecast_pdf_endpoint_returns_pdf(client):
    response = client.get("/api/forecast/report.pdf", params={"commodity": "Maize"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF")


def test_csv_data_status_endpoint(client):
    response = client.get("/api/data/status")
    assert response.status_code == 200
    assert response.json()["source"] == "historical CSV files"


def test_live_refresh_endpoints_are_gone(client):
    """The platform is historical-only: nothing can trigger or report a live price fetch."""
    assert client.post("/api/refresh").status_code in (404, 405)
    assert client.get("/api/refresh/status").status_code == 404
    assert client.get("/api/fetch-logs").status_code == 404
    assert client.get("/api/sources").status_code == 404
    assert client.post("/api/history/backfill?date_from=2026-11-01&date_to=2026-11-02").status_code in (404, 405)

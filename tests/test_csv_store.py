from pathlib import Path

import pytest

from app.services.csv_store import PRICE_DIR, csv_status, get_csv_db
from app.models import MandiPrice
from sqlalchemy import func, select


def test_historical_csv_inventory_and_six_commodities():
    if not PRICE_DIR.exists():
        pytest.skip("Historical CSV archive is not included in this checkout")
    status = csv_status()
    assert status["source"] == "historical CSV files"
    assert status["available"] is True
    assert status["records_loaded"] > 0
    assert set(Path(name).stem.rsplit("_", 1)[0].title() for name in status["files_loaded"]) == {
        "Wheat", "Bajra", "Maize", "Mustard", "Soybean", "Gram"
    }
    assert status["rejected_rows"] == 0


def test_csv_index_is_readable_and_contains_maize():
    if not PRICE_DIR.exists():
        pytest.skip("Historical CSV archive is not included in this checkout")
    dependency = get_csv_db()
    db = next(dependency)
    try:
        count = db.scalar(select(func.count(MandiPrice.id)).where(MandiPrice.commodity == "Maize"))
        assert count and count > 0
    finally:
        db.close()
        dependency.close()

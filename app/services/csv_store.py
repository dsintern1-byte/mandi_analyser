"""Read-only CSV-backed analytics store.

Historical CSV files are the system of record. A private in-memory SQLite index is built from
those files at process start so the existing, well-tested SQL aggregation functions can continue
working without a MySQL server or writing back to the historical source files.
Restart the app after adding/replacing historical CSV files to rebuild the index.
"""
from __future__ import annotations

import csv
import logging
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path
from threading import Lock

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .. import models  # register ORM tables
from ..commodities import COMMODITY_NAMES
from ..config import BASE_DIR
from ..database import Base
from .msp import seed_msp
from .validation import make_record_hash, validate_record

logger = logging.getLogger(__name__)
PRICE_DIR = BASE_DIR / "data" / "historical" / "prices"
EXPECTED_FILES = tuple(f"{crop.lower()}_{year}.csv" for crop in COMMODITY_NAMES for year in (2024, 2025, 2026))
_LOCK = Lock()
_ENGINE = None
_SESSION = None
_STATUS: dict = {}


def _build_store():
    global _ENGINE, _SESSION, _STATUS
    with _LOCK:
        if _SESSION is not None:
            return
        engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        loaded = rejected = duplicates = 0
        rejection_reasons = Counter()
        files_seen = []
        missing = []
        with factory() as db:
            for filename in EXPECTED_FILES:
                path = PRICE_DIR / filename
                if not path.is_file():
                    missing.append(filename)
                    continue
                files_seen.append(filename)
                batch = []
                try:
                    with path.open("r", encoding="utf-8-sig", newline="") as fh:
                        for raw in csv.DictReader(fh):
                            clean, reason = validate_record(raw, expected_state="Rajasthan", today=date(2100, 1, 1))
                            if reason:
                                rejected += 1
                                rejection_reasons[reason] += 1
                                continue
                            batch.append({
                                "record_hash": clean["record_hash"],
                                "price_date": clean["price_date"], "state": clean["state"],
                                "district": clean["district"], "market": clean["market"],
                                "commodity": clean["commodity"], "variety": clean["variety"],
                                "grade": clean["grade"], "min_price": clean["min_price"],
                                "max_price": clean["max_price"], "modal_price": clean["modal_price"],
                            })
                            if len(batch) >= 5000:
                                result = db.execute(models.MandiPrice.__table__.insert().prefix_with("OR IGNORE"), batch)
                                duplicates += len(batch) - max(result.rowcount, 0)
                                loaded += max(result.rowcount, 0)
                                batch.clear()
                    if batch:
                        result = db.execute(models.MandiPrice.__table__.insert().prefix_with("OR IGNORE"), batch)
                        duplicates += len(batch) - max(result.rowcount, 0)
                        loaded += max(result.rowcount, 0)
                except (OSError, csv.Error, UnicodeError) as exc:
                    logger.exception("Could not load historical file %s", path)
                    missing.append(f"{filename} (read error: {exc})")
            db.commit()
            try:
                seed_msp(db)
            except Exception:
                db.rollback()
                logger.exception("Could not seed built-in MSP reference rows")
            first, last = db.execute(select(func.min(models.MandiPrice.price_date), func.max(models.MandiPrice.price_date))).one()
            count = db.scalar(select(func.count(models.MandiPrice.id))) or 0
        _ENGINE, _SESSION = engine, factory
        _STATUS = {
            "source": "historical CSV files", "directory": str(PRICE_DIR),
            "files_loaded": files_seen, "missing_files": missing,
            "records_loaded": count, "rejected_rows": rejected,
            "rejection_reasons": dict(rejection_reasons), "duplicate_rows_skipped": duplicates,
            "first_date": first.isoformat() if first else None,
            "latest_date": last.isoformat() if last else None,
            "available": count > 0,
        }
        logger.info("CSV analytics index ready: %s records from %s files; %s rejected, %s duplicate", count, len(files_seen), rejected, duplicates)


def get_csv_db():
    _build_store()
    db: Session = _SESSION()
    try:
        yield db
    finally:
        db.close()


def csv_status() -> dict:
    _build_store()
    return dict(_STATUS)

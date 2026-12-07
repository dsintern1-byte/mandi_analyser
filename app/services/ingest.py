"""Database upsert helpers: de-duplicate by record hash and insert/update prices in MySQL.

No network access happens here. The live fetch/refresh pipeline was removed when MandiLens became a
historical platform; what remains is the shared write path used by `scripts/import_csv.py`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select

from ..models import MandiPrice, RecordSource

logger = logging.getLogger(__name__)

PRICE_FIELDS = ("min_price", "max_price", "modal_price")
CHUNK = 500
# Rows stored before source tracking existed have no RecordSource row. They came from the mirror
# API, so for conflict decisions they rank like the legacy source.
UNTRACKED_PRIORITY = 2


def utcnow() -> datetime:
    """Naive UTC, so every timestamp in the DB is UTC regardless of MySQL server timezone."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _same_price(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return Decimal(str(a)) == Decimal(str(b))


def upsert_prices_detailed(db, rows: list[dict], now: datetime, source: str | None = None,
                           priority: int = 0) -> dict:
    """Insert new rows, update changed prices, record which source reported each row.

    Rules (nothing is ever deleted, nothing is ever replaced by a missing value or a zero):
      * a missing price from the source never overwrites a stored price;
      * a stored missing price may be filled in by any source;
      * when two sources disagree on a stored price, the higher-priority source (lower number)
        wins; a lower-priority source's different price is counted as a conflict and ignored.
    """
    out = {"inserted": 0, "updated": 0, "conflicts": 0, "latest_date": None}
    if not rows:
        return out
    hashes = [r["record_hash"] for r in rows]
    existing: dict[str, MandiPrice] = {}
    for i in range(0, len(hashes), CHUNK):
        stmt = select(MandiPrice).where(MandiPrice.record_hash.in_(hashes[i:i + CHUNK]))
        for obj in db.execute(stmt).scalars():
            existing[obj.record_hash] = obj

    owner: dict[int, int] = {}
    if source is not None and existing:
        ids = [o.id for o in existing.values()]
        for i in range(0, len(ids), CHUNK):
            q = (select(RecordSource.price_id, func.min(RecordSource.priority))
                 .where(RecordSource.price_id.in_(ids[i:i + CHUNK])).group_by(RecordSource.price_id))
            owner.update({pid: pri for pid, pri in db.execute(q)})

    touched: list[MandiPrice] = []
    for row in rows:
        out["latest_date"] = max(filter(None, [out["latest_date"], row["price_date"]]))
        obj = existing.get(row["record_hash"])
        if obj is None:
            obj = MandiPrice(**row, fetched_at=now, updated_at=now)
            db.add(obj)
            out["inserted"] += 1
            touched.append(obj)
            continue
        touched.append(obj)
        rank = owner.get(obj.id, UNTRACKED_PRIORITY)
        may_overwrite = source is None or priority <= rank
        changed = conflict = False
        for f in PRICE_FIELDS:
            new, cur = row[f], getattr(obj, f)
            if new is None or _same_price(cur, new):
                continue                      # never replace a stored price with "missing"
            if cur is None or may_overwrite:  # fill a gap, or the better source wins
                setattr(obj, f, new)
                changed = True
            else:
                conflict = True
        if changed:
            obj.updated_at = now
            out["updated"] += 1
        if conflict:
            out["conflicts"] += 1

    if source is not None:
        db.flush()  # new rows get their ids
        ids = [o.id for o in touched]
        have: dict[int, RecordSource] = {}
        for i in range(0, len(ids), CHUNK):
            q = select(RecordSource).where(RecordSource.source == source,
                                           RecordSource.price_id.in_(ids[i:i + CHUNK]))
            have.update({rs.price_id: rs for rs in db.execute(q).scalars()})
        for obj in touched:
            rs = have.get(obj.id)
            if rs is None:
                db.add(RecordSource(price_id=obj.id, source=source, priority=priority,
                                    first_seen_at=now, last_seen_at=now))
            else:
                rs.last_seen_at = now
        db.flush()  # so a later source in the same refresh sees this attribution (priority checks)
    return out


def upsert_prices(db, rows: list[dict], now: datetime) -> tuple[int, int]:
    """Backwards-compatible wrapper: (inserted, updated)."""
    out = upsert_prices_detailed(db, rows, now)
    return out["inserted"], out["updated"]

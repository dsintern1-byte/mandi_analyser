"""Duplicate handling and price-safety rules of the database write path (no network, no live sources).

These carry over the guarantees that used to be tested through the live refresh pipeline:
  * a record is identified by date + state + district + market + commodity + variety + grade;
  * re-storing the same data creates no duplicates;
  * a missing price is stored as NULL, never 0, and never replaces a stored price;
  * the higher-priority source wins a price conflict;
  * nothing is ever deleted.
"""
from sqlalchemy import func, select

from app.models import MandiPrice, RecordSource
from app.services import ingest
from app.services.validation import validate_record


def rec(market="Anta APMC", commodity="Wheat", modal=2852, date="2026-11-26", **over):
    r = {"date": date, "state": "Rajasthan", "district": "Baran", "market": market,
         "commodity": commodity, "variety": "Other", "grade": "Local",
         "min_price": 2800, "max_price": 2905, "modal_price": modal}
    r.update(over)
    return r


def store(session_factory, raws, source=None, priority=0):
    """Validate raw records exactly as the CSV import does, then upsert them."""
    rows = {}
    for raw in raws:
        row, _reason = validate_record(raw, expected_state="Rajasthan")
        assert row is not None, _reason
        rows[row["record_hash"]] = row
    with session_factory() as s:
        out = ingest.upsert_prices_detailed(s, list(rows.values()), ingest.utcnow(), source=source, priority=priority)
        s.commit()
    return out


def q(session_factory, stmt):
    with session_factory() as s:
        return s.execute(stmt).all()


def modal(session_factory, market="Anta APMC", commodity="Wheat"):
    r = q(session_factory, select(MandiPrice.modal_price).where(MandiPrice.market == market,
                                                                MandiPrice.commodity == commodity))
    return None if r[0][0] is None else float(r[0][0])


def count(session_factory):
    return q(session_factory, select(func.count(MandiPrice.id)))[0][0]


def good():
    return [rec("Anta APMC"), rec("Baran APMC"), rec("Anta APMC", "Mustard", 6000)]


def test_first_store_inserts_everything(session_factory):
    out = store(session_factory, good())
    assert (out["inserted"], out["updated"]) == (3, 0) and count(session_factory) == 3
    assert str(out["latest_date"]) == "2026-11-26"


def test_storing_the_same_data_again_creates_no_duplicates(session_factory):
    store(session_factory, good())
    out = store(session_factory, good())
    assert (out["inserted"], out["updated"]) == (0, 0) and count(session_factory) == 3


def test_duplicate_records_in_one_batch_collapse_to_one_row(session_factory):
    out = store(session_factory, [rec(), rec(), rec()])
    assert out["inserted"] == 1 and count(session_factory) == 1


def test_changed_price_updates_the_existing_row(session_factory):
    store(session_factory, good())
    out = store(session_factory, [rec("Anta APMC", modal=2900)])
    assert (out["inserted"], out["updated"]) == (0, 1) and modal(session_factory) == 2900.0


def test_a_new_date_is_stored_as_history_not_an_overwrite(session_factory):
    store(session_factory, good())
    store(session_factory, [rec("Anta APMC", date="2026-11-27", modal=2870)])
    assert count(session_factory) == 4


def test_higher_priority_source_wins_a_price_conflict(session_factory):
    store(session_factory, [rec(modal=2800)], source="a", priority=0)
    out = store(session_factory, [rec(modal=2900)], source="b", priority=1)
    assert modal(session_factory) == 2800.0 and out["conflicts"] == 1 and out["updated"] == 0


def test_lower_priority_cannot_overwrite_but_a_better_source_corrects_it(session_factory):
    store(session_factory, [rec(modal=2900)], source="b", priority=1)
    out = store(session_factory, [rec(modal=2800)], source="a", priority=0)
    assert out["updated"] == 1 and modal(session_factory) == 2800.0
    store(session_factory, [rec(modal=2950)], source="b", priority=1)
    assert modal(session_factory) == 2800.0


def test_missing_prices_never_replace_stored_prices_and_are_never_zero(session_factory):
    store(session_factory, [rec(modal=2800)])
    cols = select(MandiPrice.min_price, MandiPrice.max_price, MandiPrice.modal_price)
    before = [float(x) for x in q(session_factory, cols)[0]]
    store(session_factory, [rec(modal=2800, min_price="NA", max_price=None)])   # same record, two prices missing
    after = [float(x) for x in q(session_factory, cols)[0]]
    assert after == before and 0.0 not in after


def test_a_missing_price_is_stored_as_null_never_zero_and_can_be_filled_later(session_factory):
    store(session_factory, [rec(modal="NA")])
    assert modal(session_factory) is None
    store(session_factory, [rec(modal=2800)])
    assert modal(session_factory) == 2800.0


def test_no_zero_price_ever_appears(session_factory):
    store(session_factory, [rec(f"M{i}", c, 2500 + i, min_price="N/A")
                            for i, c in enumerate(["Wheat", "Mustard", "Bajra", "Soybean", "Gram"])])
    assert q(session_factory, select(func.count(MandiPrice.id)).where(MandiPrice.min_price == 0))[0][0] == 0


def test_existing_records_are_never_deleted_by_later_stores(session_factory):
    store(session_factory, good())
    ids = {r[0] for r in q(session_factory, select(MandiPrice.id))}
    store(session_factory, [rec("Other APMC")])
    store(session_factory, [rec("Anta APMC", modal=2999)])
    assert ids <= {r[0] for r in q(session_factory, select(MandiPrice.id))}


def test_source_tracking_is_recorded_once_per_record_and_source(session_factory):
    store(session_factory, good(), source="a", priority=0)
    store(session_factory, good(), source="a", priority=0)
    assert q(session_factory, select(func.count(RecordSource.id)))[0][0] == 3
    rs = q(session_factory, select(RecordSource))[0][0]
    assert rs.source == "a" and rs.priority == 0 and rs.first_seen_at <= rs.last_seen_at


def test_a_record_with_no_prices_at_all_is_rejected_by_validation():
    row, reason = validate_record(rec(modal="", min_price="NA", max_price=None), expected_state="Rajasthan")
    assert row is None and "no prices" in reason

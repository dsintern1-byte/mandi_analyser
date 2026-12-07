from datetime import date, datetime

from sqlalchemy import (
    BigInteger, CHAR, Date, DateTime, Index, Integer, Numeric, String,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

# BigInteger autoincrement PKs don't work on SQLite; this variant keeps tests simple.
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


class MandiPrice(Base):
    __tablename__ = "mandi_prices"
    __table_args__ = (
        UniqueConstraint("record_hash", name="uq_record_hash"),
        Index("ix_commodity_date", "commodity", "price_date"),
        Index("ix_district_date", "district", "price_date"),
        Index("ix_market_date", "market", "price_date"),
        Index("ix_price_date", "price_date"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    record_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    price_date: Mapped[date] = mapped_column(Date, nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    district: Mapped[str] = mapped_column(String(150), nullable=False)
    market: Mapped[str] = mapped_column(String(200), nullable=False)
    commodity: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    grade: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    min_price: Mapped[float | None] = mapped_column(Numeric(10, 2))
    max_price: Mapped[float | None] = mapped_column(Numeric(10, 2))
    modal_price: Mapped[float | None] = mapped_column(Numeric(10, 2))
    fetched_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class MspRate(Base):
    """Government Minimum Support Price (Rs/quintal) for one commodity and marketing season.

    Rows are editable data: when a new MSP is announced, insert a row (see README) - no code change.
    """
    __tablename__ = "msp_rates"
    __table_args__ = (
        UniqueConstraint("commodity", "season", name="uq_msp_commodity_season"),
        Index("ix_msp_commodity_from", "commodity", "applies_from"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    commodity: Mapped[str] = mapped_column(String(100), nullable=False)
    season: Mapped[str] = mapped_column(String(20), nullable=False)       # e.g. "RMS 2026-27"
    applies_from: Mapped[date] = mapped_column(Date, nullable=False)
    applies_to: Mapped[date] = mapped_column(Date, nullable=False)
    msp: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    source: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class RecordSource(Base):
    """Which source(s) reported a price record. Additive: mandi_prices itself is unchanged.

    Rows from before the upgrade have no RecordSource row and count as 'untracked (legacy)'.
    """
    __tablename__ = "record_sources"
    __table_args__ = (
        UniqueConstraint("price_id", "source", name="uq_record_source"),
        Index("ix_record_source_source", "source"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    # No FOREIGN KEY on purpose: mandi_prices.id is BIGINT UNSIGNED in sql/schema.sql and MySQL rejects a
    # signed->unsigned FK. Rows are never deleted, so integrity is kept by the application.
    price_id: Mapped[int] = mapped_column(BigIntPK, nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

"""SQLAlchemy metadata and an in-memory compatibility session.

The production dashboard does not use a persistent SQL database. Historical CSV files are the
source of truth; app.services.csv_store builds a separate read-only SQLite index from them.
This module remains for ORM metadata, tests and legacy import scripts only.
"""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


engine = create_engine(
    "sqlite+pysqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """Compatibility dependency for isolated tests and legacy scripts; not used by dashboard routes."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_connection() -> None:
    """Check the local compatibility engine (not a production data source)."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))

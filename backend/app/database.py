from collections.abc import Iterator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import get_settings

_url = get_settings().database_url

if _url.startswith("sqlite"):
    # SQLite is only used for tests and quick local runs.
    engine = create_engine(
        _url, connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
else:
    engine = create_engine(_url, pool_pre_ping=True)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def upgrade_schema(bind=None) -> None:
    """Add columns introduced after the first release (create_all never alters existing tables).

    Idempotent and safe on SQLite and PostgreSQL. Existing rows were all made by v1.
    """
    bind = bind or engine
    insp = inspect(bind)
    if "predictions" not in insp.get_table_names():
        return
    have = {c["name"] for c in insp.get_columns("predictions")}
    with bind.begin() as conn:
        if "model" not in have:
            conn.execute(text("ALTER TABLE predictions ADD COLUMN model VARCHAR(16) NOT NULL DEFAULT 'v1'"))
        if "method" not in have:
            conn.execute(text("ALTER TABLE predictions ADD COLUMN method VARCHAR(32)"))

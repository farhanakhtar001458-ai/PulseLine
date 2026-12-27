from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

settings = get_settings()

connect_args = {"check_same_thread": False} if settings.is_sqlite else {}
# Use the installed psycopg v3 driver when DATABASE_URL uses the generic
# PostgreSQL scheme (postgresql://), which SQLAlchemy otherwise maps to psycopg2.
database_url = settings.database_url
if not settings.is_sqlite:
    parsed_url = make_url(database_url)
    if parsed_url.drivername in ("postgresql", "postgres"):
        database_url = parsed_url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)

engine = create_engine(
    database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)

if settings.is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - driver hook
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create missing tables for first-run development and tests.

    This is schema bootstrapping, not a migration system: there is no Alembic setup in
    this repository yet, and `create_all` does not alter existing columns. Add Alembic
    (or another migration tool) before the first production schema change. Nothing in
    this application ever drops an existing table.
    """
    from app import models  # noqa: F401  (register mappers)

    Base.metadata.create_all(bind=engine)

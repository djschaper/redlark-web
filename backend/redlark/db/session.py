from __future__ import annotations

from datetime import date

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from .models import Base


def make_engine(url: str) -> Engine:
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, pool_pre_ping=True, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return engine


def make_sessionmaker(engine: Engine) -> sessionmaker:
    return sessionmaker(engine, expire_on_commit=False)


def create_all(engine: Engine) -> None:
    """Create tables directly (SQLite desktop libraries & tests). Hosted Postgres uses Alembic."""
    Base.metadata.create_all(engine)
    _add_set_dates(engine)
    _add_user_disabled(engine)
    _add_account_columns(engine)
    _add_email_change_column(engine)


def _add_email_change_column(engine: Engine) -> None:
    """email_tokens.new_email (migration 0009), for a SQLite database made by an older ``create_all``."""
    if "new_email" in {c["name"] for c in inspect(engine).get_columns("email_tokens")}:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE email_tokens ADD COLUMN new_email VARCHAR(255)"))


def _add_user_disabled(engine: Engine) -> None:
    """A database made before accounts could be turned off gets the column (as migration 0007 does)."""
    if "disabled_at" in {c["name"] for c in inspect(engine).get_columns("users")}:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users ADD COLUMN disabled_at TIMESTAMP"))


def _add_account_columns(engine: Engine) -> None:
    """Columns added by migration 0008, for a SQLite database made by an older ``create_all``:
    existing accounts count as confirmed, and organizations get the server's default storage cap."""
    insp = inspect(engine)
    users = {c["name"] for c in insp.get_columns("users")}
    orgs = {c["name"] for c in insp.get_columns("organizations")}
    if "email_verified_at" in users and "storage_limit_mb" in orgs:
        return
    with engine.begin() as conn:
        if "email_verified_at" not in users:
            conn.execute(text("ALTER TABLE users ADD COLUMN email_verified_at DATETIME"))
            conn.execute(text("UPDATE users SET email_verified_at = created_at"))
        if "storage_limit_mb" not in orgs:
            conn.execute(text("ALTER TABLE organizations ADD COLUMN storage_limit_mb INTEGER"))


def _add_set_dates(engine: Engine) -> None:
    """A library made before sets had their own date gets the column (``create_all`` only adds
    tables), and sets named like '2026-12-20 ...' get that date (as migration 0004 does)."""
    if "set_date" in {c["name"] for c in inspect(engine).get_columns("sets")}:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE sets ADD COLUMN set_date VARCHAR(10) NOT NULL DEFAULT ''"))
        for set_id, name in conn.execute(text("SELECT id, name FROM sets")).all():
            try:
                d = date.fromisoformat((name or "").strip()[:10]).isoformat()
            except ValueError:
                continue
            conn.execute(text("UPDATE sets SET set_date = :d WHERE id = :id"), {"d": d, "id": set_id})

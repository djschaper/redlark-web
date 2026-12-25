"""sets get their own date

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-25 23:45:00

Existing sets named like '2026-12-20' (optionally followed by more text) get that date. Others are
left without one until someone opens the set and picks a date.
"""

from datetime import date

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _date_in(name: str) -> str:
    try:
        return date.fromisoformat((name or "").strip()[:10]).isoformat()
    except ValueError:
        return ""


def upgrade() -> None:
    # A SQLite database that `redlark serve` already brought up to date has the column (db/session.py).
    if "set_date" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("sets")}:
        op.add_column("sets", sa.Column("set_date", sa.String(length=10), nullable=False, server_default=""))
    conn = op.get_bind()
    sets = sa.table("sets", sa.column("id", sa.String), sa.column("name", sa.String), sa.column("set_date", sa.String))
    for set_id, name in conn.execute(sa.select(sets.c.id, sets.c.name)).all():
        if d := _date_in(name):
            conn.execute(sa.update(sets).where(sets.c.id == set_id).values(set_date=d))


def downgrade() -> None:
    op.drop_column("sets", "set_date")

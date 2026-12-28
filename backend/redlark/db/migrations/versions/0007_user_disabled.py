"""site admins can turn an account off

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-28 18:30:00

Adds users.disabled_at (empty for every existing account, so nothing changes until an admin uses it).
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A SQLite database that `redlark serve` already brought up to date has the column (db/session.py).
    if "disabled_at" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}:
        op.add_column("users", sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "disabled_at")

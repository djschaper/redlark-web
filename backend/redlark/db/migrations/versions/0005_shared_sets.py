"""a home for each organization's sets made with "All libraries" picked

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-26 15:00:00

Adds the org_shared_sets table only. The hidden library it points at is made the first time
someone in the organization picks "All libraries", so existing data is unchanged.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A SQLite database that `redlark serve` already brought up to date has the table (create_all).
    if "org_shared_sets" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "org_shared_sets",
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("library_id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["library_id"], ["libraries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("org_id"),
        sa.UniqueConstraint("library_id"),
    )


def downgrade() -> None:
    # Drops the link only; the hidden libraries and their sets stay until deleted.
    op.drop_table("org_shared_sets")

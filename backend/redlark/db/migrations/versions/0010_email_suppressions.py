"""addresses Redlark no longer emails

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-29 16:00:00

Adds the email_suppressions table: addresses Amazon SES reported as bouncing for good or as
complaining (marking a Redlark email as spam). Existing data is unchanged.
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A SQLite database that `redlark serve` already brought up to date has the table (create_all).
    if "email_suppressions" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "email_suppressions",
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=False),
        sa.Column("detail", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("email"),
    )


def downgrade() -> None:
    op.drop_table("email_suppressions")

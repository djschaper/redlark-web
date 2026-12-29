"""changing your sign-in email

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29 15:00:00

Adds email_tokens.new_email: the address an "email_change" link (sent to that address) switches
the account to when it's opened.
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A SQLite database that `redlark serve` already brought up to date has it (create_all).
    if "new_email" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("email_tokens")}:
        with op.batch_alter_table("email_tokens") as b:
            b.add_column(sa.Column("new_email", sa.String(length=255), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("email_tokens") as b:
        b.drop_column("new_email")

"""email confirmation, password reset links and per-organization storage caps

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-28 18:30:00

Adds users.email_verified_at (existing accounts count as confirmed, from when they were made),
the email_tokens table for single-use links sent by email, and organizations.storage_limit_mb
(NULL: the server's default cap).
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # A SQLite database that `redlark serve` already brought up to date has these (create_all).
    if "email_verified_at" not in _columns("users"):
        with op.batch_alter_table("users") as b:
            b.add_column(sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
        op.execute("UPDATE users SET email_verified_at = created_at")
    if "storage_limit_mb" not in _columns("organizations"):
        with op.batch_alter_table("organizations") as b:
            b.add_column(sa.Column("storage_limit_mb", sa.Integer(), nullable=True))
    if "email_tokens" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "email_tokens",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=36), nullable=False),
            sa.Column("purpose", sa.String(length=16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("token_hash"),
        )
        with op.batch_alter_table("email_tokens") as b:
            b.create_index(b.f("ix_email_tokens_user_id"), ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_table("email_tokens")
    with op.batch_alter_table("organizations") as b:
        b.drop_column("storage_limit_mb")
    with op.batch_alter_table("users") as b:
        b.drop_column("email_verified_at")

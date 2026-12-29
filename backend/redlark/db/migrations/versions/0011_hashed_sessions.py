"""sessions kept by the hash of their token

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-29 17:00:00

user_sessions.token now holds the SHA-256 (64 hex characters) of the session token instead of the
token itself, so a copy of the database can't be used to sign in. Existing sessions are converted
in place, so nobody is signed out.
"""

import hashlib

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    sessions = sa.table("user_sessions", sa.column("token", sa.String(64)))
    tokens = [row[0] for row in bind.execute(sa.select(sessions.c.token))]
    for token in tokens:
        # Tokens are 43 characters (token_urlsafe(32)); a 64-character value is already a hash.
        if len(token) == 64:
            continue
        bind.execute(
            sessions.update()
            .where(sessions.c.token == token)
            .values(token=hashlib.sha256(token.encode()).hexdigest())
        )


def downgrade() -> None:
    # Hashes can't be turned back into tokens: everyone signs in again.
    op.execute("DELETE FROM user_sessions")

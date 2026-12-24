"""organizations, people, teams and set rosters

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24 05:30:00

Existing data: every library goes into one organization, every user joins it, and users who were
site admins or owned a library become its owners. Library memberships and roles are unchanged.
"""

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "org_members",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "user_id"),
    )
    with op.batch_alter_table("org_members") as b:
        b.create_index(b.f("ix_org_members_org_id"), ["org_id"], unique=False)
        b.create_index(b.f("ix_org_members_user_id"), ["user_id"], unique=False)
    op.create_table(
        "org_libraries",
        sa.Column("library_id", sa.String(length=36), nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["library_id"], ["libraries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("library_id"),
    )
    with op.batch_alter_table("org_libraries") as b:
        b.create_index(b.f("ix_org_libraries_org_id"), ["org_id"], unique=False)
    op.create_table(
        "people",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("org_id", "user_id"),
    )
    with op.batch_alter_table("people") as b:
        b.create_index(b.f("ix_people_org_id"), ["org_id"], unique=False)
    op.create_table(
        "teams",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("teams") as b:
        b.create_index(b.f("ix_teams_org_id"), ["org_id"], unique=False)
    op.create_table(
        "team_members",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("team_id", sa.String(length=36), nullable=False),
        sa.Column("person_id", sa.String(length=36), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("team_id", "person_id"),
    )
    with op.batch_alter_table("team_members") as b:
        b.create_index(b.f("ix_team_members_team_id"), ["team_id"], unique=False)
        b.create_index(b.f("ix_team_members_person_id"), ["person_id"], unique=False)
    op.create_table(
        "set_rosters",
        sa.Column("set_id", sa.String(length=36), nullable=False),
        sa.Column("team_id", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["set_id"], ["sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("set_id"),
    )
    op.create_table(
        "set_roster_members",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("set_id", sa.String(length=36), nullable=False),
        sa.Column("person_id", sa.String(length=36), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["person_id"], ["people.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["set_id"], ["sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("set_id", "person_id"),
    )
    with op.batch_alter_table("set_roster_members") as b:
        b.create_index(b.f("ix_set_roster_members_set_id"), ["set_id"], unique=False)
        b.create_index(b.f("ix_set_roster_members_person_id"), ["person_id"], unique=False)

    _adopt_existing_data()


def _adopt_existing_data() -> None:
    conn = op.get_bind()
    libraries = conn.execute(sa.text("SELECT id FROM libraries")).scalars().all()
    users = conn.execute(sa.text("SELECT id, name, email, is_admin FROM users ORDER BY created_at")).all()
    if not libraries and not users:
        return
    owner_ids = set(
        conn.execute(sa.text("SELECT DISTINCT user_id FROM memberships WHERE role = 'owner'")).scalars().all()
    )
    owner_ids |= {u.id for u in users if u.is_admin}
    first_owner = next((u for u in users if u.id in owner_ids), users[0] if users else None)
    name = f"{first_owner.name}'s organization" if first_owner and first_owner.name else "My organization"
    now = datetime.now(UTC)
    org_id = str(uuid.uuid4())
    conn.execute(
        sa.text("INSERT INTO organizations (id, name, created_at) VALUES (:id, :name, :at)"),
        {"id": org_id, "name": name, "at": now},
    )
    for lib_id in libraries:
        conn.execute(
            sa.text("INSERT INTO org_libraries (library_id, org_id) VALUES (:lib, :org)"),
            {"lib": lib_id, "org": org_id},
        )
    for u in users:
        conn.execute(
            sa.text("INSERT INTO org_members (org_id, user_id, role) VALUES (:org, :user, :role)"),
            {"org": org_id, "user": u.id, "role": "owner" if u.id in owner_ids else "member"},
        )
        conn.execute(
            sa.text("INSERT INTO people (id, org_id, name, user_id, created_at) VALUES (:id, :org, :name, :user, :at)"),
            {"id": str(uuid.uuid4()), "org": org_id, "name": u.name or u.email, "user": u.id, "at": now},
        )


def downgrade() -> None:
    for table in (
        "set_roster_members",
        "set_rosters",
        "team_members",
        "teams",
        "people",
        "org_libraries",
        "org_members",
        "organizations",
    ):
        op.drop_table(table)

"""SQLAlchemy models. Used by Postgres when hosted and SQLite for offline desktop libraries."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Set when a site admin turns the account off: it can't sign in, and its sessions end.
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)
    # When the person confirmed their email address. NULL only for an account made by sign-up while
    # email is set up, until its owner opens the confirmation link (it can't sign in until then).
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    memberships: Mapped[list[Membership]] = relationship(back_populates="user", cascade="all, delete-orphan")
    org_memberships: Mapped[list[OrgMember]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    __tablename__ = "user_sessions"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EmailToken(Base):
    """A single-use link sent by email: confirm an account ("verify"), reset a password ("reset") or
    switch the account to a new sign-in email ("email_change", sent to the new address).
    Only a hash of the token is kept, so the table alone can't be used to open the links."""

    __tablename__ = "email_tokens"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # "email_change" links only: the address the account switches to when the link is opened.
    new_email: Mapped[str | None] = mapped_column(String(255), nullable=True, default=None)


class Library(Base):
    __tablename__ = "libraries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255))
    set_song_path: Mapped[str] = mapped_column(String(255), default="/")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    memberships: Mapped[list[Membership]] = relationship(back_populates="library", cascade="all, delete-orphan")


ROLES = ("viewer", "editor", "owner")


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "library_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    library_id: Mapped[str] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="viewer")

    user: Mapped[User] = relationship(back_populates="memberships")
    library: Mapped[Library] = relationship(back_populates="memberships")


class SongRow(Base):
    __tablename__ = "songs"
    __table_args__ = (UniqueConstraint("library_id", "uuid"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    library_id: Mapped[str] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"), index=True)
    uuid: Mapped[str] = mapped_column(String(36), index=True)
    title: Mapped[str] = mapped_column(String(255), index=True)
    author: Mapped[str] = mapped_column(String(500), default="")
    copyright: Mapped[str] = mapped_column(Text, default="")
    ccli: Mapped[str] = mapped_column(String(32), default="")
    key: Mapped[str] = mapped_column(String(8), default="")
    tempo: Mapped[str] = mapped_column(String(16), default="")
    time_sig: Mapped[str] = mapped_column(String(16), default="")
    capo: Mapped[str] = mapped_column(String(8), default="")
    link_youtube: Mapped[str] = mapped_column(String(500), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    lyrics: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    field_order: Mapped[list] = mapped_column(JSON, default=list)
    last_modified: Mapped[str] = mapped_column(String(40), default="")


class SetRow(Base):
    __tablename__ = "sets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    library_id: Mapped[str] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    last_modified: Mapped[str] = mapped_column(String(40), default="")
    # The day the set is for (YYYY-MM-DD), or "" for an old set with none. The name defaults to it.
    set_date: Mapped[str] = mapped_column(String(10), default="", server_default="")

    items: Mapped[list[SetItemRow]] = relationship(
        back_populates="set", cascade="all, delete-orphan", order_by="SetItemRow.position"
    )


class SetItemRow(Base):
    __tablename__ = "set_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    set_id: Mapped[str] = mapped_column(ForeignKey("sets.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    song_id: Mapped[str | None] = mapped_column(ForeignKey("songs.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    key: Mapped[str] = mapped_column(String(8), default="")
    type: Mapped[str] = mapped_column(String(32), default="song")
    attrs: Mapped[dict] = mapped_column(JSON, default=dict)

    set: Mapped[SetRow] = relationship(back_populates="items")


class AttachmentRow(Base):
    """An audio or PDF file on a song. The bytes live on disk (see storage/sql.py); a delete only sets
    ``deleted_at`` and removes the bytes, so the row can tell a later sync that the file went away."""

    __tablename__ = "attachments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    library_id: Mapped[str] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"), index=True)
    song_id: Mapped[str] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    filename: Mapped[str] = mapped_column(String(255))
    label: Mapped[str] = mapped_column(String(255), default="")
    content_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    storage_key: Mapped[str] = mapped_column(String(255))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default="")
    updated_at: Mapped[str] = mapped_column(String(40), default="")
    deleted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


# ---------------------------------------------------------------- organizations, people and teams
#
# An organization groups people and libraries. Each library belongs to one organization through
# ``org_libraries`` (a link table rather than a column, so desktop SQLite libraries made by
# ``create_all`` keep working without a migration). ``people`` are everyone who can be put on a
# team or a set's roster: org members with an account have a person row linked to their user,
# and name-only people (no login) have ``user_id`` NULL.

ORG_ROLES = ("member", "admin", "owner")


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Song file space for this organization in MB, if not the server's default (0 = no cap).
    storage_limit_mb: Mapped[int | None] = mapped_column(Integer, nullable=True)

    members: Mapped[list[OrgMember]] = relationship(back_populates="org", cascade="all, delete-orphan")


class OrgMember(Base):
    __tablename__ = "org_members"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="member")

    org: Mapped[Organization] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="org_memberships")


class OrgLibrary(Base):
    __tablename__ = "org_libraries"
    library_id: Mapped[str] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)


class OrgSharedSets(Base):
    """The hidden library that holds an organization's sets made with "All libraries" picked. It has
    no songs of its own: its sets point at songs where they are, in the org's other libraries."""

    __tablename__ = "org_shared_sets"
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    library_id: Mapped[str] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"), unique=True)


class Person(Base):
    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    members: Mapped[list[TeamMember]] = relationship(cascade="all, delete-orphan", order_by="TeamMember.position")


class TeamMember(Base):
    __tablename__ = "team_members"
    __table_args__ = (UniqueConstraint("team_id", "person_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class SetRoster(Base):
    """Which preset team a set's roster started from (the roster itself is in ``set_roster_members``)."""

    __tablename__ = "set_rosters"
    set_id: Mapped[str] = mapped_column(ForeignKey("sets.id", ondelete="CASCADE"), primary_key=True)
    team_id: Mapped[str | None] = mapped_column(ForeignKey("teams.id", ondelete="SET NULL"), nullable=True)


class SetRosterMember(Base):
    __tablename__ = "set_roster_members"
    __table_args__ = (UniqueConstraint("set_id", "person_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    set_id: Mapped[str] = mapped_column(ForeignKey("sets.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[str] = mapped_column(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------- feedback

FEEDBACK_KINDS = ("bug", "idea", "question", "other")


class Feedback(Base):
    """A message sent from the app's Send feedback form. Site admins read them on the Feedback page.
    It goes with its sender's account: deleting the account deletes what they sent."""

    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="other")
    message: Mapped[str] = mapped_column(Text)
    # Where in the app it was sent from, which version, and the browser, to help reproduce a bug.
    page: Mapped[str] = mapped_column(String(500), default="")
    app_version: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship()


class EmailSuppression(Base):
    """An address Redlark no longer emails, because Amazon SES reported that mail to it bounced for
    good (it doesn't exist) or that someone marked a Redlark email as spam. Sending to such addresses
    again would hurt Redlark's standing with SES. Site admins can allow one again on the Admin page."""

    __tablename__ = "email_suppressions"
    email: Mapped[str] = mapped_column(String(255), primary_key=True)
    reason: Mapped[str] = mapped_column(String(16))  # "bounce" or "complaint"
    detail: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

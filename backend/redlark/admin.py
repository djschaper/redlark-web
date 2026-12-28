"""Site admin tools: accounts and organizations across the whole hosted app.

Shared by the admin page (api/admin.py), the command line (cli.py) and tests. ``delete_account``
and the CLI's delete-user go through accounts.delete_account, the same code as "Delete my account",
so every way of deleting an account removes the same things.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import accounts, orgs
from .auth import create_user
from .db.models import (
    AttachmentRow,
    Library,
    Membership,
    Organization,
    OrgLibrary,
    OrgMember,
    SetRow,
    SongRow,
    User,
    UserSession,
)


class AdminError(ValueError):
    pass


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


# ---------------------------------------------------------------- listing


def user_rows(db: Session) -> list[dict]:
    """Every account, newest first, with its organizations and some idea of how much it's used."""
    org_names = {o.id: o.name for o in db.scalars(select(Organization))}
    org_roles: dict[str, list[dict]] = {}
    for user_id, org_id, role in db.execute(select(OrgMember.user_id, OrgMember.org_id, OrgMember.role)).all():
        org_roles.setdefault(user_id, []).append({"id": org_id, "name": org_names.get(org_id, ""), "role": role})
    lib_counts = dict(db.execute(select(Membership.user_id, func.count()).group_by(Membership.user_id)).all())
    # Sessions are kept until they expire, so the newest one is when they last signed in.
    last_in = dict(
        db.execute(select(UserSession.user_id, func.max(UserSession.created_at)).group_by(UserSession.user_id)).all()
    )
    users = db.scalars(select(User).order_by(User.created_at.desc(), User.email)).all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "is_admin": u.is_admin,
            "disabled": u.disabled_at is not None,
            "created_at": _iso(u.created_at),
            "last_sign_in": _iso(last_in.get(u.id)),
            "libraries": lib_counts.get(u.id, 0),
            "orgs": sorted(org_roles.get(u.id, []), key=lambda o: o["name"].lower()),
        }
        for u in users
    ]


def org_rows(db: Session) -> list[dict]:
    """Every organization, newest first, with its members, libraries and what's in them."""
    hidden = orgs.shared_sets_library_ids(db)
    lib_org = {lib: org for lib, org in db.execute(select(OrgLibrary.library_id, OrgLibrary.org_id)).all()}

    def per_org(rows) -> dict[str, int]:
        out: dict[str, int] = {}
        for lib_id, n in rows:
            org_id = lib_org.get(lib_id)
            if org_id:
                out[org_id] = out.get(org_id, 0) + (n or 0)
        return out

    songs = per_org(db.execute(select(SongRow.library_id, func.count()).group_by(SongRow.library_id)).all())
    sets = per_org(db.execute(select(SetRow.library_id, func.count()).group_by(SetRow.library_id)).all())
    storage = per_org(
        db.execute(
            select(AttachmentRow.library_id, func.sum(AttachmentRow.size_bytes))
            .where(AttachmentRow.deleted_at.is_(None))
            .group_by(AttachmentRow.library_id)
        ).all()
    )
    libraries: dict[str, list[dict]] = {}
    for lib in db.scalars(select(Library).order_by(Library.name)):
        org_id = lib_org.get(lib.id)
        if org_id and lib.id not in hidden:
            libraries.setdefault(org_id, []).append({"id": lib.id, "name": lib.name})
    members: dict[str, list[dict]] = {}
    for u, org_id, role in db.execute(
        select(User, OrgMember.org_id, OrgMember.role).join(OrgMember).order_by(User.email)
    ).all():
        members.setdefault(org_id, []).append({"id": u.id, "email": u.email, "name": u.name, "role": role})
    return [
        {
            "id": o.id,
            "name": o.name,
            "created_at": _iso(o.created_at),
            "members": members.get(o.id, []),
            "libraries": libraries.get(o.id, []),
            "songs": songs.get(o.id, 0),
            "sets": sets.get(o.id, 0),
            "storage_bytes": storage.get(o.id, 0),
        }
        for o in db.scalars(select(Organization).order_by(Organization.created_at.desc(), Organization.name))
    ]


# ---------------------------------------------------------------- creating and changing accounts


def create_account(
    db: Session,
    email: str,
    password: str,
    name: str = "",
    *,
    org_name: str = "",
    library_name: str = "",
    is_admin: bool = False,
) -> tuple[User, Organization | None]:
    """A new account. With an organization or library name, it also gets its own new organization,
    with the account as owner, and a first library in it (like `redlark create-user --library`)."""
    try:
        user = create_user(db, email, password, name.strip(), is_admin=is_admin)
    except ValueError as exc:
        raise AdminError(str(exc)) from exc
    org = None
    if org_name.strip() or library_name.strip():
        org = orgs.create_org(db, org_name.strip() or f"{user.name}'s organization", user)
        orgs.create_library(db, org.id, library_name.strip() or org.name, user)
    db.flush()
    return user, org


def get_user(db: Session, user_id: str) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AdminError("No account with that id")
    return user


def _other_active_admins(db: Session, user: User) -> int:
    return (
        db.scalar(select(func.count()).where(User.is_admin.is_(True), User.disabled_at.is_(None), User.id != user.id))
        or 0
    )


def set_disabled(db: Session, user: User, disabled: bool, *, by: User | None = None) -> None:
    """Turn an account off (it can't sign in, and is signed out everywhere) or back on."""
    if disabled:
        if by is not None and by.id == user.id:
            raise AdminError("You can't turn off your own account")
        if user.is_admin and not _other_active_admins(db, user):
            raise AdminError("Redlark needs at least one site admin who can sign in")
        if user.disabled_at is None:
            user.disabled_at = datetime.now(UTC)
        db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    else:
        user.disabled_at = None
    db.flush()


def set_admin(db: Session, user: User, is_admin: bool, *, by: User | None = None) -> None:
    if not is_admin and user.is_admin:
        if by is not None and by.id == user.id:
            raise AdminError("You can't remove your own site admin access")
        if not _other_active_admins(db, user):
            raise AdminError("Redlark needs at least one site admin")
    user.is_admin = is_admin
    db.flush()


def add_to_org(db: Session, org_id: str, user: User, role: str = "member") -> None:
    if db.get(Organization, org_id) is None:
        raise AdminError("No organization with that id")
    try:
        orgs.add_org_member(db, org_id, user, role)
    except orgs.OrgError as exc:
        raise AdminError(str(exc)) from exc


# ---------------------------------------------------------------- deleting


@dataclass
class DeletePlan:
    """What deleting an account would do: organizations that go with it (it's their only member),
    organizations it leaves, and any it can't leave because it's their only owner."""

    delete_orgs: list[Organization] = field(default_factory=list)
    leave_orgs: list[Organization] = field(default_factory=list)
    blocked_by: list[Organization] = field(default_factory=list)
    # Filled in by delete_account: libraries deleted with their organizations, whose files can go
    # (accounts.remove_library_files) once the change is committed.
    deleted_library_ids: list[str] = field(default_factory=list)

    def out(self) -> dict:
        return {
            "delete_orgs": [{"id": o.id, "name": o.name} for o in self.delete_orgs],
            "leave_orgs": [{"id": o.id, "name": o.name} for o in self.leave_orgs],
            "blocked_by": [{"id": o.id, "name": o.name} for o in self.blocked_by],
        }


def plan_delete(db: Session, user: User) -> DeletePlan:
    plan = DeletePlan()
    for m in db.scalars(select(OrgMember).where(OrgMember.user_id == user.id)).all():
        org = db.get(Organization, m.org_id)
        assert org is not None
        others = (
            db.execute(select(OrgMember.role).where(OrgMember.org_id == org.id, OrgMember.user_id != user.id))
            .scalars()
            .all()
        )
        if not others:
            plan.delete_orgs.append(org)
        elif m.role == "owner" and "owner" not in others:
            plan.blocked_by.append(org)
        else:
            plan.leave_orgs.append(org)
    return plan


def delete_account(db: Session, user: User, *, by: User | None = None) -> DeletePlan:
    """Delete an account for good, from the admin page or the CLI (``by`` is the admin, if any).

    The deleting itself is accounts.delete_account, shared with "Delete my account": organizations
    where it's the only member go with their libraries; it leaves the others and stays on their past
    set rosters as a name only. It's refused while it's the only owner of an organization others
    use. The caller commits, then calls accounts.remove_library_files with deleted_library_ids.
    """
    if by is not None and by.id == user.id:
        raise AdminError("You can't delete your own account from the admin page")
    if user.is_admin and not _other_active_admins(db, user):
        raise AdminError("Redlark needs at least one site admin")
    plan = plan_delete(db, user)
    if plan.blocked_by:
        names = ", ".join(o.name for o in plan.blocked_by)
        raise AdminError(f"{user.email} is the only owner of {names}. Make someone else an owner first.")
    try:
        plan.deleted_library_ids = accounts.delete_account(db, user.id)
    except accounts.AccountError as exc:
        raise AdminError(str(exc)) from exc
    return plan

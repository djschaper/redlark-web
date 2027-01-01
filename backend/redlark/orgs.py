"""Organizations, people and teams (hosted/server mode only).

Rules kept here so the API, the CLI and tests share them:

- Every library belongs to one organization (``org_libraries``).
- Org owners and admins are owners of every library in their org; other members only reach the
  libraries they have a library membership for (roles as before: viewer, editor, owner).
- Everyone who can be put on a team or a set's roster is a ``Person`` of the org. Account holders
  get one automatically; name-only people (no login) can be added by org admins.
- A set's roster is a copy: starting from a team copies its people, and later changes to the team
  don't change the set.
"""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .db.models import (
    ORG_ROLES,
    AttachmentRow,
    Library,
    Membership,
    Organization,
    OrgLibrary,
    OrgMember,
    OrgSharedSets,
    Person,
    SetRoster,
    SetRosterMember,
    SetRow,
    Team,
    TeamMember,
    User,
)


class OrgError(ValueError):
    pass


def org_role_at_least(role: str | None, needed: str) -> bool:
    return role is not None and ORG_ROLES.index(role) >= ORG_ROLES.index(needed)


def org_role(db: Session, user: User, org_id: str) -> str | None:
    """The user's role in an organization, or None if they aren't in it. Site admins get no role in
    organizations they don't belong to, so they can't open their libraries, sets or teams."""
    m = db.scalar(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user.id))
    return m.role if m else None


def library_org_id(db: Session, library_id: str) -> str | None:
    link = db.get(OrgLibrary, library_id)
    return link.org_id if link else None


# ---------------------------------------------------------------- song file space


def storage_limit_bytes(org: Organization, default_mb: int) -> int | None:
    """An organization's cap on song file space in bytes, or None for no cap."""
    mb = org.storage_limit_mb if org.storage_limit_mb is not None else default_mb
    return mb * 1024 * 1024 if mb > 0 else None


def storage_used_bytes(db: Session, org_id: str) -> int:
    """Bytes of song files (attachments not deleted) in all of an organization's libraries."""
    org_libs = select(OrgLibrary.library_id).where(OrgLibrary.org_id == org_id)
    return int(
        db.scalar(
            select(func.coalesce(func.sum(AttachmentRow.size_bytes), 0)).where(
                AttachmentRow.library_id.in_(org_libs), AttachmentRow.deleted_at.is_(None)
            )
        )
        or 0
    )


def orgs_for(db: Session, user: User) -> list[tuple[Organization, str]]:
    """The organizations a person belongs to, with their role in each."""
    rows = db.execute(
        select(Organization, OrgMember.role)
        .join(OrgMember, OrgMember.org_id == Organization.id)
        .where(OrgMember.user_id == user.id)
        .order_by(Organization.name)
    ).all()
    return [(o, r) for o, r in rows]


def ensure_person(db: Session, org_id: str, user: User) -> Person:
    person = db.scalar(select(Person).where(Person.org_id == org_id, Person.user_id == user.id))
    if person is None:
        person = Person(org_id=org_id, user_id=user.id, name=user.name or user.email)
        db.add(person)
        db.flush()
    return person


def add_org_member(
    db: Session, org_id: str, user: User, role: str = "member", *, keep_higher: bool = False
) -> OrgMember:
    """Add ``user`` to the org (or change their role). ``keep_higher`` never lowers an existing role."""
    if role not in ORG_ROLES:
        raise OrgError(f"Unknown role {role}")
    m = db.scalar(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user.id))
    if m is None:
        m = OrgMember(org_id=org_id, user_id=user.id, role=role)
        db.add(m)
    elif not (keep_higher and org_role_at_least(m.role, role)):
        if m.role == "owner" and role != "owner":
            _check_other_owner(db, org_id, user.id)
        m.role = role
    db.flush()
    ensure_person(db, org_id, user)
    return m


def _check_other_owner(db: Session, org_id: str, user_id: str) -> None:
    owners = db.scalars(select(OrgMember.user_id).where(OrgMember.org_id == org_id, OrgMember.role == "owner")).all()
    if not [u for u in owners if u != user_id]:
        raise OrgError("An organization needs at least one owner")


def remove_org_member(db: Session, org_id: str, user_id: str) -> None:
    """Remove a user from the org and from its libraries. Their person row stays, as a name-only
    person, so past set rosters still show who played."""
    m = db.scalar(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user_id))
    if m is None:
        return
    if m.role == "owner":
        _check_other_owner(db, org_id, user_id)
    lib_ids = select(OrgLibrary.library_id).where(OrgLibrary.org_id == org_id)
    db.execute(delete(Membership).where(Membership.user_id == user_id, Membership.library_id.in_(lib_ids)))
    person = db.scalar(select(Person).where(Person.org_id == org_id, Person.user_id == user_id))
    if person is not None:
        person.user_id = None
    db.delete(m)
    db.flush()


def transfer_org(db: Session, org_id: str, from_user: User, to_user_id: str) -> None:
    """Hand an organization over: ``to_user_id`` (already a member) becomes an owner, and
    ``from_user`` steps down to admin, so they can still help but can be removed or leave later."""
    target = db.scalar(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == to_user_id))
    if target is None:
        raise OrgError("Add them to the organization first, then hand it over")
    if to_user_id == from_user.id:
        raise OrgError("You already own it")
    target.role = "owner"
    me = db.scalar(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == from_user.id))
    if me is not None:
        me.role = "admin"
    db.flush()


def leave_org(db: Session, org_id: str, user_id: str) -> None:
    """A member leaving an organization on their own. The only member can't leave (that would leave
    an organization nobody can reach): they delete it instead. The only owner has to make someone
    else an owner first."""
    m = db.scalar(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user_id))
    if m is None:
        raise OrgError("You're not a member of this organization")
    others = db.scalar(
        select(func.count()).select_from(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id != user_id)
    )
    if not others:
        raise OrgError(
            "You're the only member, so leaving would leave it with nobody. Delete the organization instead."
        )
    if m.role == "owner":
        try:
            _check_other_owner(db, org_id, user_id)
        except OrgError:
            raise OrgError("You're the only owner. Make someone else an owner first, then leave.") from None
    remove_org_member(db, org_id, user_id)


def create_org(db: Session, name: str, owner: User | None = None) -> Organization:
    org = Organization(name=name.strip() or "My organization")
    db.add(org)
    db.flush()
    if owner is not None:
        add_org_member(db, org.id, owner, "owner")
    return org


def create_library(db: Session, org_id: str, name: str, owner: User | None = None) -> Library:
    lib = Library(name=name)
    db.add(lib)
    db.flush()
    db.add(OrgLibrary(library_id=lib.id, org_id=org_id))
    if owner is not None:
        db.add(Membership(user_id=owner.id, library_id=lib.id, role="owner"))
    db.flush()
    return lib


SHARED_SETS_NAME = "All libraries"


def shared_sets_library_ids(db: Session) -> set[str]:
    """The hidden libraries that hold sets made with "All libraries" picked (one per organization)."""
    return set(db.scalars(select(OrgSharedSets.library_id)))


def shared_sets_library(db: Session, org_id: str, create: bool = False) -> str | None:
    """The organization's home for sets made with "All libraries" picked: a library with no songs of
    its own, hidden from library lists. Made on first use when ``create``."""
    link = db.get(OrgSharedSets, org_id)
    if link is not None:
        return link.library_id
    if not create:
        return None
    lib = Library(name=SHARED_SETS_NAME)
    db.add(lib)
    db.flush()
    db.add(OrgLibrary(library_id=lib.id, org_id=org_id))
    db.add(OrgSharedSets(org_id=org_id, library_id=lib.id))
    db.flush()
    return lib.id


def default_org(db: Session, user: User) -> Organization | None:
    """The org a new library goes in when none is named: the first one the user administers."""
    for org, role in orgs_for(db, user):
        if org_role_at_least(role, "admin"):
            return org
    return None


def adopt_unorganized(db: Session) -> bool:
    """Put libraries with no organization into one, the way migration 0003 does for existing data.

    Uses the only organization if there is exactly one, otherwise makes one. Members of those
    libraries join it (library owners and site admins as owners). Returns True if anything changed.
    """
    linked = select(OrgLibrary.library_id)
    libs = db.scalars(select(Library).where(Library.id.not_in(linked))).all()
    if not libs:
        return False
    all_orgs = db.scalars(select(Organization)).all()
    lib_ids = [lib.id for lib in libs]
    members = db.execute(select(User, Membership.role).join(Membership).where(Membership.library_id.in_(lib_ids))).all()
    roles: dict[str, tuple[User, str]] = {}
    for user, role in members:
        org_r = "owner" if role == "owner" or user.is_admin else "member"
        if user.id not in roles or org_r == "owner":
            roles[user.id] = (user, org_r)
    if len(all_orgs) == 1:
        org = all_orgs[0]
    else:
        first = next((u for u, r in roles.values() if r == "owner"), None)
        org = create_org(db, f"{first.name}'s organization" if first and first.name else "My organization")
    for lib in libs:
        db.add(OrgLibrary(library_id=lib.id, org_id=org.id))
    for user, role in roles.values():
        add_org_member(db, org.id, user, role, keep_higher=True)
    db.flush()
    return True


# ---------------------------------------------------------------- people and teams


def person_out(db: Session, p: Person) -> dict:
    user = db.get(User, p.user_id) if p.user_id else None
    return {
        "id": p.id,
        "name": (user.name or user.email) if user else p.name,
        "user_id": p.user_id,
        "email": user.email if user else "",
    }


def org_people(db: Session, org_id: str) -> list[Person]:
    people = db.scalars(select(Person).where(Person.org_id == org_id)).all()
    return sorted(people, key=lambda p: person_out(db, p)["name"].lower())


def _people_in_org(db: Session, org_id: str, person_ids: list[str]) -> list[str]:
    seen: list[str] = []
    for pid in person_ids:
        if pid in seen:
            continue
        p = db.get(Person, pid)
        if p is None or p.org_id != org_id:
            raise OrgError(f"Unknown person: {pid}")
        seen.append(pid)
    return seen


def team_out(db: Session, team: Team) -> dict:
    people = [db.get(Person, m.person_id) for m in team.members]
    return {"id": team.id, "name": team.name, "people": [person_out(db, p) for p in people if p]}


def save_team(db: Session, org_id: str, name: str, person_ids: list[str], team: Team | None = None) -> Team:
    if not name.strip():
        raise OrgError("A team needs a name")
    ids = _people_in_org(db, org_id, person_ids)
    if team is None:
        team = Team(org_id=org_id, name=name.strip())
        db.add(team)
    team.name = name.strip()
    team.members.clear()
    db.flush()
    for pos, pid in enumerate(ids):
        team.members.append(TeamMember(person_id=pid, position=pos))
    db.flush()
    return team


def roster_out(db: Session, set_id: str) -> dict:
    roster = db.get(SetRoster, set_id)
    team = db.get(Team, roster.team_id) if roster and roster.team_id else None
    rows = db.scalars(
        select(SetRosterMember).where(SetRosterMember.set_id == set_id).order_by(SetRosterMember.position)
    ).all()
    people = [db.get(Person, r.person_id) for r in rows]
    return {
        "team_id": team.id if team else None,
        "team_name": team.name if team else "",
        "people": [person_out(db, p) for p in people if p],
    }


def save_roster(db: Session, set_row: SetRow, org_id: str, person_ids: list[str] | None, team_id: str | None) -> None:
    """Set a set's roster. With ``person_ids`` None and a team, copies the team's people."""
    team = None
    if team_id:
        team = db.get(Team, team_id)
        if team is None or team.org_id != org_id:
            raise OrgError("Unknown team")
    if person_ids is None:
        person_ids = [m.person_id for m in team.members] if team else []
    ids = _people_in_org(db, org_id, person_ids)
    roster = db.get(SetRoster, set_row.id)
    if roster is None:
        roster = SetRoster(set_id=set_row.id)
        db.add(roster)
    roster.team_id = team.id if team else None
    db.execute(delete(SetRosterMember).where(SetRosterMember.set_id == set_row.id))
    for pos, pid in enumerate(ids):
        db.add(SetRosterMember(set_id=set_row.id, person_id=pid, position=pos))
    db.flush()

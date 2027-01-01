"""Organizations, their members and people, teams, and each set's roster (hosted app only)."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import accounts, orgs
from ..context import AppContext
from ..db.models import ORG_ROLES, Organization, OrgMember, Person, SetRow, Team, User
from .deps import LibraryAccess, current_user, get_ctx, library_access

router = APIRouter(prefix="/api", tags=["orgs"])


def _db(ctx: AppContext) -> Session:
    if ctx.mode != "server" or ctx.sessions is None:
        raise HTTPException(400, "Organizations and teams are only used by the hosted app")
    return ctx.sessions()


def _need(db: Session, user: User, org_id: str, role: str = "member") -> Organization:
    org = db.get(Organization, org_id)
    have = orgs.org_role(db, user, org_id) if org else None
    if org is None or have is None:
        raise HTTPException(404, "Organization not found")
    if not orgs.org_role_at_least(have, role):
        raise HTTPException(403, f"This needs {role} access to the organization")
    return org


def _fail(exc: orgs.OrgError) -> HTTPException:
    return HTTPException(400, str(exc))


# ---------------------------------------------------------------- organizations


class OrgIn(BaseModel):
    name: str = Field(min_length=1)


def _org_out(db: Session, ctx: AppContext, o: Organization, role: str, member: bool = True) -> dict:
    return {
        "id": o.id,
        "name": o.name,
        "role": role,
        "member": member,
        # Accounts in it, so the Organizations page can say when you're the only one.
        "member_count": db.scalar(select(func.count()).select_from(OrgMember).where(OrgMember.org_id == o.id)) or 0,
        # Song file space across the org's libraries; limit null means no cap.
        "storage_used_bytes": orgs.storage_used_bytes(db, o.id),
        "storage_limit_bytes": orgs.storage_limit_bytes(o, ctx.settings.org_storage_mb),
    }


@router.get("/orgs")
def list_orgs(ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """The organizations you belong to (site admins too: being one opens no other organization)."""
    with _db(ctx) as db:
        return [_org_out(db, ctx, o, role) for o, role in orgs.orgs_for(db, user)]


class NewOrgIn(OrgIn):
    # The first library in it (default: named after the organization).
    library_name: str = Field(default="", max_length=255)


# New organizations per person, so a script can't fill the server with them.
NEW_ORGS_PER_USER = (10, 24 * 60 * 60)


@router.post("/orgs", status_code=201)
def create_org(data: NewOrgIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """A new organization with you as its owner and a first library, e.g. a private one of your own
    or a second church. Your other organizations are unchanged."""
    name = data.name.strip()
    if not name:
        raise HTTPException(400, "An organization needs a name")
    ctx.limiter.hit(f"new-org:{user.id}", *NEW_ORGS_PER_USER)
    with _db(ctx) as db:
        org = orgs.create_org(db, name[:255], user)
        lib = orgs.create_library(db, org.id, data.library_name.strip() or org.name, user)
        db.commit()
        return {**_org_out(db, ctx, org, "owner"), "library_id": lib.id}


class DeleteOrgIn(BaseModel):
    # The organization's name, typed again, so it isn't deleted by a slip.
    name: str = Field(max_length=255)


@router.delete("/orgs/{org_id}", status_code=204)
def delete_org(org_id: str, data: DeleteOrgIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """Delete an organization and everything in it (owners only). Members keep their accounts and
    their other organizations."""
    with _db(ctx) as db:
        org = _need(db, user, org_id, "owner")
        if data.name.strip().casefold() != org.name.strip().casefold():
            raise HTTPException(400, "Type the organization's name exactly to delete it")
        deleted = accounts.delete_organization(db, org_id)
        db.commit()
    accounts.remove_library_files(ctx.settings.server_attachments_dir(), deleted)


class TransferIn(BaseModel):
    user_id: str = Field(max_length=64)


@router.post("/orgs/{org_id}/transfer")
def transfer_org(org_id: str, data: TransferIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """Hand the organization to another member (owners only), for when the person running it
    changes. They become an owner and you become an admin. If the owner is gone and can't do this,
    a site admin can make someone else the owner from the Admin page."""
    with _db(ctx) as db:
        _need(db, user, org_id, "owner")
        try:
            orgs.transfer_org(db, org_id, user, data.user_id)
        except orgs.OrgError as exc:
            raise _fail(exc)
        db.commit()
        return {"role": "admin"}


@router.post("/orgs/{org_id}/leave", status_code=204)
def leave_org(org_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """Leave an organization yourself. You lose its libraries; your other organizations stay."""
    with _db(ctx) as db:
        if db.get(Organization, org_id) is None:
            raise HTTPException(404, "Organization not found")
        try:
            orgs.leave_org(db, org_id, user.id)
        except orgs.OrgError as exc:
            raise _fail(exc)
        db.commit()


@router.patch("/orgs/{org_id}")
def rename_org(org_id: str, data: OrgIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    with _db(ctx) as db:
        org = _need(db, user, org_id, "admin")
        org.name = data.name.strip()
        db.commit()
        return {"id": org.id, "name": org.name}


@router.post("/orgs/{org_id}/shared-sets")
def shared_sets(org_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """The organization's home for sets made with "All libraries" picked, made on first use.

    It's a library with no songs of its own; its sets point at songs in the org's other libraries,
    and it never shows in library lists. Anyone who can open one of the org's libraries can use it.
    """
    with _db(ctx) as db:
        _need(db, user, org_id)
        lib_id = orgs.shared_sets_library(db, org_id, create=True)
        db.commit()
    if ctx.store_for(lib_id, user) is None:
        raise HTTPException(404, "Organization not found")
    return {"library_id": lib_id}


# ---------------------------------------------------------------- members (accounts)


class OrgMemberIn(BaseModel):
    email: str = Field(max_length=255)
    role: str = "member"
    # Without email set up, a new account needs a starting password (with email, it gets an invite).
    password: str = Field(default="", max_length=1024)
    name: str = Field(default="", max_length=100)


@router.get("/orgs/{org_id}/members")
def list_org_members(org_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    with _db(ctx) as db:
        _need(db, user, org_id)
        rows = db.execute(
            select(User, OrgMember.role).join(OrgMember).where(OrgMember.org_id == org_id).order_by(User.email)
        ).all()
        return [{"id": u.id, "email": u.email, "name": u.name, "role": role} for u, role in rows]


@router.post("/orgs/{org_id}/members", status_code=201)
def add_org_member(
    org_id: str,
    data: OrgMemberIn,
    request: Request,
    tasks: BackgroundTasks,
    ctx: AppContext = Depends(get_ctx),
    user: User = Depends(current_user),
):
    from .account import find_or_invite, notify_added

    if data.role not in ORG_ROLES:
        raise HTTPException(400, f"Role must be one of {', '.join(ORG_ROLES)}")
    with _db(ctx) as db:
        _need(db, user, org_id, "owner" if data.role == "owner" else "admin")
        org = db.get(Organization, org_id)
        member, invited = find_or_invite(
            ctx, db, tasks, request, user, data.email, data.name, data.password, org.name if org else "an organization"
        )
        existing = orgs.org_role(db, member, org_id)
        if existing == "owner" and data.role != "owner":
            _need(db, user, org_id, "owner")
        was_member = db.scalar(
            select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == member.id)
        ) is not None
        try:
            orgs.add_org_member(db, org_id, member, data.role)
        except orgs.OrgError as exc:
            raise _fail(exc)
        db.commit()
        if not was_member and not invited:
            # Someone who already has an account (in another church, say) hears that it's there.
            notify_added(ctx, tasks, member, user, org.name if org else "an organization")
        return {"id": member.id, "email": member.email, "name": member.name, "role": data.role, "invited": invited}


@router.delete("/orgs/{org_id}/members/{user_id}", status_code=204)
def remove_org_member(
    org_id: str, user_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)
):
    with _db(ctx) as db:
        _need(db, user, org_id, "admin")
        target = db.scalar(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user_id))
        if target is not None and target.role == "owner":
            _need(db, user, org_id, "owner")
        try:
            orgs.remove_org_member(db, org_id, user_id)
        except orgs.OrgError as exc:
            raise _fail(exc)
        db.commit()


# ---------------------------------------------------------------- people (accounts and name-only)


class PersonIn(BaseModel):
    name: str = Field(min_length=1)


@router.get("/orgs/{org_id}/people")
def list_people(org_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    with _db(ctx) as db:
        _need(db, user, org_id)
        return [orgs.person_out(db, p) for p in orgs.org_people(db, org_id)]


@router.post("/orgs/{org_id}/people", status_code=201)
def add_person(org_id: str, data: PersonIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """Add a name-only person (no login), e.g. a guest musician."""
    with _db(ctx) as db:
        _need(db, user, org_id, "admin")
        p = Person(org_id=org_id, name=data.name.strip())
        db.add(p)
        db.commit()
        return orgs.person_out(db, p)


def _person(db: Session, org_id: str, person_id: str) -> Person:
    p = db.get(Person, person_id)
    if p is None or p.org_id != org_id:
        raise HTTPException(404, "Person not found")
    return p


@router.patch("/orgs/{org_id}/people/{person_id}")
def rename_person(
    org_id: str, person_id: str, data: PersonIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)
):
    with _db(ctx) as db:
        _need(db, user, org_id, "admin")
        p = _person(db, org_id, person_id)
        if p.user_id:
            raise HTTPException(400, "This person has an account; their name comes from it")
        p.name = data.name.strip()
        db.commit()
        return orgs.person_out(db, p)


@router.delete("/orgs/{org_id}/people/{person_id}", status_code=204)
def delete_person(org_id: str, person_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """Delete a name-only person. They leave every team and set roster."""
    with _db(ctx) as db:
        _need(db, user, org_id, "admin")
        p = _person(db, org_id, person_id)
        if p.user_id:
            raise HTTPException(400, "Remove this member from the organization instead")
        db.delete(p)
        db.commit()


# ---------------------------------------------------------------- teams


class TeamIn(BaseModel):
    name: str = Field(min_length=1)
    person_ids: list[str] = []


@router.get("/orgs/{org_id}/teams")
def list_teams(org_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    with _db(ctx) as db:
        _need(db, user, org_id)
        teams = db.scalars(select(Team).where(Team.org_id == org_id).order_by(Team.name)).all()
        return [orgs.team_out(db, t) for t in teams]


@router.post("/orgs/{org_id}/teams", status_code=201)
def create_team(org_id: str, data: TeamIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    with _db(ctx) as db:
        _need(db, user, org_id, "admin")
        try:
            team = orgs.save_team(db, org_id, data.name, data.person_ids)
        except orgs.OrgError as exc:
            raise _fail(exc)
        db.commit()
        return orgs.team_out(db, team)


def _team(db: Session, org_id: str, team_id: str) -> Team:
    team = db.get(Team, team_id)
    if team is None or team.org_id != org_id:
        raise HTTPException(404, "Team not found")
    return team


@router.put("/orgs/{org_id}/teams/{team_id}")
def update_team(
    org_id: str, team_id: str, data: TeamIn, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)
):
    with _db(ctx) as db:
        _need(db, user, org_id, "admin")
        try:
            team = orgs.save_team(db, org_id, data.name, data.person_ids, _team(db, org_id, team_id))
        except orgs.OrgError as exc:
            raise _fail(exc)
        db.commit()
        return orgs.team_out(db, team)


@router.delete("/orgs/{org_id}/teams/{team_id}", status_code=204)
def delete_team(org_id: str, team_id: str, ctx: AppContext = Depends(get_ctx), user: User = Depends(current_user)):
    """Past set rosters keep their people; they just stop naming this team."""
    with _db(ctx) as db:
        _need(db, user, org_id, "admin")
        db.delete(_team(db, org_id, team_id))
        db.commit()


# ---------------------------------------------------------------- a set's roster


class RosterIn(BaseModel):
    # The preset team this roster starts from, if any.
    team_id: str | None = None
    # The people on the set. Leave out (null) with a team_id to copy that team's people.
    person_ids: list[str] | None = None


def _set_and_org(db: Session, library_id: str, set_id: str) -> tuple[SetRow, str]:
    row = db.get(SetRow, set_id)
    if row is None or row.library_id != library_id:
        raise HTTPException(404, "Set not found")
    org_id = orgs.library_org_id(db, library_id)
    if org_id is None:
        raise HTTPException(400, "This library isn't in an organization")
    return row, org_id


@router.get("/libraries/{library_id}/sets/{set_id}/roster")
def get_roster(
    library_id: str, set_id: str, ctx: AppContext = Depends(get_ctx), access: LibraryAccess = Depends(library_access)
):
    with _db(ctx) as db:
        _set_and_org(db, library_id, set_id)
        return orgs.roster_out(db, set_id)


@router.put("/libraries/{library_id}/sets/{set_id}/roster")
def put_roster(
    library_id: str,
    set_id: str,
    data: RosterIn,
    ctx: AppContext = Depends(get_ctx),
    access: LibraryAccess = Depends(library_access),
):
    access.require("editor")
    with _db(ctx) as db:
        row, org_id = _set_and_org(db, library_id, set_id)
        try:
            orgs.save_roster(db, row, org_id, data.person_ids, data.team_id)
        except orgs.OrgError as exc:
            raise _fail(exc)
        db.commit()
        return orgs.roster_out(db, set_id)

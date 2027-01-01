"""The admin page's API: accounts and organizations across the hosted app. Site admins only."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import admin, suppressions
from ..accounts import remove_library_files
from ..auth import set_password
from ..context import AppContext
from ..db.models import ORG_ROLES, User
from .deps import current_user, get_ctx

router = APIRouter(prefix="/api/admin", tags=["admin"])


def site_admin(ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)) -> User:
    """Only site admins (users.is_admin) get past this, checked on every request."""
    if ctx.mode != "server" or ctx.sessions is None:
        raise HTTPException(404, "Not available")
    if user is None or not user.is_admin:
        raise HTTPException(403, "Only site admins can do that")
    return user


def _db(ctx: AppContext = Depends(get_ctx), me: User = Depends(site_admin)) -> Iterator[Session]:
    assert ctx.sessions
    with ctx.sessions() as db:
        yield db


def _fail(exc: admin.AdminError) -> HTTPException:
    return HTTPException(400, str(exc))


def _user(db: Session, user_id: str) -> User:
    try:
        return admin.get_user(db, user_id)
    except admin.AdminError:
        raise HTTPException(404, "Account not found")


@router.get("/users")
def list_users(db: Session = Depends(_db)):
    return admin.user_rows(db)


@router.get("/orgs")
def list_orgs(db: Session = Depends(_db)):
    return admin.org_rows(db)


class NewAccount(BaseModel):
    email: str
    password: str
    name: str = ""
    # Give either an org name/library name (a new organization of their own) or org_id (join one).
    org_name: str = ""
    library_name: str = ""
    org_id: str = ""
    role: str = "member"
    is_admin: bool = False


@router.post("/users", status_code=201)
def create_account(data: NewAccount, db: Session = Depends(_db)):
    if data.role not in ORG_ROLES:
        raise HTTPException(400, f"Role must be one of {', '.join(ORG_ROLES)}")
    try:
        if data.org_id:
            user, _ = admin.create_account(db, data.email, data.password, data.name, is_admin=data.is_admin)
            admin.add_to_org(db, data.org_id, user, data.role)
        else:
            user, _ = admin.create_account(
                db,
                data.email,
                data.password,
                data.name,
                org_name=data.org_name,
                library_name=data.library_name,
                is_admin=data.is_admin,
            )
    except admin.AdminError as exc:
        raise _fail(exc)
    db.commit()
    return next(u for u in admin.user_rows(db) if u["id"] == user.id)


class AccountPatch(BaseModel):
    name: str | None = None
    disabled: bool | None = None
    is_admin: bool | None = None


@router.patch("/users/{user_id}")
def update_account(user_id: str, data: AccountPatch, db: Session = Depends(_db), me: User = Depends(site_admin)):
    user = _user(db, user_id)
    try:
        if data.name is not None:
            name = " ".join(data.name.split())
            if not name:
                raise HTTPException(400, "The name can't be empty")
            user.name = name
        if data.disabled is not None:
            admin.set_disabled(db, user, data.disabled, by=me)
        if data.is_admin is not None:
            admin.set_admin(db, user, data.is_admin, by=me)
    except admin.AdminError as exc:
        raise _fail(exc)
    db.commit()
    return next(u for u in admin.user_rows(db) if u["id"] == user.id)


class PasswordIn(BaseModel):
    password: str


@router.put("/users/{user_id}/password", status_code=204)
def reset_password(user_id: str, data: PasswordIn, db: Session = Depends(_db)):
    """Give an account a new password. It's signed out everywhere and signs in with the new one."""
    user = _user(db, user_id)
    try:
        set_password(db, user.email, data.password)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    db.commit()


class OrgMemberIn(BaseModel):
    user_id: str = ""
    email: str = ""
    role: str = "member"


@router.post("/orgs/{org_id}/members", status_code=201)
def add_to_org(org_id: str, data: OrgMemberIn, db: Session = Depends(_db), me: User = Depends(site_admin)):
    """Add an existing account to an organization, or change its role there: for setting people up,
    and for making someone else the owner when the owner has left. Not for yourself: a site admin
    reaches a church's songs only when someone there adds them, so the church knows."""
    if data.role not in ORG_ROLES:
        raise HTTPException(400, f"Role must be one of {', '.join(ORG_ROLES)}")
    if data.user_id:
        user = _user(db, data.user_id)
    else:
        found = db.scalar(select(User).where(User.email == data.email.strip().lower()))
        if found is None:
            raise HTTPException(404, "No account with that email")
        user = found
    if user.id == me.id:
        raise HTTPException(403, "Ask someone in the organization to add you, so they know you're there")
    try:
        admin.add_to_org(db, org_id, user, data.role)
    except admin.AdminError as exc:
        raise _fail(exc)
    db.commit()
    return next(o for o in admin.org_rows(db) if o["id"] == org_id)


@router.get("/users/{user_id}/delete-plan")
def delete_plan(user_id: str, db: Session = Depends(_db)):
    """What deleting the account would remove, for the confirm step."""
    return admin.plan_delete(db, _user(db, user_id)).out()


@router.delete("/users/{user_id}")
def delete_account(
    user_id: str, ctx: AppContext = Depends(get_ctx), db: Session = Depends(_db), me: User = Depends(site_admin)
):
    user = _user(db, user_id)
    try:
        plan = admin.delete_account(db, user, by=me)
    except admin.AdminError as exc:
        raise _fail(exc)
    db.commit()
    # Library files go only once the database change is saved.
    root = ctx.settings.server_attachments_dir()
    remove_library_files(root, plan.deleted_library_ids)
    return plan.out()


# ---------------------------------------------------------------- addresses Redlark no longer emails


@router.get("/email-suppressions")
def list_suppressions(db: Session = Depends(_db)):
    """Addresses SES reported as bouncing for good or complaining, newest first."""
    return [suppressions.out(row) for row in suppressions.all_suppressed(db)]


class EmailIn(BaseModel):
    email: str


@router.post("/email-suppressions/allow", status_code=204)
def allow_email(data: EmailIn, db: Session = Depends(_db)):
    """Email an address again (someone fixed their mailbox, or the complaint was a mistake)."""
    if not suppressions.allow(db, data.email):
        raise HTTPException(404, "That address isn't blocked")
    db.commit()

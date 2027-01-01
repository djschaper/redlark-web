"""Deleting an account (hosted/server mode). The one place that removes a user, so "Delete my
account" in Settings and any admin tool that removes people follow the same rules:

- An organization the user is the only member of is deleted, with all of its libraries, songs,
  sets, attachments, teams and people.
- An organization with other members keeps everything: the user leaves it (as with removing a
  member, they stay on past set rosters as a name only). If they are its only owner, the delete is
  blocked until someone else is made an owner, so nobody is left with an organization they can't run.
- A library outside any organization (left over from before organizations) is deleted when the
  user is its only member, and blocks the delete when they are its only owner and others use it.
- The last site admin can't be deleted, so the server always has someone who can run it.
- All of the user's sessions end, so any other device they were signed in on is signed out.

Attachment files live on disk, not in the database, so the caller removes the folders of the
deleted libraries after the database change is committed (see ``remove_library_files``).
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import orgs
from .db.models import (
    Library,
    Membership,
    Organization,
    OrgLibrary,
    OrgMember,
    User,
    UserSession,
)


class AccountError(ValueError):
    pass


@dataclass
class DeletionPlan:
    """What deleting an account would do. ``blockers`` are reasons it can't be done yet."""

    delete_orgs: list[dict] = field(default_factory=list)  # {"id", "name", "libraries": [names]}
    leave_orgs: list[dict] = field(default_factory=list)  # {"id", "name"}
    delete_libraries: list[str] = field(default_factory=list)  # ids, including the orgs' libraries
    blockers: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "delete_orgs": self.delete_orgs,
            "leave_orgs": self.leave_orgs,
            "blockers": self.blockers,
        }


def deletion_plan(db: Session, user: User) -> DeletionPlan:
    plan = DeletionPlan()
    if user.is_admin:
        admins = db.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(True))) or 0
        if admins <= 1:
            plan.blockers.append(
                "You're the only site admin. Make another account a site admin first, so someone can still run Redlark."
            )

    memberships = db.scalars(select(OrgMember).where(OrgMember.user_id == user.id)).all()
    for m in memberships:
        org = db.get(Organization, m.org_id)
        if org is None:
            continue
        others = db.scalars(select(OrgMember).where(OrgMember.org_id == org.id, OrgMember.user_id != user.id)).all()
        if not others:
            libs = db.scalars(
                select(Library).join(OrgLibrary, OrgLibrary.library_id == Library.id).where(OrgLibrary.org_id == org.id)
            ).all()
            shared = orgs.shared_sets_library(db, org.id)
            plan.delete_orgs.append(
                {"id": org.id, "name": org.name, "libraries": sorted(lib.name for lib in libs if lib.id != shared)}
            )
            plan.delete_libraries.extend(lib.id for lib in libs)
            continue
        if m.role == "owner" and not any(o.role == "owner" for o in others):
            plan.blockers.append(
                f'You\'re the only owner of "{org.name}", and other people use it. On the Teams page, make one of'
                " them an owner first, or remove everyone else so it's deleted with your account."
            )
        plan.leave_orgs.append({"id": org.id, "name": org.name})

    # Libraries with no organization (from before organizations existed).
    in_orgs = select(OrgLibrary.library_id)
    loose = db.scalars(
        select(Membership).where(Membership.user_id == user.id, Membership.library_id.not_in(in_orgs))
    ).all()
    for m in loose:
        lib = db.get(Library, m.library_id)
        if lib is None:
            continue
        others = db.scalars(
            select(Membership).where(Membership.library_id == lib.id, Membership.user_id != user.id)
        ).all()
        if not others:
            plan.delete_orgs.append({"id": "", "name": lib.name, "libraries": [lib.name]})
            plan.delete_libraries.append(lib.id)
        elif m.role == "owner" and not any(o.role == "owner" for o in others):
            plan.blockers.append(
                f'You\'re the only owner of the library "{lib.name}", and other people use it. Make one of them an'
                " owner first."
            )
    return plan


def delete_account(db: Session, user_id: str) -> list[str]:
    """Delete a user and what only they use, following the rules above. Raises ``AccountError``
    when it's blocked. Flushes but doesn't commit. Returns the ids of the libraries deleted, for
    ``remove_library_files`` once the caller has committed."""
    user = db.get(User, user_id)
    if user is None:
        raise AccountError("No such account")
    plan = deletion_plan(db, user)
    if plan.blockers:
        raise AccountError(" ".join(plan.blockers))

    for entry in plan.leave_orgs:
        try:
            orgs.remove_org_member(db, entry["id"], user.id)
        except orgs.OrgError as exc:  # someone changed roles since the plan was made
            raise AccountError(str(exc)) from exc
    for lib_id in plan.delete_libraries:
        lib = db.get(Library, lib_id)
        if lib is not None:
            db.delete(lib)
    db.flush()
    for entry in plan.delete_orgs:
        if entry["id"]:
            org = db.get(Organization, entry["id"])
            if org is not None:
                db.delete(org)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.delete(user)
    db.flush()
    return plan.delete_libraries


def delete_organization(db: Session, org_id: str) -> list[str]:
    """Delete an organization with all of its libraries, songs, sets, attachments, teams and people.
    Its members keep their accounts and their other organizations. Flushes but doesn't commit.
    Returns the ids of the libraries deleted, for ``remove_library_files`` once committed."""
    org = db.get(Organization, org_id)
    if org is None:
        return []
    lib_ids = list(db.scalars(select(OrgLibrary.library_id).where(OrgLibrary.org_id == org_id)))
    for lib_id in lib_ids:
        lib = db.get(Library, lib_id)
        if lib is not None:
            db.delete(lib)
    db.flush()
    db.delete(org)
    db.flush()
    return lib_ids


_ID = re.compile(r"^[A-Za-z0-9-]+$")


def remove_library_files(attachments_root: Path, library_ids: list[str]) -> None:
    """Remove the attachment files of deleted libraries (each library's files are in a folder named
    after its id)."""
    root = Path(attachments_root).resolve()
    for lib_id in library_ids:
        if not _ID.match(lib_id):
            continue
        folder = (root / lib_id).resolve()
        if folder.parent == root and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)

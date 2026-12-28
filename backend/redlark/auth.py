"""Password hashing and cookie sessions for the hosted (server mode) app."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db.models import ROLES, Membership, OrgLibrary, OrgMember, OrgSharedSets, User, UserSession

SESSION_COOKIE = "redlark_session"
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_user(db: Session, email: str, password: str, name: str = "", is_admin: bool = False) -> User:
    email = email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise ValueError(f"A user with email {email} already exists")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    user = User(email=email, name=name or email.split("@")[0], password_hash=hash_password(password), is_admin=is_admin)
    db.add(user)
    db.flush()
    return user


def set_password(db: Session, email: str, password: str) -> User:
    """Replace a user's password and sign out all of their sessions."""
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise ValueError(f"No user with email {email}")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    user.password_hash = hash_password(password)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.flush()
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user and verify_password(user.password_hash, password):
        return user
    return None


def start_session(db: Session, user: User, days: int) -> UserSession:
    now = datetime.now(UTC)
    db.execute(delete(UserSession).where(UserSession.expires_at < now))
    sess = UserSession(token=secrets.token_urlsafe(32), user_id=user.id, expires_at=now + timedelta(days=days))
    db.add(sess)
    db.commit()
    return sess


def user_for_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    sess = db.get(UserSession, token)
    if sess is None:
        return None
    expires = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=UTC)
    if expires < datetime.now(UTC):
        return None
    user = db.get(User, sess.user_id)
    return None if user is None or user.disabled_at is not None else user


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(UserSession).where(UserSession.token == token))
        db.commit()


def role_at_least(role: str | None, needed: str) -> bool:
    return role is not None and ROLES.index(role) >= ROLES.index(needed)


def membership_role(db: Session, user: User, library_id: str) -> str | None:
    """A user's role on a library: site admins and the library's org owners/admins are owners."""
    if user.is_admin:
        return "owner"
    link = db.get(OrgLibrary, library_id)
    if link is not None:
        om = db.scalar(select(OrgMember).where(OrgMember.org_id == link.org_id, OrgMember.user_id == user.id))
        if om is not None and om.role in ("admin", "owner"):
            return "owner"
    shared = db.scalar(select(OrgSharedSets).where(OrgSharedSets.library_id == library_id))
    if shared is not None:
        # The org's sets made with "All libraries": anyone who can edit one of its libraries can edit
        # them, and anyone who can view one can view them.
        org_libs = select(OrgLibrary.library_id).where(OrgLibrary.org_id == shared.org_id)
        roles = db.scalars(
            select(Membership.role).where(Membership.user_id == user.id, Membership.library_id.in_(org_libs))
        ).all()
        if not roles:
            return None
        return "editor" if any(r in ("editor", "owner") for r in roles) else "viewer"
    m = db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.library_id == library_id))
    return m.role if m else None

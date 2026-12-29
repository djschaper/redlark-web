"""Password hashing and cookie sessions for the hosted (server mode) app."""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db.models import ROLES, EmailToken, Membership, OrgLibrary, OrgMember, OrgSharedSets, User, UserSession

SESSION_COOKIE = "redlark_session"
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_user(
    db: Session, email: str, password: str, name: str = "", is_admin: bool = False, verified: bool = True
) -> User:
    """Add an account. ``verified=False`` (sign-up with email set up) leaves it waiting for its owner
    to open the confirmation link; accounts made by an owner or on the server count as confirmed."""
    email = email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise ValueError(f"A user with email {email} already exists")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    user = User(
        email=email,
        name=name or email.split("@")[0],
        password_hash=hash_password(password),
        is_admin=is_admin,
        email_verified_at=datetime.now(UTC) if verified else None,
    )
    db.add(user)
    db.flush()
    return user


def set_password(db: Session, email: str, password: str) -> User:
    """Replace a user's password and sign out all of their sessions."""
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise ValueError(f"No user with email {email}")
    return replace_password(db, user, password)


def replace_password(db: Session, user: User, password: str, keep_session: str | None = None) -> User:
    """New password for ``user``: signs out all of their sessions (but ``keep_session``, the one
    changing it while signed in) and voids unused reset links."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    user.password_hash = hash_password(password)
    end_other_sessions(db, user, keep_session)
    # A new password also cancels an email change waiting for its link, in case someone else asked for it.
    db.execute(
        delete(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose.in_(("reset", "email_change")))
    )
    db.flush()
    return user


# ---------------------------------------------------------------- links sent by email

TOKEN_HOURS = {"verify": 48, "reset": 1, "email_change": 24}


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User, purpose: str, new_email: str | None = None) -> str:
    """A new single-use link token for ``user``. Earlier unused ones for the same purpose stop working.
    ``new_email`` is the address an "email_change" link switches the account to."""
    now = datetime.now(UTC)
    db.execute(
        delete(EmailToken).where(
            EmailToken.user_id == user.id, EmailToken.purpose == purpose, EmailToken.used_at.is_(None)
        )
    )
    db.execute(delete(EmailToken).where(EmailToken.expires_at < now - timedelta(days=7)))
    token = secrets.token_urlsafe(32)
    db.add(
        EmailToken(
            token_hash=_token_hash(token),
            user_id=user.id,
            purpose=purpose,
            created_at=now,
            expires_at=now + timedelta(hours=TOKEN_HOURS[purpose]),
            new_email=new_email,
        )
    )
    db.flush()
    return token


def _aware(when: datetime) -> datetime:
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _take_token(db: Session, token: str, purpose: str) -> EmailToken | None:
    """The link token's row, marking it used; None if it's unknown, used, expired or for another purpose."""
    if not token:
        return None
    row = db.scalar(select(EmailToken).where(EmailToken.token_hash == _token_hash(token)))
    if row is None or row.purpose != purpose or row.used_at is not None:
        return None
    now = datetime.now(UTC)
    if _aware(row.expires_at) < now:
        return None
    row.used_at = now
    db.flush()
    return row


def use_token(db: Session, token: str, purpose: str) -> User | None:
    """The user a link token is for, marking it used; None if it's unknown, used or expired."""
    row = _take_token(db, token, purpose)
    return db.get(User, row.user_id) if row else None


# ---------------------------------------------------------------- changing your sign-in email

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    return email.strip().lower()


def looks_like_email(email: str) -> bool:
    return len(email) <= 255 and bool(_EMAIL.match(email))


def email_in_use(db: Session, email: str, by_other_than: str | None = None) -> bool:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    return user is not None and user.id != by_other_than


def pending_email_change(db: Session, user: User) -> EmailToken | None:
    """The email change waiting for its link to be opened, if any (only the newest one works)."""
    now = datetime.now(UTC)
    rows = db.scalars(
        select(EmailToken).where(
            EmailToken.user_id == user.id, EmailToken.purpose == "email_change", EmailToken.used_at.is_(None)
        )
    ).all()
    live = [r for r in rows if _aware(r.expires_at) >= now and r.new_email]
    return max(live, key=lambda r: _aware(r.created_at), default=None)


def cancel_email_change(db: Session, user: User) -> None:
    db.execute(
        delete(EmailToken).where(
            EmailToken.user_id == user.id, EmailToken.purpose == "email_change", EmailToken.used_at.is_(None)
        )
    )
    db.flush()


def change_email(db: Session, user: User, new_email: str) -> str:
    """Make ``new_email`` the account's sign-in email (confirmed, since the change came from a link sent
    there or from the server's admin). Cancels any other change waiting for its link. Raises
    ``ValueError`` if it doesn't look like an email or another account has it. Returns the old address."""
    new_email = normalize_email(new_email)
    if not looks_like_email(new_email):
        raise ValueError("That doesn't look like an email address")
    if email_in_use(db, new_email, by_other_than=user.id):
        raise ValueError(f"{new_email} already has a Redlark account")
    old = user.email
    user.email = new_email
    user.email_verified_at = datetime.now(UTC)
    cancel_email_change(db, user)
    db.flush()
    return old


def use_email_change_token(db: Session, token: str) -> tuple[User, str] | None:
    """The user and new address an emailed change link is for, marking it used; None if the link is
    unknown, used or expired. The caller checks the address is still free and makes the change."""
    row = _take_token(db, token, "email_change")
    if row is None or not row.new_email:
        return None
    user = db.get(User, row.user_id)
    return (user, row.new_email) if user else None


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


def other_sessions(db: Session, user: User, keep: str | None) -> int:
    """How many unexpired sessions ``user`` has besides ``keep`` (other browsers, phones, the desktop app)."""
    now = datetime.now(UTC)
    rows = db.scalars(
        select(UserSession).where(UserSession.user_id == user.id, UserSession.token != (keep or ""))
    ).all()
    return sum(1 for r in rows if (r.expires_at if r.expires_at.tzinfo else r.expires_at.replace(tzinfo=UTC)) >= now)


def end_other_sessions(db: Session, user: User, keep: str | None) -> None:
    """Sign ``user`` out everywhere except the session ``keep`` (None: everywhere)."""
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.token != (keep or "")))
    db.flush()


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

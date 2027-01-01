"""Password hashing and cookie sessions for the hosted (server mode) app."""

from __future__ import annotations

import hashlib
import re
import secrets
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db.models import ROLES, EmailToken, Membership, OrgLibrary, OrgMember, OrgSharedSets, User, UserSession

SESSION_COOKIE = "redlark_session"
_hasher = PasswordHasher()
# Each hash takes 64 MB of memory for a moment. A small server has about 1 GB, so only a few run at
# once: a burst of sign-ins waits its turn instead of running the server out of memory.
_hashing = threading.BoundedSemaphore(4)
# Checked when no account has the email, so a wrong email takes as long as a wrong password and the
# timing doesn't say which addresses have accounts.
_DUMMY_HASH = _hasher.hash("not a real password, only for timing")
MAX_PASSWORD = 1024


def hash_password(password: str) -> str:
    with _hashing:
        return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if len(password) > MAX_PASSWORD:
        return False
    with _hashing:
        try:
            return _hasher.verify(password_hash, password)
        except (VerifyMismatchError, InvalidHashError):
            return False


def unusable_password_hash() -> str:
    """A hash no password matches: for an invited account until its owner picks a password."""
    return "!invited:" + secrets.token_hex(16)


def create_user(
    db: Session, email: str, password: str | None, name: str = "", is_admin: bool = False, verified: bool = True
) -> User:
    """Add an account. ``verified=False`` (sign-up with email set up) leaves it waiting for its owner
    to open the confirmation link; accounts made by an owner or on the server count as confirmed.
    ``password=None`` (someone invited by email) makes an account no password opens until its owner
    picks one from the emailed link."""
    email = email.strip().lower()
    if not looks_like_email(email):
        raise ValueError("That doesn't look like an email address")
    if db.scalar(select(User).where(User.email == email)):
        raise ValueError(f"A user with email {email} already exists")
    if password is not None and len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    if password is not None and len(password) > MAX_PASSWORD:
        raise ValueError("That password is too long")
    user = User(
        email=email,
        name=(name or email.split("@")[0])[:255],
        password_hash=hash_password(password) if password is not None else unusable_password_hash(),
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
    if len(password) > MAX_PASSWORD:
        raise ValueError("That password is too long")
    user.password_hash = hash_password(password)
    end_other_sessions(db, user, keep_session)
    # A new password also cancels an email change waiting for its link, in case someone else asked for it.
    db.execute(
        delete(EmailToken).where(
            EmailToken.user_id == user.id, EmailToken.purpose.in_(("reset", "invite", "email_change"))
        )
    )
    db.flush()
    return user


# ---------------------------------------------------------------- links sent by email

# "invite": someone added to a library or organization by email, choosing their first password.
TOKEN_HOURS = {"verify": 48, "reset": 1, "email_change": 24, "invite": 7 * 24}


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


def _take_token(db: Session, token: str, purpose: str | tuple[str, ...]) -> EmailToken | None:
    """The link token's row, marking it used; None if it's unknown, used, expired or for another purpose."""
    if not token:
        return None
    purposes = (purpose,) if isinstance(purpose, str) else purpose
    row = db.scalar(select(EmailToken).where(EmailToken.token_hash == _token_hash(token)))
    if row is None or row.purpose not in purposes or row.used_at is not None:
        return None
    now = datetime.now(UTC)
    if _aware(row.expires_at) < now:
        return None
    row.used_at = now
    db.flush()
    return row


def use_token(db: Session, token: str, purpose: str | tuple[str, ...]) -> User | None:
    """The user a link token is for, marking it used; None if it's unknown, used or expired."""
    row = _take_token(db, token, purpose)
    return db.get(User, row.user_id) if row else None


# ---------------------------------------------------------------- changing your sign-in email

# One plain address: no spaces, and none of the characters that would let one "address" name several
# recipients or a display name (commas, semicolons, angle brackets, quotes).
_ADDR = r"[^@\s,;<>()\[\]\\\"]"
_EMAIL = re.compile(rf"^{_ADDR}+@{_ADDR}+\.{_ADDR}+$")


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
    if user is None:
        verify_password(_DUMMY_HASH, password)  # same time as a wrong password
        return None
    if verify_password(user.password_hash, password):
        return user
    return None


# Sessions are kept by the SHA-256 of their token, like emailed links, so a copy of the database or
# a backup can't be used to sign in. The token itself lives only in the browser's cookie.
def session_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class NewSession:
    token: str  # for the cookie (or the desktop app); only its hash is stored


def start_session(db: Session, user: User, days: int) -> NewSession:
    now = datetime.now(UTC)
    db.execute(delete(UserSession).where(UserSession.expires_at < now))
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token=session_key(token), user_id=user.id, expires_at=now + timedelta(days=days)))
    db.commit()
    return NewSession(token)


def user_for_token(db: Session, token: str | None) -> User | None:
    if not token or len(token) > 200:
        return None
    sess = db.get(UserSession, session_key(token))
    if sess is None:
        return None
    expires = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=UTC)
    if expires < datetime.now(UTC):
        return None
    user = db.get(User, sess.user_id)
    return None if user is None or user.disabled_at is not None else user


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(UserSession).where(UserSession.token == session_key(token)))
        db.commit()


def other_sessions(db: Session, user: User, keep: str | None) -> int:
    """How many unexpired sessions ``user`` has besides ``keep`` (other browsers, phones, the desktop app)."""
    now = datetime.now(UTC)
    rows = db.scalars(
        select(UserSession).where(UserSession.user_id == user.id, UserSession.token != _keep(keep))
    ).all()
    return sum(1 for r in rows if (r.expires_at if r.expires_at.tzinfo else r.expires_at.replace(tzinfo=UTC)) >= now)


def end_other_sessions(db: Session, user: User, keep: str | None) -> None:
    """Sign ``user`` out everywhere except the session ``keep`` (None: everywhere)."""
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.token != _keep(keep)))
    db.flush()


def _keep(token: str | None) -> str:
    return session_key(token) if token else ""


def role_at_least(role: str | None, needed: str) -> bool:
    return role is not None and ROLES.index(role) >= ROLES.index(needed)


def membership_role(db: Session, user: User, library_id: str) -> str | None:
    """A user's role on a library: the library's org owners/admins are owners. Being a site admin
    gives no access to any organization's libraries: it's for the Admin page (accounts, not songs)."""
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

"""App info, login/logout, library list & membership, and local (desktop) settings."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .. import __version__, accounts, auth, library_copy, mail, orgs, ratelimit, suppressions, welcome
from ..auth import (
    SESSION_COOKIE,
    authenticate,
    create_user,
    end_other_sessions,
    end_session,
    issue_token,
    membership_role,
    other_sessions,
    replace_password,
    role_at_least,
    start_session,
    use_token,
    verify_password,
)
from ..context import AppContext
from ..db.models import ROLES, Library, Membership, Organization, User
from ..local_settings import LocalLibrary, LocalSettings
from ..monitoring import count
from .deps import current_user, get_ctx, optional_user, session_token

router = APIRouter(prefix="/api", tags=["account"])


def _user_out(user: User | None) -> dict | None:
    if user is None:
        return None
    return {"id": user.id, "email": user.email, "name": user.name, "is_admin": user.is_admin}


@router.get("/info")
def info(ctx: AppContext = Depends(get_ctx), user: User | None = Depends(optional_user)):
    out = {
        "version": __version__,
        "mode": ctx.mode,
        "user": _user_out(user),
        "allow_signup": ctx.settings.allow_signup,
        # Email set up: new accounts confirm their address, and "Forgot password?" works.
        "email_enabled": ctx.settings.email_enabled,
    }
    if ctx.mode == "local":
        assert ctx.local
        s = ctx.local.load()
        out.update(
            display_mode=s.display_mode, theme=s.theme, default_view=s.default_view, active_library=s.active_library
        )
    return out


# ---------------------------------------------------------------- auth (server mode)


class LoginIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=1024)


class SignupIn(LoginIn):
    name: str = Field(default="", max_length=100)
    library_name: str = Field(default="", max_length=255)


def _set_cookie(response: Response, ctx: AppContext, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=ctx.settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=ctx.settings.cookie_secure,
    )


def _server_only(ctx: AppContext) -> None:
    if ctx.mode != "server":
        raise HTTPException(400, "Accounts are only used by the hosted app")


def _norm_email(email: str) -> str:
    return email.strip().lower()


def _login_keys(email: str, ip: str):
    return (
        (f"login-email-ip:{email}:{ip}", ratelimit.LOGIN_FAILS_PER_EMAIL_IP),
        (f"login-email:{email}", ratelimit.LOGIN_FAILS_PER_EMAIL),
        (f"login-ip:{ip}", ratelimit.LOGIN_FAILS_PER_IP),
    )


def _clear_login_fails(ctx: AppContext, request: Request, email: str) -> None:
    ctx.limiter.reset(f"login-email:{email}")
    ctx.limiter.reset(f"login-email-ip:{email}:{ratelimit.client_ip(request)}")


@router.post("/auth/login")
def login(data: LoginIn, request: Request, response: Response, ctx: AppContext = Depends(get_ctx)):
    _server_only(ctx)
    assert ctx.sessions
    ip, email = ratelimit.client_ip(request), _norm_email(data.email)
    lim = ctx.limiter
    # Tries are counted before the (slow) password check, so a burst of them can't all slip through,
    # and a right password takes its own try back off. So only failed tries count, and a church full of
    # people signing in on one network isn't slowed. Wrong passwords for one email from one network
    # stop that network after a few; from everywhere together it takes many more, so someone who keeps
    # guessing can't lock the real person out on their own phone.
    keys = _login_keys(email, ip)
    for key, limit in keys:
        lim.check(key, *limit)
    for key, _ in keys:
        lim.record(key)
    with ctx.sessions() as db:
        user = authenticate(db, data.email, data.password)
        if user is None:
            count("auth.login", result="wrong_password")
            raise HTTPException(401, "Incorrect email or password")
        for key, _ in keys[:2]:
            lim.reset(key)
        lim.unrecord(f"login-ip:{ip}")
        if user.disabled_at is not None:
            raise HTTPException(403, "This account is turned off. Ask your Redlark admin to turn it back on.")
        if user.email_verified_at is None:
            # 403 (not 401): the page then offers to send the confirmation email again.
            raise HTTPException(403, "Please confirm your email address first. Open the link in the email we sent you.")
        count("auth.login", result="ok")
        sess = start_session(db, user, ctx.settings.session_days)
        _set_cookie(response, ctx, sess.token)
        # The token is also returned so the desktop app can sync with this account.
        return {"user": _user_out(user), "token": sess.token}


def _deliverable(ctx: AppContext, email: str) -> None:
    """Refuse, with a message saying why, when SES has told Redlark to stop emailing ``email``."""
    assert ctx.sessions
    with ctx.sessions() as db:
        blocked = suppressions.is_suppressed(db, email)
    if blocked:
        count("email.suppressed_skip")
        raise HTTPException(400, suppressions.UNDELIVERABLE)


def _queue_mail(ctx: AppContext, tasks: BackgroundTasks, to: str, subject: str, body: str) -> None:
    """Email ``to`` after the response, unless it's an address Redlark no longer emails (a notice
    to an old address, for example, is just skipped)."""
    assert ctx.sessions
    with ctx.sessions() as db:
        blocked = suppressions.is_suppressed(db, to)
    if blocked:
        count("email.suppressed_skip")
        return
    tasks.add_task(mail.send, ctx.settings, to, subject, body)


def _send_link(ctx: AppContext, tasks: BackgroundTasks, user: User, purpose: str, path: str, message) -> None:
    """Make a single-use link for ``user`` and email it after the response."""
    assert ctx.sessions
    with ctx.sessions() as db:
        token = issue_token(db, user, purpose)
        db.commit()
    subject, body = message(ctx.settings, user.name, mail.link(ctx.settings, f"{path}?token={token}"))
    _queue_mail(ctx, tasks, user.email, subject, body)


def _email_rate(ctx: AppContext, request: Request, email: str) -> None:
    ctx.limiter.hit(f"mail-ip:{ratelimit.client_ip(request)}", *ratelimit.EMAIL_SENDS_PER_IP)
    ctx.limiter.hit(f"mail-email:{email}", *ratelimit.EMAIL_SENDS_PER_EMAIL)


@router.post("/auth/signup", status_code=201)
def signup(
    data: SignupIn,
    request: Request,
    response: Response,
    tasks: BackgroundTasks,
    ctx: AppContext = Depends(get_ctx),
):
    _server_only(ctx)
    if not ctx.settings.allow_signup:
        raise HTTPException(403, "Sign-up is disabled. Ask a library owner to invite you.")
    assert ctx.sessions
    email_on = ctx.settings.email_enabled
    email = _norm_email(data.email)
    if not auth.looks_like_email(email):
        raise HTTPException(400, "That doesn't look like an email address")
    ip = ratelimit.client_ip(request)
    ctx.limiter.hit(f"signup-ip:{ip}", ctx.settings.signup_limit_per_hour, 3600)
    if email_on:
        _email_rate(ctx, request, email)
        _deliverable(ctx, email)
    with ctx.sessions() as db:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is not None and email_on:
            # Same answer as a new account, so sign-up doesn't tell anyone which emails have accounts.
            # The owner gets an email pointing them to "Forgot password?".
            subject, body = mail.already_registered_message(
                ctx.settings, existing.name, mail.link(ctx.settings, "/login?forgot=1")
            )
            _queue_mail(ctx, tasks, existing.email, subject, body)
            response.status_code = 202
            return {"verify": True, "email": email}
        try:
            user = create_user(db, data.email, data.password, data.name, verified=not email_on)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        org = orgs.create_org(db, f"{user.name}'s organization", user)
        lib = orgs.create_library(db, org.id, data.library_name or f"{user.name}'s library", user)
        # A sample song, so the new library isn't empty (the app shows a welcome beside it).
        welcome.add_welcome_song(db, lib.id)
        db.commit()
        count("auth.signup")
        if email_on:
            _send_link(ctx, tasks, user, "verify", "/verify-email", mail.verify_message)
            response.status_code = 202
            return {"verify": True, "email": email}
        sess = start_session(db, user, ctx.settings.session_days)
        _set_cookie(response, ctx, sess.token)
        return {"user": _user_out(user), "token": sess.token}


class EmailIn(BaseModel):
    email: str = Field(max_length=255)


class TokenIn(BaseModel):
    token: str = Field(max_length=200)


class ResetIn(TokenIn):
    password: str


def _email_on(ctx: AppContext) -> None:
    _server_only(ctx)
    if not ctx.settings.email_enabled:
        raise HTTPException(400, "Email isn't set up on this server. Ask the site's admin to reset your password.")


@router.post("/auth/resend-verification", status_code=202)
def resend_verification(data: EmailIn, request: Request, tasks: BackgroundTasks, ctx: AppContext = Depends(get_ctx)):
    """Send the confirmation link again. Answers the same whether or not the account exists."""
    _email_on(ctx)
    assert ctx.sessions
    email = _norm_email(data.email)
    _email_rate(ctx, request, email)
    _deliverable(ctx, email)
    with ctx.sessions() as db:
        user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.email_verified_at is None:
        _send_link(ctx, tasks, user, "verify", "/verify-email", mail.verify_message)
    return {"ok": True}


@router.post("/auth/verify-email")
def verify_email(data: TokenIn, request: Request, response: Response, ctx: AppContext = Depends(get_ctx)):
    """Confirm an account from its emailed link, and sign in."""
    _server_only(ctx)
    assert ctx.sessions
    ctx.limiter.hit(f"token-ip:{ratelimit.client_ip(request)}", *ratelimit.TOKEN_TRIES_PER_IP)
    with ctx.sessions() as db:
        user = use_token(db, data.token, "verify")
        if user is None:
            raise HTTPException(400, "This link has expired or was already used. Sign in, or ask for a new link.")
        if user.disabled_at is not None:
            raise HTTPException(403, "This account is turned off. Ask your Redlark admin to turn it back on.")
        if user.email_verified_at is None:
            user.email_verified_at = datetime.now(UTC)
        db.commit()
        sess = start_session(db, user, ctx.settings.session_days)
        _set_cookie(response, ctx, sess.token)
        return {"user": _user_out(user), "token": sess.token}


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(data: EmailIn, request: Request, tasks: BackgroundTasks, ctx: AppContext = Depends(get_ctx)):
    """Email a password reset link. Answers the same whether or not the account exists."""
    _email_on(ctx)
    assert ctx.sessions
    email = _norm_email(data.email)
    _email_rate(ctx, request, email)
    _deliverable(ctx, email)
    with ctx.sessions() as db:
        user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        _send_link(ctx, tasks, user, "reset", "/reset-password", mail.reset_message)
        count("auth.password_reset_requested")
    return {"ok": True}


@router.post("/auth/reset-password")
def reset_password(data: ResetIn, request: Request, response: Response, ctx: AppContext = Depends(get_ctx)):
    """Choose a new password from an emailed link. Signs out everywhere else, then signs in here."""
    _server_only(ctx)
    assert ctx.sessions
    ctx.limiter.hit(f"token-ip:{ratelimit.client_ip(request)}", *ratelimit.TOKEN_TRIES_PER_IP)
    if len(data.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    with ctx.sessions() as db:
        # A reset link, or the link in an invite that chooses the first password.
        user = use_token(db, data.token, ("reset", "invite"))
        if user is None:
            raise HTTPException(400, "This link has expired or was already used. Ask for a new one.")
        if user.disabled_at is not None:
            raise HTTPException(403, "This account is turned off. Ask your Redlark admin to turn it back on.")
        replace_password(db, user, data.password)
        # Opening the emailed link proves the address, so an unconfirmed account is confirmed too.
        if user.email_verified_at is None:
            user.email_verified_at = datetime.now(UTC)
        db.commit()
        _clear_login_fails(ctx, request, user.email)
        sess = start_session(db, user, ctx.settings.session_days)
        _set_cookie(response, ctx, sess.token)
        return {"user": _user_out(user), "token": sess.token}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, ctx: AppContext = Depends(get_ctx)):
    if ctx.mode == "server":
        assert ctx.sessions
        with ctx.sessions() as db:
            end_session(db, session_token(request))
    response.delete_cookie(SESSION_COOKIE)


class MePatch(BaseModel):
    name: str = Field(max_length=255)


@router.patch("/auth/me")
def update_me(data: MePatch, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    """Change your own account details. For now, the name other people see on teams and in libraries."""
    _server_only(ctx)
    assert ctx.sessions and user
    name = " ".join(data.name.split())
    if not name:
        raise HTTPException(400, "Your name can't be empty")
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        me.name = name
        db.commit()
        return {"user": _user_out(me)}


def _check_password(ctx: AppContext, request: Request, me: User, password: str, wrong: str) -> None:
    """Check a signed-in user's own password. Wrong tries count toward the same limits as log-in, so a
    left-open session can't be used to guess it."""
    lim, ip = ctx.limiter, ratelimit.client_ip(request)
    keys = _login_keys(me.email, ip)
    for key, limit in keys:
        lim.check(key, *limit)
    for key, _ in keys:
        lim.record(key)
    if not verify_password(me.password_hash, password):
        # 403, not 401: the app treats 401 as signed out.
        raise HTTPException(403, wrong)
    for key, _ in keys:
        lim.unrecord(key)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


@router.post("/auth/change-password")
def change_password(
    data: PasswordChangeIn,
    request: Request,
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    """Change your password while signed in. Signs out your other devices and keeps this one."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        _check_password(ctx, request, me, data.current_password, "Your current password isn't right")
        if len(data.new_password) < 8:
            raise HTTPException(400, "Your new password must be at least 8 characters")
        if data.new_password == data.current_password:
            raise HTTPException(400, "Your new password is the same as your current one")
        signed_out = other_sessions(db, me, session_token(request))
        replace_password(db, me, data.new_password, keep_session=session_token(request))
        db.commit()
        _clear_login_fails(ctx, request, me.email)
        return {"user": _user_out(me), "signed_out": signed_out}


class EmailChangeIn(BaseModel):
    current_password: str = Field(max_length=1024)
    new_email: str = Field(max_length=255)


def _pending_out(row) -> dict | None:
    if row is None:
        return None
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
    return {"email": row.new_email, "expires_at": expires.isoformat()}


@router.get("/auth/email-change")
def email_change_status(ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    """The sign-in email change waiting for its link to be opened, if any."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        return {"pending": _pending_out(auth.pending_email_change(db, me))}


@router.post("/auth/email-change", status_code=202)
def request_email_change(
    data: EmailChangeIn,
    request: Request,
    tasks: BackgroundTasks,
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    """Ask to sign in with another email. After checking your password, a link goes to the new address
    and a notice to the current one; the account switches only when the link is opened."""
    _server_only(ctx)
    if not ctx.settings.email_enabled:
        raise HTTPException(400, "Email isn't set up on this server, so your sign-in email can't be changed here yet.")
    assert ctx.sessions and user
    new_email = auth.normalize_email(data.new_email)
    if not auth.looks_like_email(new_email):
        raise HTTPException(400, "That doesn't look like an email address")
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        if new_email == me.email:
            raise HTTPException(400, "That's already your sign-in email")
        # The password comes first, so this can't be used to find out which addresses have accounts.
        _check_password(ctx, request, me, data.current_password, "Your current password isn't right")
        if auth.email_in_use(db, new_email, by_other_than=me.id):
            raise HTTPException(409, "That email already has a Redlark account. Use a different one.")
        if suppressions.is_suppressed(db, new_email):
            count("email.suppressed_skip")
            raise HTTPException(400, suppressions.UNDELIVERABLE)
        _email_rate(ctx, request, new_email)
        token = issue_token(db, me, "email_change", new_email=new_email)
        pending = _pending_out(auth.pending_email_change(db, me))
        db.commit()
        name, old_email = me.name, me.email
    _clear_login_fails(ctx, request, old_email)
    url = mail.link(ctx.settings, f"/confirm-email?token={token}")
    subject, body = mail.email_change_message(ctx.settings, name, url, old_email)
    _queue_mail(ctx, tasks, new_email, subject, body)
    subject, body = mail.email_change_requested_notice(
        ctx.settings, name, new_email, mail.link(ctx.settings, "/account")
    )
    _queue_mail(ctx, tasks, old_email, subject, body)
    count("auth.email_change_requested")
    return {"pending": pending}


@router.delete("/auth/email-change", status_code=204)
def cancel_email_change(ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    """Stop a sign-in email change: its link no longer works."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        auth.cancel_email_change(db, me)
        db.commit()


@router.post("/auth/confirm-email-change")
def confirm_email_change(
    data: TokenIn,
    request: Request,
    response: Response,
    tasks: BackgroundTasks,
    ctx: AppContext = Depends(get_ctx),
):
    """Open the link sent to the new address: it becomes the account's sign-in email, and this browser
    is signed in. Other devices stay signed in."""
    _server_only(ctx)
    assert ctx.sessions
    ctx.limiter.hit(f"token-ip:{ratelimit.client_ip(request)}", *ratelimit.TOKEN_TRIES_PER_IP)
    with ctx.sessions() as db:
        found = auth.use_email_change_token(db, data.token)
        if found is None:
            raise HTTPException(
                400,
                "This link has expired or was already used. Your sign-in email didn't change; you can ask again on the Account page.",
            )
        me, new_email = found
        if me.disabled_at is not None:
            raise HTTPException(403, "This account is turned off. Ask your Redlark admin to turn it back on.")
        try:
            old_email = auth.change_email(db, me, new_email)
        except ValueError:
            db.commit()  # the link stays used
            raise HTTPException(
                409,
                "That email now has another Redlark account, so your sign-in email didn't change. Use a different one.",
            )
        try:
            db.commit()
        except IntegrityError:  # another account took the address at the same moment
            db.rollback()
            raise HTTPException(
                409,
                "That email now has another Redlark account, so your sign-in email didn't change. Use a different one.",
            )
        count("auth.email_changed")
        subject, body = mail.email_changed_notice(ctx.settings, me.name, new_email, mail.link(ctx.settings, "/privacy"))
        _queue_mail(ctx, tasks, old_email, subject, body)
        sess = start_session(db, me, ctx.settings.session_days)
        _set_cookie(response, ctx, sess.token)
        return {"user": _user_out(me), "token": sess.token, "old_email": old_email}


@router.get("/auth/sessions")
def my_sessions(request: Request, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    """How many other devices (browsers, phones, the desktop app) are signed in to your account."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        return {"others": other_sessions(db, me, session_token(request))}


@router.post("/auth/sessions/sign-out-others")
def sign_out_others(request: Request, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    """Sign out of every other device. This one stays signed in."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        token = session_token(request)
        signed_out = other_sessions(db, me, token)
        end_other_sessions(db, me, token)
        db.commit()
        return {"signed_out": signed_out}


@router.get("/auth/me/deletion")
def account_deletion_plan(ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    """What deleting your account would delete, what you'd leave, and anything stopping it."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        return accounts.deletion_plan(db, me).to_json()


class DeleteMeIn(BaseModel):
    password: str


@router.delete("/auth/me", status_code=204)
def delete_me(
    data: DeleteMeIn,
    request: Request,
    response: Response,
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    """Delete your own account, after checking your password. See accounts.py for what goes with it."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        me = db.get(User, user.id)
        assert me is not None
        _check_password(ctx, request, me, data.password, "That password isn't right")
        try:
            deleted = accounts.delete_account(db, me.id)
        except accounts.AccountError as exc:
            raise HTTPException(409, str(exc))
        db.commit()
    accounts.remove_library_files(ctx.settings.server_attachments_dir(), deleted)
    response.delete_cookie(SESSION_COOKIE)


# ---------------------------------------------------------------- libraries


@router.get("/libraries")
def libraries(org_id: str = "", ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    """The libraries you can open, in every organization you belong to; with ``org_id``, just that
    organization's."""
    return [lib.__dict__ for lib in ctx.libraries_for(user, org_id or None)]


class LibraryIn(BaseModel):
    name: str = Field(min_length=1)
    # Local mode only:
    kind: Literal["folder", "sqlite"] = "sqlite"
    path: str = ""
    set_song_path: str = "/"
    # Server mode: the organization to create it in (default: the first one you administer).
    org_id: str = ""


@router.post("/libraries", status_code=201)
def create_library(data: LibraryIn, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    if ctx.mode == "local":
        assert ctx.local
        settings = ctx.local.load()
        path = data.path.strip()
        if data.kind == "folder":
            if not path or not Path(path).is_dir():
                raise HTTPException(400, "Choose an existing OpenSong folder (the one containing Songs/ and Sets/)")
        elif not path:
            path = str(ctx.settings.data_dir / "libraries" / f"{LocalLibrary(name='x', kind='sqlite', path='').id}.db")
        lib = LocalLibrary(name=data.name, kind=data.kind, path=path, set_song_path=data.set_song_path or "/")
        settings.libraries.append(lib)
        if not settings.active_library:
            settings.active_library = lib.id
        ctx.local.save(settings)
        return {"id": lib.id, "name": lib.name, "role": "owner", "kind": lib.kind, "path": lib.path}
    assert ctx.sessions and user
    with ctx.sessions() as db:
        if data.org_id:
            org = db.get(Organization, data.org_id)
            if org is None or not orgs.org_role_at_least(orgs.org_role(db, user, org.id), "admin"):
                raise HTTPException(403, "Only organization admins can add libraries to it")
        else:
            org = orgs.default_org(db, user) or orgs.create_org(db, f"{user.name}'s organization", user)
        lib = orgs.create_library(db, org.id, data.name, user)
        db.commit()
        return {"id": lib.id, "name": lib.name, "role": "owner", "kind": "sql", "org_id": org.id, "org_name": org.name}


class LibraryPatch(BaseModel):
    name: str | None = None
    set_song_path: str | None = None
    path: str | None = None


def _owner(ctx: AppContext, user: User | None, library_id: str) -> None:
    if ctx.mode == "local":
        return
    assert ctx.sessions and user
    with ctx.sessions() as db:
        if not role_at_least(membership_role(db, user, library_id), "owner"):
            raise HTTPException(403, "Only library owners can do that")


@router.patch("/libraries/{library_id}")
def update_library(
    library_id: str, data: LibraryPatch, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)
):
    _owner(ctx, user, library_id)
    if ctx.mode == "local":
        assert ctx.local
        settings = ctx.local.load()
        lib = next((lib for lib in settings.libraries if lib.id == library_id), None)
        if lib is None:
            raise HTTPException(404, "Library not found")
        for field in ("name", "set_song_path", "path"):
            if getattr(data, field) is not None:
                setattr(lib, field, getattr(data, field))
        ctx.local.save(settings)
        return {"id": lib.id, "name": lib.name}
    assert ctx.sessions
    with ctx.sessions() as db:
        lib = db.get(Library, library_id)
        if lib is None:
            raise HTTPException(404, "Library not found")
        if data.name is not None:
            lib.name = data.name
        if data.set_song_path is not None:
            lib.set_song_path = data.set_song_path
        db.commit()
        return {"id": lib.id, "name": lib.name}


class DeleteLibraryIn(BaseModel):
    # Hosted app: the library's name, typed again, so it isn't deleted by a slip.
    name: str = Field(default="", max_length=255)


@router.delete("/libraries/{library_id}", status_code=204)
def delete_library(
    library_id: str,
    data: DeleteLibraryIn | None = None,
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    """Local: forgets the library (files are left alone). Server: deletes it for everyone, with its
    songs, sets and song files, for the library's owners (and its organization's admins and owners),
    with its name typed again. Songs of it in the organization's "All libraries" sets stay there by
    name only. The organization's hidden home for "All libraries" sets can't be deleted this way."""
    if ctx.mode == "local":
        assert ctx.local
        settings = ctx.local.load()
        settings.libraries = [lib for lib in settings.libraries if lib.id != library_id]
        if settings.active_library == library_id:
            settings.active_library = settings.libraries[0].id if settings.libraries else ""
        ctx.local.save(settings)
        return
    assert ctx.sessions and user
    with ctx.sessions() as db:
        lib = db.get(Library, library_id)
        role = membership_role(db, user, library_id) if lib else None
        if lib is None or role is None:
            raise HTTPException(404, "Library not found")
        if library_id in orgs.shared_sets_library_ids(db):
            raise HTTPException(
                400, "That's where the organization's All libraries sets are kept, so it can't be deleted"
            )
        if not role_at_least(role, "owner"):
            raise HTTPException(403, "Only library owners can delete a library")
        typed = (data.name if data else "").strip().casefold()
        if not typed or typed != lib.name.strip().casefold():
            raise HTTPException(400, "Type the library's name exactly to delete it")
        db.delete(lib)
        db.commit()
    # Song files are on disk, in a folder named after the library. Copies made into another
    # organization have their own folder (hard links), so they keep their files.
    accounts.remove_library_files(ctx.settings.server_attachments_dir(), [library_id])


class CopyLibraryIn(BaseModel):
    # The organization to copy it into: one you're an admin or owner of.
    org_id: str = Field(min_length=1, max_length=36)
    # The copy's name (default: the library's own); "(copy)" is added if the organization already has one.
    name: str = Field(default="", max_length=255)


# Library copies per person a day, so a script can't fill the server with copies of one library.
COPIES_PER_USER = (20, 24 * 60 * 60)


@router.post("/libraries/{library_id}/copy", status_code=201)
def copy_library(
    library_id: str, data: CopyLibraryIn, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)
):
    """Copy a whole library (songs, sets and song files) into another of your organizations, as a new
    library you own there. Needs owner access to the library and admin access to the organization,
    the same as renaming the one and adding a library to the other. Who can use it, set rosters and
    "All libraries" sets stay behind (see library_copy.py)."""
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        if db.get(Library, library_id) is None or membership_role(db, user, library_id) is None:
            raise HTTPException(404, "Library not found")
        if not role_at_least(membership_role(db, user, library_id), "owner"):
            raise HTTPException(403, "Only library owners can copy a library")
        org = db.get(Organization, data.org_id)
        role = orgs.org_role(db, user, data.org_id) if org else None
        if role is None:
            raise HTTPException(404, "Organization not found")
        if not orgs.org_role_at_least(role, "admin"):
            raise HTTPException(403, "Only organization admins can add libraries to it")
        ctx.limiter.hit(f"copy-library:{user.id}", *COPIES_PER_USER)
        try:
            result = library_copy.copy_library(
                db,
                user,
                library_id,
                org.id,
                data.name,
                attachments_root=ctx.settings.server_attachments_dir(),
                default_storage_mb=ctx.settings.org_storage_mb,
                server_max_bytes=ctx.settings.attachments_max_total_mb * 1024 * 1024,
            )
        except library_copy.CopyError as exc:
            raise HTTPException(exc.status, str(exc))
        return result.to_json()


class MemberIn(BaseModel):
    email: str = Field(max_length=255)
    role: Literal["viewer", "editor", "owner"] = "viewer"
    # Without email set up, a new account needs a starting password (with email, it gets an invite).
    password: str = Field(default="", max_length=1024)
    name: str = Field(default="", max_length=100)


@router.get("/libraries/{library_id}/members")
def list_members(library_id: str, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)):
    _server_only(ctx)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        if membership_role(db, user, library_id) is None:
            raise HTTPException(404, "Library not found")
        rows = db.execute(
            select(User, Membership.role)
            .join(Membership)
            .where(Membership.library_id == library_id)
            .order_by(User.email)
        ).all()
        return [{**_user_out(u), "role": role} for u, role in rows]


INVITES_PER_USER = (30, 60 * 60)


def find_or_invite(
    ctx: AppContext,
    db,
    tasks: BackgroundTasks,
    request: Request,
    inviter: User,
    email: str,
    name: str,
    password: str,
    place: str,
) -> tuple[User, bool]:
    """The account to add to a library or organization: the one with ``email``, or a new one.

    With email set up, a new account gets no password: it's emailed a link to choose its own (7 days).
    Nobody else picks a password for it, so whoever added it can't sign in as that person, or later
    receive another church's invite to the same address. Without email (a private server), a starting
    password is needed, as before. Returns (account, whether an invite email went out).
    """
    ctx.limiter.hit(f"invite-user:{inviter.id}", *INVITES_PER_USER)
    email = _norm_email(email)
    if not auth.looks_like_email(email):
        raise HTTPException(400, "That doesn't look like an email address")
    member = db.scalar(select(User).where(User.email == email))
    if member is not None:
        return member, False
    if not ctx.settings.email_enabled:
        if not password:
            raise HTTPException(400, "No account with that email. Give a starting password to create one.")
        try:
            return create_user(db, email, password, name.strip()), False
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    if suppressions.is_suppressed(db, email):
        raise HTTPException(400, suppressions.UNDELIVERABLE)
    _email_rate(ctx, request, email)
    try:
        member = create_user(db, email, None, name.strip(), verified=False)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    token = issue_token(db, member, "invite")
    subject, body = mail.invite_message(
        ctx.settings,
        inviter.name or inviter.email,
        place,
        mail.link(ctx.settings, f"/reset-password?token={token}&invite=1"),
    )
    tasks.add_task(mail.send, ctx.settings, email, subject, body)
    count("auth.invited")
    return member, True


def notify_added(ctx: AppContext, tasks: BackgroundTasks, member: User, inviter: User, place: str) -> None:
    """Tell someone who already has an account that they were added to ``place`` (with email set up).
    Call after committing. Nobody is told about adding themselves."""
    if not ctx.settings.email_enabled or member.id == inviter.id:
        return
    subject, body = mail.added_message(
        ctx.settings, inviter.name or inviter.email, place, mail.link(ctx.settings, "/login")
    )
    _queue_mail(ctx, tasks, member.email, subject, body)


@router.post("/libraries/{library_id}/members", status_code=201)
def add_member(
    library_id: str,
    data: MemberIn,
    request: Request,
    tasks: BackgroundTasks,
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    _server_only(ctx)
    _owner(ctx, user, library_id)
    assert ctx.sessions and user
    with ctx.sessions() as db:
        lib = db.get(Library, library_id)
        member, invited = find_or_invite(
            ctx, db, tasks, request, user, data.email, data.name, data.password,
            f"the {lib.name if lib else 'Redlark'} library",
        )
        org_id = orgs.library_org_id(db, library_id)
        if org_id:
            # Library members are always members of the library's organization.
            orgs.add_org_member(db, org_id, member, "member", keep_higher=True)
        m = db.scalar(select(Membership).where(Membership.user_id == member.id, Membership.library_id == library_id))
        added = m is None
        if m is None:
            db.add(Membership(user_id=member.id, library_id=library_id, role=data.role))
        else:
            m.role = data.role
        db.commit()
        if added and not invited:
            notify_added(ctx, tasks, member, user, f"the {lib.name if lib else 'Redlark'} library")
        return {**_user_out(member), "role": data.role, "invited": invited}


@router.delete("/libraries/{library_id}/members/{user_id}", status_code=204)
def remove_member(
    library_id: str, user_id: str, ctx: AppContext = Depends(get_ctx), user: User | None = Depends(current_user)
):
    _server_only(ctx)
    _owner(ctx, user, library_id)
    assert ctx.sessions
    with ctx.sessions() as db:
        owners = db.scalars(
            select(Membership).where(Membership.library_id == library_id, Membership.role == "owner")
        ).all()
        m = db.scalar(select(Membership).where(Membership.user_id == user_id, Membership.library_id == library_id))
        if m is None:
            return
        if m.role == "owner" and len(owners) <= 1:
            raise HTTPException(400, "A library needs at least one owner")
        db.delete(m)
        db.commit()


# ---------------------------------------------------------------- local settings


class SettingsPatch(BaseModel):
    online_url: str | None = None
    display_mode: Literal["light", "dark"] | None = None
    theme: Literal["system", "light", "dark"] | None = None
    default_view: Literal["chords", "lyrics"] | None = None
    active_library: str | None = None


def _public_settings(s: LocalSettings) -> dict:
    d = s.model_dump()
    d["remote_token"] = bool(s.remote_token)
    return d


@router.get("/settings")
def get_local_settings(ctx: AppContext = Depends(get_ctx)):
    if ctx.mode != "local":
        raise HTTPException(404, "Not available")
    assert ctx.local
    return _public_settings(ctx.local.load())


@router.patch("/settings")
def patch_local_settings(data: SettingsPatch, ctx: AppContext = Depends(get_ctx)):
    if ctx.mode != "local":
        raise HTTPException(404, "Not available")
    assert ctx.local
    s = ctx.local.load()
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    ctx.local.save(s)
    return _public_settings(s)


ROLES_ORDER = ROLES


# ---------------------------------------------------------------- conversion (song editor)


class ConvertIn(BaseModel):
    text: str
    to: Literal["opensong", "chordpro"]


@router.post("/convert")
def convert(data: ConvertIn):
    """Convert a song body between OpenSong lyrics text and ChordPro (for the editor's format toggle)."""
    from ..core.chordpro import parse_chordpro, song_to_chordpro
    from ..core.model import Song
    from ..core.opensong import parse_lyrics, sections_to_lyrics

    if data.to == "chordpro":
        cho = song_to_chordpro(Song(lyrics=sections_to_lyrics(parse_lyrics(data.text))))
        # Drop the {title: } line the exporter always writes; metadata lives in the form fields.
        body = "\n".join(line for line in cho.splitlines() if not line.startswith("{title:"))
        return {"text": body.strip() + "\n"}
    return {"text": parse_chordpro(data.text).lyrics}


@router.post("/parse-song")
async def parse_song(file: UploadFile = File(...), user: User | None = Depends(current_user)):
    """Read a song file (plain lyrics/chord sheet, ChordPro or OpenSong) to seed the new-song editor.

    Nothing is saved: returns the metadata it found and the body as OpenSong lyrics text. Signed-in
    people only (hosted), and only the first MB is read.
    """
    from ..exchange import song_from_file

    content = await file.read(1_000_001)
    if len(content) > 1_000_000:
        raise HTTPException(413, "That file is too big to be a song")
    try:
        song = song_from_file(file.filename or "", content)
    except Exception as exc:
        raise HTTPException(400, f"Could not read that file: {exc}")
    return {**song.meta(), "lyrics": song.lyrics, "tags": song.tags}

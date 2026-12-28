"""Feedback and bug reports sent from inside the app, and the site admins' list of them."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..context import AppContext
from ..db.models import Feedback, User
from .deps import current_user, get_ctx

router = APIRouter(prefix="/api/feedback", tags=["feedback"])

MAX_MESSAGE = 5000
# Enough for anyone with something to say, few enough that a stuck script can't fill the table.
PER_HOUR = 20

# The same kinds as FEEDBACK_KINDS in db/models.py.
Kind = Literal["bug", "idea", "question", "other"]


class FeedbackIn(BaseModel):
    kind: Kind = "other"
    message: str = Field(max_length=MAX_MESSAGE)
    page: str = Field(default="", max_length=500)
    app_version: str = Field(default="", max_length=64)


class FeedbackPatch(BaseModel):
    resolved: bool


def _server_only(ctx: AppContext) -> None:
    if ctx.mode != "server":
        raise HTTPException(400, "Feedback is sent from the hosted app")


def _admin(user: User | None) -> User:
    if user is None or not user.is_admin:
        raise HTTPException(403, "Only site admins can read feedback")
    return user


def _iso(dt: datetime | None) -> str | None:
    # SQLite gives back naive datetimes; they were stored in UTC.
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def _out(fb: Feedback, sender: User | None) -> dict:
    return {
        "id": fb.id,
        "kind": fb.kind,
        "message": fb.message,
        "page": fb.page,
        "app_version": fb.app_version,
        "user_agent": fb.user_agent,
        "created_at": _iso(fb.created_at),
        "resolved_at": _iso(fb.resolved_at),
        "user": {"id": sender.id, "name": sender.name, "email": sender.email} if sender else None,
    }


@router.post("", status_code=201)
def send_feedback(
    data: FeedbackIn,
    request: Request,
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    _server_only(ctx)
    assert ctx.sessions and user
    message = data.message.strip()
    if not message:
        raise HTTPException(400, "Write a few words about what happened or what you'd like")
    with ctx.sessions() as db:
        since = datetime.now(UTC) - timedelta(hours=1)
        recent = db.scalar(
            select(func.count()).select_from(Feedback).where(Feedback.user_id == user.id, Feedback.created_at >= since)
        )
        if (recent or 0) >= PER_HOUR:
            raise HTTPException(429, "You've sent a lot of feedback in the last hour. Please try again later.")
        fb = Feedback(
            user_id=user.id,
            kind=data.kind,
            message=message,
            page=data.page.strip(),
            app_version=data.app_version.strip(),
            user_agent=(request.headers.get("user-agent") or "")[:500],
        )
        db.add(fb)
        db.commit()
        return _out(fb, user)


@router.get("")
def list_feedback(
    status: Literal["open", "resolved", "all"] = "open",
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    """Newest first. Admins only."""
    _server_only(ctx)
    _admin(user)
    assert ctx.sessions
    with ctx.sessions() as db:
        q = select(Feedback, User).join(User, User.id == Feedback.user_id).order_by(Feedback.created_at.desc(), Feedback.id.desc())
        if status == "open":
            q = q.where(Feedback.resolved_at.is_(None))
        elif status == "resolved":
            q = q.where(Feedback.resolved_at.is_not(None))
        rows = db.execute(q.limit(500)).all()
        open_count = db.scalar(select(func.count()).select_from(Feedback).where(Feedback.resolved_at.is_(None)))
        return {"items": [_out(fb, sender) for fb, sender in rows], "open": open_count or 0}


@router.patch("/{feedback_id}")
def update_feedback(
    feedback_id: int,
    data: FeedbackPatch,
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    """Mark feedback as dealt with, or open again. Admins only."""
    _server_only(ctx)
    _admin(user)
    assert ctx.sessions
    with ctx.sessions() as db:
        fb = db.get(Feedback, feedback_id)
        if fb is None:
            raise HTTPException(404, "Feedback not found")
        if data.resolved and fb.resolved_at is None:
            fb.resolved_at = datetime.now(UTC)
        elif not data.resolved:
            fb.resolved_at = None
        db.commit()
        return _out(fb, db.get(User, fb.user_id))

"""Addresses Redlark no longer emails: SES reported that mail to them bounced for good, or that
someone marked a Redlark email as spam (see sns.py and api/ses.py).

Mail services judge a sender by its bounce and complaint rates, and Amazon SES can pause an account
whose rates climb. So once an address is on this list, Redlark doesn't send to it again, and the
page that would have sent an email says so instead. A site admin can allow an address again on the
Admin page, or with `redlark unsuppress-email`.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import normalize_email
from .db.models import EmailSuppression

# Shown where an email would have gone to a blocked address. It says nothing about whether the
# address has an account, so it's safe on "Forgot password?" too.
UNDELIVERABLE = (
    "Redlark can't send email to that address, because an earlier email to it bounced or was reported "
    "as spam. Check the address for typos, or use another one. To have it allowed again, write to the "
    "contact address on the Privacy policy page."
)


def is_suppressed(db: Session, email: str) -> bool:
    return db.get(EmailSuppression, normalize_email(email)) is not None


def suppress(db: Session, email: str, reason: str, detail: str = "") -> bool:
    """Stop emailing ``email``. Returns True if it wasn't blocked already. A complaint replaces a
    bounce as the reason (it's the one that matters more), never the other way round."""
    email = normalize_email(email)
    row = db.get(EmailSuppression, email)
    if row is None:
        db.add(EmailSuppression(email=email, reason=reason, detail=detail[:500], created_at=datetime.now(UTC)))
        db.flush()
        return True
    if reason == "complaint" and row.reason != "complaint":
        row.reason, row.detail = reason, detail[:500]
    return False


def allow(db: Session, email: str) -> bool:
    """Email ``email`` again. Returns True if it was blocked."""
    row = db.get(EmailSuppression, normalize_email(email))
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


def all_suppressed(db: Session) -> list[EmailSuppression]:
    return list(db.scalars(select(EmailSuppression).order_by(EmailSuppression.created_at.desc())))


def out(row: EmailSuppression) -> dict:
    return {
        "email": row.email,
        "reason": row.reason,
        "detail": row.detail,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }

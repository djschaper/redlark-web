"""Outgoing email (hosted app): account confirmation and password reset messages.

Sent over SMTP (Amazon SES and most mail services offer it), or, with ``mail_backend="console"``,
only written to the log. Messages are sent after the response, so a slow mail server doesn't hold
up the page and the timing doesn't tell anyone whether an account exists.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

from .config import Settings
from .monitoring import count

log = logging.getLogger("redlark.mail")

# Tests replace this with a list to catch messages instead of sending them.
outbox: list[EmailMessage] | None = None


def build(settings: Settings, to: str, subject: str, body: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    domain = settings.mail_from.rsplit("@", 1)[-1].strip("> ") or None
    msg["Message-ID"] = make_msgid(domain=domain)
    msg.set_content(body)
    return msg


def send(settings: Settings, to: str, subject: str, body: str) -> None:
    """Send one plain-text email. Errors are logged, not raised (this runs after the response)."""
    msg = build(settings, to, subject, body)
    if outbox is not None:
        outbox.append(msg)
        return
    try:
        if settings.mail_backend == "console":
            log.warning("Email (console backend, not sent) to %s: %s\n%s", to, subject, body)
            return
        if settings.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, context=ssl.create_default_context(), timeout=30
            )
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30)
        with server:
            if settings.smtp_security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
        count("email.sent")
    except Exception:
        count("email.failed")
        log.exception("Couldn't send email to %s (%s)", to, subject)


def link(settings: Settings, path: str) -> str:
    return settings.public_url.rstrip("/") + path


def verify_message(settings: Settings, name: str, url: str) -> tuple[str, str]:
    return (
        "Confirm your Redlark account",
        f"Hi {name},\n\n"
        "Thanks for signing up for Redlark. Open this link to confirm your email address and start using your account:\n\n"
        f"{url}\n\n"
        "The link works once and expires in 48 hours.\n\n"
        "If you didn't sign up for Redlark, you can ignore this email and no account will be used.\n",
    )


def reset_message(settings: Settings, name: str, url: str) -> tuple[str, str]:
    return (
        "Reset your Redlark password",
        f"Hi {name},\n\n"
        "Someone asked to reset the password for your Redlark account. Open this link to choose a new one:\n\n"
        f"{url}\n\n"
        "The link works once and expires in 1 hour. If you didn't ask for this, you can ignore this email "
        "and your password stays the same.\n",
    )


def already_registered_message(settings: Settings, name: str, url: str) -> tuple[str, str]:
    return (
        "You already have a Redlark account",
        f"Hi {name},\n\n"
        "Someone tried to sign up for Redlark with this email address, but it already has an account.\n\n"
        f"If it was you and you've forgotten your password, you can reset it here:\n\n{url}\n\n"
        "If it wasn't you, you can ignore this email.\n",
    )

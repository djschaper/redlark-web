"""Outgoing email (hosted app): account confirmation, password reset and email change messages.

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
    from .auth import looks_like_email

    # One recipient only: an "address" like "a@x.org, b@y.org" would mail everyone in it.
    if not looks_like_email(to):
        raise ValueError("Not a single email address")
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
    try:
        msg = build(settings, to, subject, body)
    except ValueError:
        count("email.failed")
        log.warning("Didn't send email to an invalid address (%s)", subject)
        return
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


def email_change_message(settings: Settings, name: str, url: str, old_email: str) -> tuple[str, str]:
    """Sent to the new address: opening the link makes it the account's sign-in email."""
    return (
        "Confirm your new Redlark email",
        f"Hi {name},\n\n"
        f"You asked to sign in to Redlark with this email address instead of {old_email}. "
        "Open this link to confirm it:\n\n"
        f"{url}\n\n"
        f"The link works once and expires in 24 hours. Until you open it, you still sign in with {old_email}.\n\n"
        "If you didn't ask for this, you can ignore this email and nothing changes.\n",
    )


def email_change_requested_notice(settings: Settings, name: str, new_email: str, url: str) -> tuple[str, str]:
    """Sent to the current address when someone asks to move the account to another one."""
    return (
        "Your Redlark email is about to change",
        f"Hi {name},\n\n"
        f"Someone signed in to your Redlark account asked to change its sign-in email to {new_email}. "
        "It changes only once the link we sent to that address is opened.\n\n"
        "If this was you, there's nothing else to do here.\n\n"
        "If it wasn't you, change your password now. That cancels the change and signs out every other device:\n\n"
        f"{url}\n",
    )


def email_changed_notice(settings: Settings, name: str, new_email: str, url: str) -> tuple[str, str]:
    """Sent to the old address once the change is done."""
    return (
        "Your Redlark email was changed",
        f"Hi {name},\n\n"
        f"Your Redlark account's sign-in email is now {new_email}. Emails from Redlark will go there from now on.\n\n"
        "If you didn't do this, contact Redlark right away so it can be changed back. "
        f"The contact address is on the privacy page:\n\n{url}\n",
    )


def added_message(settings: Settings, inviter: str, place: str, url: str) -> tuple[str, str]:
    """Sent to someone who already has a Redlark account when they're added to another library or
    organization, so they know it's there (and can leave it if they don't know who this is)."""
    return (
        f"{inviter} added you to {place} on Redlark",
        "Hi,\n\n"
        f"{inviter} added you to {place} on Redlark. Sign in with this email address to see it:\n\n"
        f"{url}\n\n"
        "If you belong to more than one organization, switch between them with the organization name at "
        "the top of the page. Your other organizations and libraries are unchanged.\n\n"
        "If you don't know who this is, you can leave it from Organizations in the menu. If you haven't chosen a "
        "password yet, use Forgot password? on the sign-in page.\n",
    )


def invite_message(settings: Settings, inviter: str, place: str, url: str) -> tuple[str, str]:
    """Sent to someone added to a library or organization who has no Redlark account yet."""
    return (
        f"{inviter} added you to {place} on Redlark",
        "Hi,\n\n"
        f"{inviter} added you to {place} on Redlark, a song library and set planner for worship teams. "
        "Open this link to choose a password and sign in:\n\n"
        f"{url}\n\n"
        "The link works once and expires in 7 days. If it runs out, use Forgot password? on the sign-in page "
        "with this email address.\n\n"
        "If you don't know who this is, you can ignore this email.\n",
    )

"""Process-level configuration (environment variables, prefix ``REDLARK_``)."""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


def user_data_dir() -> Path:
    # Not "Redlark": on Windows that is the same folder as v1 Electron's userData ("redlark").
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "RedlarkV2"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "RedlarkV2"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "redlark-v2"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REDLARK_", env_file=".env", extra="ignore")

    # "server": hosted multi-user app (auth + SQL libraries).
    # "local": desktop/offline app (no auth, libraries configured in the local settings file).
    mode: Literal["server", "local"] = "local"
    database_url: str = "sqlite:///./redlark.db"
    data_dir: Path = user_data_dir()
    # Public URL the server can reach itself on (Playwright loads print pages from it).
    internal_url: str = ""
    cookie_secure: bool = False
    # Local (desktop) mode answers only at localhost/127.0.0.1. Other names it may be opened at, such
    # as a computer's name on the church network with `redlark serve --host 0.0.0.0`, comma-separated.
    local_allowed_hosts: str = ""
    allow_signup: bool = False
    session_days: int = 30
    # Browser channel for PDF rendering: "chromium" (bundled with Playwright) or "msedge"/"chrome".
    pdf_browser_channel: str = ""
    static_dir: Path | None = None
    # Song attachments (audio and PDF). Hosted: where the files live (default: an "attachments"
    # folder beside a SQLite database, else in data_dir). Limits are per file and for the whole server.
    attachments_dir: Path | None = None
    attachment_max_mb: int = 50
    attachments_max_total_mb: int = 10240
    # Error reports (hosted): a Sentry project's DSN turns them on; empty means errors are only logged.
    sentry_dsn: str = ""
    sentry_environment: str = "production"

    # Hosted: how much song file space each organization gets, in MB (0 = no cap). One organization
    # can be given a different amount with `redlark set-org-storage`.
    org_storage_mb: int = 2048

    # Hosted: slow down repeated sign-ups, sign-in attempts and email requests from one address.
    # The client address comes from uvicorn's --proxy-headers (Caddy's X-Forwarded-For).
    rate_limits: bool = True
    signup_limit_per_hour: int = 10

    # Outgoing email (hosted), for confirming new accounts and resetting passwords. Email is on when
    # public_url, mail_from and smtp_host are set (or mail_backend is "console", which only logs
    # each email, for trying it out). With email off, the app works as before: no confirmation step,
    # and passwords are reset with `redlark set-password`.
    public_url: str = ""  # e.g. https://redlark.ca, used for the links in emails
    mail_from: str = ""  # e.g. Redlark <no-reply@redlark.ca>
    mail_backend: Literal["smtp", "console"] = "smtp"
    smtp_host: str = ""  # Amazon SES: email-smtp.<region>.amazonaws.com
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    # Amazon SES bounce and complaint reports: the ARN of the SNS topic SES publishes them to, which
    # posts them to /api/ses/notifications (several topics can be given, separated by commas). Empty
    # turns that address off. Addresses that bounce for good or complain aren't emailed again.
    ses_sns_topic_arn: str = ""

    @property
    def email_enabled(self) -> bool:
        if self.mode != "server" or not self.public_url or not self.mail_from:
            return False
        return self.mail_backend == "console" or bool(self.smtp_host)

    def server_attachments_dir(self) -> Path:
        if self.attachments_dir:
            return Path(self.attachments_dir)
        url = self.database_url
        if url.startswith("sqlite:///") and ":memory:" not in url:
            return Path(url[len("sqlite:///") :]).parent / "attachments"
        return Path(self.data_dir) / "attachments"


@lru_cache
def get_settings() -> Settings:
    return Settings()

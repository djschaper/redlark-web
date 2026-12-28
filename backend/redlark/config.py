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

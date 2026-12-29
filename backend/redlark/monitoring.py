"""Knowing when the hosted server has trouble: a health check for uptime monitors, and error reports.

Error reports go to Sentry when ``REDLARK_SENTRY_DSN`` is set, and are only logged otherwise.
With Sentry on, it gets: crashes and anything logged at ERROR (such as an email that couldn't be
sent) as error events that email you; WARNING and above as Sentry logs; and a few usage counts
as metrics (see ``count``). Email addresses and link tokens are taken out of all of them.
Sentry's free plan (5,000 errors a month, email alerts) is plenty for one small server, and it
groups repeats of the same error so a bad deploy sends one alert, not hundreds of emails.
Browser errors are posted to ``/api/client-errors`` and passed on from the server, so the
frontend needs no extra library and the DSN stays in the server's settings.
"""

from __future__ import annotations

import logging
import re
import shutil
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from . import __version__
from .config import Settings

log = logging.getLogger("redlark")

# The health check fails when the disk holding the database has less free space than this,
# since SQLite can't write (and backups can't be taken) on a full disk.
MIN_FREE_BYTES = 200 * 1024 * 1024


# ------------------------------------------------------------------ error reporting
# Log records at these levels go to Sentry: ERROR and above as error events (which alert), WARNING
# and above as Sentry logs. INFO and below stay in "docker compose logs app" only.
EVENT_LEVEL = logging.ERROR
LOGS_LEVEL = logging.WARNING

# Loggers kept out of Sentry entirely: the access log lists every request with its IP address.
QUIET_LOGGERS = ("uvicorn.access",)


def init_error_reporting(settings: Settings) -> bool:
    """Start sending server errors to Sentry if a DSN is configured. Returns whether it did."""
    if not settings.sentry_dsn:
        return False
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration, ignore_logger, ignore_logger_for_events

    for name in QUIET_LOGGERS:
        ignore_logger(name)
        ignore_logger_for_events(name)
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        release=f"redlark@{__version__}",
        traces_sample_rate=0.0,  # errors only: performance tracing would use up the free plan
        # Song lyrics, passwords and people's details stay out of reports: no request bodies,
        # cookies, user info or local variables, only the error and where it happened.
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_bodies": [],
            "stack_frame_variables": False,
            "database_query_data": False,
        },
        # Sentry 3 only sends logged messages when this integration is listed.
        integrations=[LoggingIntegration(level=LOGS_LEVEL, event_level=EVENT_LEVEL, breadcrumb_level=logging.INFO)],
        before_send=scrub_event,
        before_send_log=scrub_log,
    )
    return True


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TOKEN = re.compile(r"((?:token|code|key)=)[^&\s\"']+", re.IGNORECASE)


def scrub_text(value: str) -> str:
    """Email addresses and link tokens out of a message (a reset link's token works as a password)."""
    return _TOKEN.sub(r"\1[Filtered]", _EMAIL.sub("[email]", value))


def _scrub_strings(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, list):
        return [_scrub_strings(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_scrub_strings(v) for v in value)
    if isinstance(value, dict):
        return {k: _scrub_strings(v) for k, v in value.items()}
    return value


# A message that holds a whole email (with its sign-in link) is never sent, only kept in the server log.
_NEVER_SEND = ("Email (console backend",)


def scrub_log(log_item: dict[str, Any], _hint: Any = None) -> dict[str, Any] | None:
    """Last check before a Sentry log leaves the server."""
    body = str(log_item.get("body", ""))
    if body.startswith(_NEVER_SEND):
        return None
    log_item["body"] = scrub_text(body)
    attrs = log_item.get("attributes")
    if isinstance(attrs, dict):
        log_item["attributes"] = _scrub_strings(attrs)
    return log_item


def scrub_event(event: dict[str, Any], _hint: Any = None) -> dict[str, Any] | None:
    """Last check before an event leaves the server: drop anything personal that slipped through."""
    logentry = event.get("logentry")
    if isinstance(logentry, dict) and str(logentry.get("message", "")).startswith(_NEVER_SEND):
        return None
    for key in ("message", "logentry", "exception", "breadcrumbs", "extra", "contexts"):
        if key in event:
            event[key] = _scrub_strings(event[key])
    req = event.get("request")
    if isinstance(req, dict):
        for key in ("data", "cookies"):
            req.pop(key, None)
        for key in ("url", "query_string"):
            if key in req:
                req[key] = _scrub_strings(req[key])
        headers = req.get("headers")
        if isinstance(headers, dict):
            for name in list(headers):
                if name.lower() in ("cookie", "authorization", "x-forwarded-for", "x-real-ip"):
                    headers.pop(name)
    event.pop("user", None)
    return event


def report_message(message: str, *, level: str = "error", context: dict[str, Any] | None = None) -> None:
    """Send a message to Sentry when it's set up (no-op otherwise)."""
    import sentry_sdk

    if not sentry_sdk.get_client().is_active():
        return
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("source", "browser")
        if context:
            scope.set_context("browser", context)
        scope.set_level(level)
        sentry_sdk.capture_message(message)


def count(name: str, value: int = 1, **attributes: str) -> None:
    """Add to a usage count in Sentry's metrics, when Sentry is set up (no-op otherwise).
    Attributes are short labels like ``result="ok"``, never names, emails or song content."""
    import sentry_sdk

    if not sentry_sdk.get_client().is_active():
        return
    try:
        sentry_sdk.metrics.count(name, value, attributes=attributes or None)
    except Exception:  # a metrics hiccup must never break a request
        log.debug("Couldn't record metric %s", name, exc_info=True)


# ------------------------------------------------------------------ health
def check_health(ctx) -> tuple[bool, dict[str, str]]:
    """Whether the app can serve requests: its database answers, and its disk isn't full."""
    checks: dict[str, str] = {}
    ok = True
    if ctx.sessions is not None:
        try:
            with ctx.sessions() as db:
                db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:  # any failure means unhealthy
            log.exception("Health check: database query failed")
            checks["database"] = "error"
            ok = False
        folder = _data_folder(ctx.settings)
        if folder is not None:
            try:
                free = shutil.disk_usage(folder).free
            except OSError:
                free = None
            if free is None:
                checks["disk"] = "unknown"
            elif free < MIN_FREE_BYTES:
                log.error("Health check: only %d MB free on %s", free // (1024 * 1024), folder)
                checks["disk"] = "low"
                ok = False
            else:
                checks["disk"] = "ok"
    return ok, checks


def _data_folder(settings: Settings) -> Path | None:
    url = settings.database_url
    if url.startswith("sqlite:///") and ":memory:" not in url:
        return Path(url[len("sqlite:///") :]).resolve().parent
    return None


# ------------------------------------------------------------------ browser errors
class ClientError(BaseModel):
    message: str = ""
    stack: str = ""
    url: str = ""
    source: str = ""  # "error", "unhandledrejection" or "vue"


class _Limiter:
    """At most ``per_ip`` reports a minute from one address and ``total`` from everyone, so a
    page stuck in an error loop (or someone posting junk) can't flood the logs or use up Sentry."""

    def __init__(self, per_ip: int = 10, total: int = 120, window: float = 60.0):
        self.per_ip, self.total, self.window = per_ip, total, window
        self._lock = threading.Lock()
        self._all: deque[float] = deque()
        self._by_ip: dict[str, deque[float]] = {}

    def allow(self, ip: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window
        with self._lock:
            while self._all and self._all[0] < cutoff:
                self._all.popleft()
            for key in [k for k, q in self._by_ip.items() if not q or q[-1] < cutoff]:
                del self._by_ip[key]
            mine = self._by_ip.setdefault(ip, deque())
            while mine and mine[0] < cutoff:
                mine.popleft()
            if len(self._all) >= self.total or len(mine) >= self.per_ip:
                return False
            self._all.append(now)
            mine.append(now)
            return True


MAX_CLIENT_ERROR_BYTES = 16 * 1024


def router() -> APIRouter:
    r = APIRouter()
    limiter = _Limiter()
    # Reports sent on to Sentry in a day: past this they're only logged, so anyone posting junk here
    # can't use up the Sentry plan's monthly allowance and hide real errors.
    to_sentry = _Limiter(per_ip=20, total=200, window=86_400.0)

    @r.api_route("/health", methods=["GET", "HEAD"], include_in_schema=False)
    @r.api_route("/api/health", methods=["GET", "HEAD"])
    def health(request: Request):
        """For uptime monitors: 200 when the app and its database work, 503 when they don't."""
        ok, checks = check_health(request.app.state.ctx)
        body = {"status": "ok" if ok else "error", "version": __version__, **checks}
        return JSONResponse(body, status_code=200 if ok else 503, headers={"Cache-Control": "no-store"})

    @r.post("/api/client-errors", status_code=204)
    async def client_error(request: Request):
        """An error from someone's browser, logged and passed on to Sentry when it's set up."""
        raw = b""
        async for chunk in request.stream():  # stop reading once it's too big, rather than after
            raw += chunk
            if len(raw) > MAX_CLIENT_ERROR_BYTES:
                return Response(status_code=413)
        try:
            err = ClientError.model_validate_json(raw)
        except ValueError:
            return Response(status_code=400)
        ip = request.client.host if request.client else ""
        if not limiter.allow(ip):
            return Response(status_code=429)
        message = (err.message or "Unknown browser error").strip()[:500]
        context = {
            "url": err.url[:500],
            "source": err.source[:40],
            "stack": err.stack[:4000],
            "user_agent": request.headers.get("user-agent", "")[:300],
        }
        log.info("Browser error (%s) at %s: %s", context["source"] or "error", context["url"], message)
        if to_sentry.allow(ip):
            report_message(f"Browser: {message}", context=context)
        count("browser.error")
        return Response(status_code=204)

    return r

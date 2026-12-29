"""Protections that apply to every request: security headers, refusing cross-site writes, and (desktop
app) answering only to its own address. Also keeps emailed-link tokens out of the access log.
"""

from __future__ import annotations

import logging
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import Settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Pages can't be shown inside another site's frame (clickjacking), nothing is sniffed as another type,
# and links to other sites carry no path or query (reset links have a token in theirs).
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "frame-ancestors 'self'; base-uri 'self'; object-src 'none'",
}
HSTS = "max-age=31536000"

# The desktop app's local server answers only to these names, so a web page can't reach it by pointing
# a domain of its own at 127.0.0.1 (DNS rebinding). "testserver" is the test client's.
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


def _hostname(netloc: str) -> str:
    netloc = netloc.strip().lower()
    if netloc.startswith("["):  # [::1]:8000
        return netloc[1 : netloc.find("]")] if "]" in netloc else netloc
    return netloc.rsplit(":", 1)[0] if netloc.count(":") == 1 else netloc


def _origin_netloc(origin: str) -> str | None:
    m = re.match(r"^[a-z][a-z0-9+.-]*://([^/?#]+)", origin.strip().lower())
    return m.group(1) if m else None


def install(app: FastAPI, settings: Settings) -> None:
    local_hosts = LOCAL_HOSTS | {h.strip().lower() for h in settings.local_allowed_hosts.split(",") if h.strip()}

    @app.middleware("http")
    async def _protect(request: Request, call_next):
        host = request.headers.get("host", "")
        if settings.mode == "local" and _hostname(host) not in local_hosts:
            return JSONResponse({"detail": "This address isn't allowed"}, status_code=400)
        origin = request.headers.get("origin")
        if request.method in UNSAFE_METHODS and origin is not None:
            # A browser names the page a request came from. A write from another site's page (which a
            # form or fetch could send with the person's cookie) is refused; the app's own pages, the
            # desktop app and server-to-server calls (no Origin) go through.
            if _origin_netloc(origin) != host.strip().lower():
                return JSONResponse({"detail": "Requests from other sites aren't allowed"}, status_code=403)
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        if settings.cookie_secure:
            response.headers.setdefault("Strict-Transport-Security", HSTS)
        return response

    _hide_tokens_in_access_log()


class _TokenFilter(logging.Filter):
    """uvicorn logs each request's path with its query; emailed links carry ?token=..., which would
    then sit in `docker compose logs` and work for anyone who reads them."""

    _token = re.compile(r"((?:^|[?&])token=)[^&\s]+")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and any(isinstance(a, str) and "token=" in a for a in record.args):
            record.args = tuple(self._token.sub(r"\1hidden", a) if isinstance(a, str) else a for a in record.args)
        return True


def _hide_tokens_in_access_log() -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _TokenFilter) for f in access.filters):
        access.addFilter(_TokenFilter())

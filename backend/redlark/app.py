"""FastAPI application factory. Serves the JSON API and the built Vue single-page app."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Settings, get_settings
from .context import AppContext
from .monitoring import init_error_reporting
from .monitoring import router as monitoring_router
from .render.pdf import PdfUnavailable
from .storage.attachments import AttachmentError

log = logging.getLogger("redlark")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    init_error_reporting(settings)
    app = FastAPI(title="Redlark", version=__version__)
    app.state.ctx = AppContext(settings)
    from .security import install as install_protections

    install_protections(app, settings)

    from .api import account, admin, attachments, feedback, library, orgs, reports, ses, sync

    app.include_router(account.router)
    app.include_router(library.router)
    app.include_router(orgs.router)
    app.include_router(attachments.router)
    app.include_router(reports.router)
    app.include_router(sync.router)
    app.include_router(feedback.router)
    app.include_router(admin.router)
    app.include_router(ses.router)
    # /health and /api/client-errors, before the app's catch-all route below.
    app.include_router(monitoring_router())

    @app.exception_handler(PermissionError)
    async def _perm(_: Request, exc: PermissionError):
        return JSONResponse({"detail": str(exc) or "Not allowed"}, status_code=403)

    @app.exception_handler(AttachmentError)
    async def _attachment(_: Request, exc: AttachmentError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.exception_handler(PdfUnavailable)
    async def _pdf(_: Request, exc: PdfUnavailable):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    static = Path(settings.static_dir) if settings.static_dir else Path(__file__).resolve().parent / "static"
    index = static / "index.html"
    if (static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        candidate = (static / path).resolve()
        if path and candidate.is_file() and static.resolve() in candidate.parents:
            if path == "sw.js":
                # The installed app's service worker: always check for a newer one.
                return FileResponse(candidate, media_type="text/javascript", headers={"Cache-Control": "no-cache"})
            if path.endswith(".webmanifest"):
                return FileResponse(candidate, media_type="application/manifest+json")
            return FileResponse(candidate)
        if index.exists():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"detail": "Frontend not built. Run `npm run build` in frontend/."}, status_code=404)

    return app

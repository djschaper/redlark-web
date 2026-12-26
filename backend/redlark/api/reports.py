"""Reports within one library: song usage for a date range."""

from __future__ import annotations

from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response

from ..context import AppContext
from ..core.usage_report import build_report, report_csv, report_html
from ..db.models import User
from .deps import LibraryAccess, current_user, get_ctx, library_access, with_shared_sets

router = APIRouter(prefix="/api/libraries/{library_id}/reports", tags=["reports"])


@router.get("/usage")
def song_usage(
    start: date,
    end: date,
    format: Literal["json", "csv", "html"] = "json",
    name: str = Query("", max_length=255, description="Library name for the printed report's heading"),
    access: LibraryAccess = Depends(library_access),
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    try:
        # Sets made with "All libraries" count for the songs of this library they use.
        report = build_report(with_shared_sets(access, ctx, user), start, end)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if format == "csv":
        filename = f"Song usage {report.start} to {report.end}.csv"
        return Response(
            report_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
        )
    if format == "html":
        return HTMLResponse(report_html(report, name))
    return report.to_dict()

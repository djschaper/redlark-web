"""Reports within one library: the CCLI song usage report for a date range."""

from __future__ import annotations

from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response

from ..core.ccli_report import build_report, report_csv, report_html
from .deps import LibraryAccess, library_access

router = APIRouter(prefix="/api/libraries/{library_id}/reports", tags=["reports"])


@router.get("/ccli")
def ccli_report(
    start: date,
    end: date,
    format: Literal["json", "csv", "html"] = "json",
    name: str = Query("", max_length=255, description="Library name for the printed report's heading"),
    access: LibraryAccess = Depends(library_access),
):
    try:
        report = build_report(access.store, start, end)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if format == "csv":
        filename = f"CCLI report {report.start} to {report.end}.csv"
        return Response(
            report_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
        )
    if format == "html":
        return HTMLResponse(report_html(report, name))
    return report.to_dict()

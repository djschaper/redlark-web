"""Audio and PDF files attached to songs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..db.models import User
from ..storage.base import NotFound
from .deps import LibraryAccess, current_user, editable_library, library_access

router = APIRouter(prefix="/api/libraries/{library_id}", tags=["attachments"])


def _missing(what: str = "Attachment") -> HTTPException:
    return HTTPException(404, f"{what} not found")


@router.get("/songs/{song_id}/attachments")
def list_attachments(song_id: str, access: LibraryAccess = Depends(library_access)):
    try:
        return [a.to_json() for a in access.store.list_attachments(song_id)]
    except NotFound:
        raise _missing("Song")


@router.post("/songs/{song_id}/attachments", status_code=201)
def upload_attachment(
    song_id: str,
    file: UploadFile = File(...),
    label: str = Form(""),
    access: LibraryAccess = Depends(editable_library),
    user: User | None = Depends(current_user),
):
    try:
        att = access.store.add_attachment(
            song_id, file.file, file.filename or "Attachment", label=label, created_by=user.id if user else None
        )
    except NotFound:
        raise _missing("Song")
    return att.to_json()


class OrderIn(BaseModel):
    ids: list[str] = Field(min_length=1)


@router.put("/songs/{song_id}/attachments/order")
def reorder_attachments(song_id: str, data: OrderIn, access: LibraryAccess = Depends(editable_library)):
    """Set the order files are shown in: ``ids`` first to last."""
    store = access.store
    try:
        current = {a.id for a in store.list_attachments(song_id)}
    except NotFound:
        raise _missing("Song")
    if set(data.ids) - current:
        raise HTTPException(400, "Those files aren't all on this song")
    for pos, att_id in enumerate(data.ids):
        store.update_attachment(att_id, sort_order=pos)
    return [a.to_json() for a in store.list_attachments(song_id)]


@router.get("/attachments/{attachment_id}/content")
def attachment_content(attachment_id: str, access: LibraryAccess = Depends(library_access)):
    """The file itself. Supports Range requests, so an audio player can seek."""
    try:
        att = access.store.get_attachment(attachment_id)
        path = access.store.attachment_path(attachment_id)
    except NotFound:
        raise _missing()
    return FileResponse(
        path,
        media_type=att.content_type,
        filename=att.filename,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache"},
    )


class AttachmentPatch(BaseModel):
    label: str | None = Field(default=None, max_length=255)
    sort_order: int | None = None


@router.patch("/attachments/{attachment_id}")
def update_attachment(attachment_id: str, data: AttachmentPatch, access: LibraryAccess = Depends(editable_library)):
    try:
        return access.store.update_attachment(attachment_id, label=data.label, sort_order=data.sort_order).to_json()
    except NotFound:
        raise _missing()


@router.delete("/attachments/{attachment_id}", status_code=204)
def delete_attachment(attachment_id: str, access: LibraryAccess = Depends(editable_library)):
    try:
        access.store.delete_attachment(attachment_id)
    except NotFound:
        raise _missing()

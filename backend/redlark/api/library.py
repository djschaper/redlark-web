"""Songs, sets, import and export within one library."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..context import AppContext
from ..core.chordpro import parse_chordpro
from ..core.model import SetItem, Song, SongSet
from ..core.opensong import parse_lyrics, sections_to_lyrics
from ..core.tags import match_existing, tag_counts
from ..db.models import User
from ..exchange import (
    ExportFile,
    ExportItem,
    FolderChange,
    ImportTooLarge,
    analyse,
    apply_folder_changes,
    apply_import,
    export_library,
    export_set,
    export_songs,
    folder_layout,
    read_upload,
)
from ..monitoring import count
from ..render.payload import song_payload
from ..storage.base import NotFound, recent_sets, song_recency
from .deps import LibraryAccess, current_user, editable_library, get_ctx, library_access, with_shared_sets

router = APIRouter(prefix="/api/libraries/{library_id}", tags=["library"])

RECENT_SET_THRESHOLD = 12  # v1: the "recent" dot fades out over the last 12 sets


def _file_response(f: ExportFile) -> Response:
    disposition = f"attachment; filename*=UTF-8''{quote(f.filename)}"
    return Response(f.content, media_type=f.media_type, headers={"Content-Disposition": disposition})


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(404, f"Not found: {exc}")


# ---------------------------------------------------------------- songs


@router.get("/songs")
def list_songs(
    access: LibraryAccess = Depends(library_access),
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    # "Last set" counts the org's sets made with "All libraries" too.
    recency = song_recency(with_shared_sets(access, ctx, user))
    tags = access.store.song_tags()
    out = []
    for s in access.store.list_songs():
        r = recency.get(s.id)
        out.append(
            {
                "id": s.id,
                "title": s.title,
                "author": s.author,
                "key": s.key,
                "uuid": s.uuid,
                "tags": tags.get(s.id, []),
                "last_set": r.set_name if r else None,
                "recency": max(0.0, (RECENT_SET_THRESHOLD - r.index) / RECENT_SET_THRESHOLD) if r else 0.0,
            }
        )
    return out


def _song_out(store, song_id: str) -> dict:
    """A song for the app: the render payload plus its attachments."""
    out = song_payload(store.get_song(song_id), song_id)
    out["attachments"] = [a.to_json() for a in store.list_attachments(song_id)]
    return out


@router.get("/tags")
def list_tags(access: LibraryAccess = Depends(library_access)):
    """Every tag used in this library with its song count, most used first (for autocomplete)."""
    return tag_counts(access.store.song_tags().values())


@router.get("/songs/{song_id}")
def get_song(song_id: str, access: LibraryAccess = Depends(library_access)):
    try:
        return _song_out(access.store, song_id)
    except NotFound as exc:
        raise _not_found(exc)


class SongIn(BaseModel):
    title: str = Field(min_length=1)
    author: str = ""
    copyright: str = ""
    ccli: str = ""
    key: str = ""
    tempo: str = ""
    time_sig: str = ""
    capo: str = ""
    link_youtube: str = ""
    notes: str = ""
    lyrics: str = ""
    # None leaves a song's tags as they are, so a client that doesn't know about tags can't clear them.
    tags: list[str] | None = None
    # Alternative to `lyrics`: ChordPro body to convert (used by the editor's ChordPro mode).
    chordpro: str | None = None


def _apply_song(song: Song, data: SongIn, store) -> Song:
    for f in Song.META_FIELDS:
        setattr(song, f, getattr(data, f))
    if data.tags is not None:
        existing = [t["name"] for t in tag_counts(store.song_tags().values())]
        song.tags = match_existing(data.tags, existing)
    if data.chordpro is not None:
        song.lyrics = parse_chordpro(data.chordpro).lyrics
    else:
        song.lyrics = data.lyrics
    # Normalise, so what's stored is always valid OpenSong text.
    song.lyrics = sections_to_lyrics(parse_lyrics(song.lyrics)) if song.lyrics.strip() else ""
    return song


@router.post("/songs", status_code=201)
def create_song(data: SongIn, access: LibraryAccess = Depends(editable_library)):
    song = _apply_song(Song(), data, access.store)
    new_id = access.store.save_song(song)
    count("song.saved", action="new")
    return _song_out(access.store, new_id)


@router.put("/songs/{song_id}")
def update_song(song_id: str, data: SongIn, access: LibraryAccess = Depends(editable_library)):
    try:
        song = access.store.get_song(song_id)
    except NotFound as exc:
        raise _not_found(exc)
    lyrics_before = song.lyrics
    song = _apply_song(song, data, access.store)
    if data.chordpro is None and data.lyrics == lyrics_before:
        song.lyrics = lyrics_before  # untouched: keep the exact original text
    new_id = access.store.save_song(song, song_id)
    count("song.saved", action="edit")
    return _song_out(access.store, new_id)


@router.delete("/songs/{song_id}", status_code=204)
def delete_song(song_id: str, access: LibraryAccess = Depends(editable_library)):
    try:
        access.store.delete_song(song_id)
    except NotFound as exc:
        raise _not_found(exc)


# A "#rrggbb" color, or nothing.
HEX_COLOR = r"^(#[0-9a-fA-F]{6})?$"


def _chord_colors(light: str, dark: str) -> tuple[str, str] | None:
    """Chord colors for an export, light and dark (dark falls back to light), or None for the default."""
    if not light:
        return None
    return light.lower(), (dark or light).lower()


@router.get("/songs/{song_id}/export")
def export_one_song(
    song_id: str,
    format: Literal["opensong", "chordpro", "pdf", "html", "text"],
    key: str = "",
    mode: Literal["chords", "lyrics"] = "chords",
    highlight_chords: bool = False,
    chord_color: str = Query("", pattern=HEX_COLOR),
    chord_color_dark: str = Query("", pattern=HEX_COLOR),
    access: LibraryAccess = Depends(library_access),
):
    try:
        f = export_songs(
            access.store,
            [ExportItem(song_id, key)],
            format,
            mode=mode,
            highlight_chords=highlight_chords,
            chord_colors=_chord_colors(chord_color, chord_color_dark),
        )
        count("export", format=format)
        return _file_response(f)
    except NotFound as exc:
        raise _not_found(exc)


# ---------------------------------------------------------------- sets


class SetItemIn(BaseModel):
    song_id: str
    key: str = ""


class SetIn(BaseModel):
    name: str = Field(min_length=1)
    items: list[SetItemIn]
    # The day the set is for. Left out (an older app), it comes from a date at the start of the name.
    date: dt.date | None = None


def _set_out(set_id: str, s: SongSet) -> dict:
    return {
        "id": set_id,
        "name": s.name,
        "date": s.date,
        "last_modified": s.last_modified,
        "items": [{"song_id": i.song_id or None, "name": i.name, "key": i.key, "type": i.type} for i in s.items],
    }


def _set_from(store, data: SetIn) -> SongSet:
    items = []
    for i in data.items:
        try:
            title = store.get_song(i.song_id).title
        except NotFound:
            raise HTTPException(400, f"Unknown song: {i.song_id}")
        items.append(SetItem(name=title, key=i.key, song_id=i.song_id))
    return SongSet(name=data.name.strip(), items=items, date=data.date.isoformat() if data.date else "")


@router.get("/sets")
def list_sets(access: LibraryAccess = Depends(library_access)):
    return [
        {"id": s.id, "name": s.name, "date": s.date, "last_modified": s.last_modified} for s in access.store.list_sets()
    ]


@router.get("/sets/{set_id}")
def get_set(set_id: str, access: LibraryAccess = Depends(library_access)):
    try:
        return _set_out(set_id, access.store.get_set(set_id))
    except NotFound as exc:
        raise _not_found(exc)


@router.get("/offline")
def offline_bundle(
    request: Request,
    sets: int | None = Query(None, ge=1),
    access: LibraryAccess = Depends(library_access),
):
    """Everything the installed app keeps for use with no signal: every song and set (or the newest ``sets``).

    One request instead of one per song. The ETag lets a phone that already has this exact
    library skip the download (304) when it checks again.
    """
    store = access.store
    out_sets = []
    summaries = store.list_sets()
    for s in recent_sets(summaries, sets) if sets else summaries:
        try:
            out_sets.append(_set_out(s.id, store.get_set(s.id)))
        except NotFound:
            continue
    songs = []
    for s in store.list_songs():
        try:
            songs.append(_song_out(store, s.id))
        except NotFound:
            continue
    body = json.dumps(jsonable_encoder({"sets": out_sets, "songs": songs}), separators=(",", ":")).encode()
    etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": "no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


@router.get("/folder")
def folder_bundle(request: Request, access: LibraryAccess = Depends(library_access)):
    """The library as OpenSong files, for the installed app's storage folder (a folder the user picked).

    Every song and set file's text, and where each sheet music PDF and recording goes. The ETag
    lets the app skip the download (304) when nothing has changed since it last wrote the folder.
    """
    body = json.dumps(folder_layout(access.store), separators=(",", ":")).encode()
    etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": "no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


class FolderFileIn(BaseModel):
    file: str = Field(max_length=500)
    text: str = Field(max_length=2_000_000)
    id: str | None = None


class FolderChangesIn(BaseModel):
    songs: list[FolderFileIn] = []
    sets: list[FolderFileIn] = []
    delete_songs: list[str] = []
    delete_sets: list[str] = []


@router.post("/folder/changes")
def folder_changes(data: FolderChangesIn, access: LibraryAccess = Depends(editable_library)):
    """Edits made to the storage folder's files, saved as if they were made in the app."""
    return apply_folder_changes(
        access.store,
        [FolderChange(f.file, f.text, f.id) for f in data.songs],
        [FolderChange(f.file, f.text, f.id) for f in data.sets],
        data.delete_songs,
        data.delete_sets,
    )


@router.post("/sets", status_code=201)
def create_set(data: SetIn, access: LibraryAccess = Depends(editable_library)):
    """Save a set by name (overwrites a set with the same name, like v1)."""
    store = access.store
    existing = next((s.id for s in store.list_sets() if s.name == data.name.strip()), None)
    new_id = store.save_set(_set_from(store, data), existing)
    count("set.saved", action="edit" if existing else "new")
    return _set_out(new_id, store.get_set(new_id))


@router.put("/sets/{set_id}")
def update_set(set_id: str, data: SetIn, access: LibraryAccess = Depends(editable_library)):
    store = access.store
    try:
        store.get_set(set_id)
    except NotFound as exc:
        raise _not_found(exc)
    new_id = store.save_set(_set_from(store, data), set_id)
    count("set.saved", action="edit")
    return _set_out(new_id, store.get_set(new_id))


@router.delete("/sets/{set_id}", status_code=204)
def delete_set(set_id: str, access: LibraryAccess = Depends(editable_library)):
    try:
        access.store.delete_set(set_id)
    except NotFound as exc:
        raise _not_found(exc)


# ---------------------------------------------------------------- export


class ExportRequest(BaseModel):
    format: Literal["opensong", "chordpro", "pdf", "html", "text"]
    mode: Literal["chords", "lyrics"] = "chords"
    # One of: explicit items (unsaved set / selection), a saved set, or the whole library.
    items: list[SetItemIn] | None = None
    set_id: str | None = None
    all: bool = False
    name: str = ""
    combine: bool = True  # PDF/HTML/text: one document instead of a zip of files
    numbered: bool = False
    print_layout: bool = False  # HTML: lay out for printing (no toolbar), used by the Print buttons
    highlight_chords: bool = False  # PDF/HTML: chords in Redlark blue (the app's Chord color setting)
    # PDF/HTML: chords in these colors (light, dark) instead, from the app's Colors and Chord color
    chord_color: str = Field("", pattern=HEX_COLOR)
    chord_color_dark: str = Field("", pattern=HEX_COLOR)


@router.post("/export")
def export(req: ExportRequest, access: LibraryAccess = Depends(library_access)):
    store = access.store
    try:
        if req.all:
            if req.format not in ("opensong", "chordpro"):
                items = [ExportItem(s.id) for s in store.list_songs()]
                f = export_songs(
                    store,
                    items,
                    req.format,
                    mode=req.mode,
                    combine=req.combine,
                    name=req.name or "Library",
                    print_layout=req.print_layout,
                    highlight_chords=req.highlight_chords,
                    chord_colors=_chord_colors(req.chord_color, req.chord_color_dark),
                )
            else:
                f = export_library(store, req.format, name=req.name or "Library")
        elif req.set_id:
            f = export_set(
                store,
                store.get_set(req.set_id),
                req.format,
                mode=req.mode,
                combine=req.combine,
                print_layout=req.print_layout,
                highlight_chords=req.highlight_chords,
                chord_colors=_chord_colors(req.chord_color, req.chord_color_dark),
            )
        elif req.items:
            items = [ExportItem(i.song_id, i.key) for i in req.items]
            if req.format == "opensong" and req.name and req.numbered:
                f = export_set(store, _set_from(store, SetIn(name=req.name, items=req.items)), "opensong")
            else:
                f = export_songs(
                    store,
                    items,
                    req.format,
                    mode=req.mode,
                    combine=req.combine,
                    name=req.name or "Songs",
                    numbered=req.numbered,
                    print_layout=req.print_layout,
                    highlight_chords=req.highlight_chords,
                    chord_colors=_chord_colors(req.chord_color, req.chord_color_dark),
                )
        else:
            raise HTTPException(400, "Nothing selected to export")
    except NotFound as exc:
        raise _not_found(exc)
    count("export", format=req.format)
    return _file_response(f)


# ---------------------------------------------------------------- import


# One import's files together (a whole OpenSong library zip is usually a few MB).
MAX_IMPORT_BYTES = 100_000_000


@router.post("/import")
async def import_files(
    files: list[UploadFile] = File(...),
    commit: bool = Form(False),
    decisions: str = Form("{}"),
    access: LibraryAccess = Depends(library_access),
):
    """Upload OpenSong/ChordPro files or zips. ``commit=false`` previews; ``true`` saves.

    ``decisions`` is a JSON map of source file name -> "skip" | "overwrite" | "new".
    """
    # Only people who can add songs import (the preview too, since it reads the whole upload).
    access.require("editor")
    uploads, total = [], 0
    for f in files:
        # Read at most what's left of the allowance, plus a byte to tell that it went over.
        content = await f.read(MAX_IMPORT_BYTES - total + 1)
        total += len(content)
        if total > MAX_IMPORT_BYTES:
            raise HTTPException(413, f"That's more than {MAX_IMPORT_BYTES // 1_000_000} MB. Import it in smaller parts.")
        uploads.append((f.filename or "upload", content))
    try:
        candidates = analyse(access.store, read_upload(uploads))
    except ImportTooLarge as exc:
        raise HTTPException(413, str(exc))
    except Exception as exc:
        raise HTTPException(400, f"Could not read upload: {exc}")
    if not commit:
        return {
            "items": [
                {
                    "source": c.source,
                    "kind": c.kind,
                    "format": c.format,
                    "title": c.title,
                    "existing_id": c.existing_id,
                    "error": c.error,
                }
                for c in candidates
            ]
        }
    try:
        parsed = json.loads(decisions or "{}")
    except ValueError:
        raise HTTPException(400, "decisions must be JSON")
    return apply_import(access.store, candidates, parsed)

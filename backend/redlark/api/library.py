"""Songs, sets, import and export within one library."""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import uuid as uuidlib
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..context import AppContext
from ..core.chordpro import parse_chordpro
from ..core.model import SetItem, Song, SongSet
from ..core.opensong import parse_lyrics, sections_to_lyrics, stable_uuid
from ..core.tags import match_existing, tag_counts
from ..db.models import User
from ..exchange import (
    ExportFile,
    ExportItem,
    analyse,
    apply_import,
    export_library,
    export_set,
    export_songs,
    read_upload,
)
from ..render.payload import song_payload
from ..storage.attachments import AttachmentError
from ..storage.base import LibraryStore, NotFound, recent_sets, song_recency
from .deps import LibraryAccess, current_user, editable_library, get_ctx, library_access

router = APIRouter(prefix="/api/libraries/{library_id}", tags=["library"])

RECENT_SET_THRESHOLD = 12  # v1: the "recent" dot fades out over the last 12 sets


def _file_response(f: ExportFile) -> Response:
    disposition = f"attachment; filename*=UTF-8''{quote(f.filename)}"
    return Response(f.content, media_type=f.media_type, headers={"Content-Disposition": disposition})


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(404, f"Not found: {exc}")


# ---------------------------------------------------------------- songs


@router.get("/songs")
def list_songs(access: LibraryAccess = Depends(library_access)):
    recency = song_recency(access.store)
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
        return _file_response(f)
    except NotFound as exc:
        raise _not_found(exc)


# ---------------------------------------------------------------- sets


class SetItemIn(BaseModel):
    song_id: str
    key: str = ""
    # The library the song is in, when it's another one (a song picked with "All libraries").
    library_id: str | None = None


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


def _songs_elsewhere(
    access: LibraryAccess, ctx: AppContext, user: User | None, items: list[SetItemIn]
) -> dict[str, tuple[Song, LibraryStore]]:
    """The songs in ``items`` that are in other libraries, by song id, each with its library's store.

    Each other library must be one this person can open.
    """
    stores: dict[str, LibraryStore] = {}
    out: dict[str, tuple[Song, LibraryStore]] = {}
    for i in items:
        lib = i.library_id
        if not lib or lib == access.id or i.song_id in out:
            continue
        if lib not in stores:
            found = ctx.store_for(lib, user)
            if found is None:
                raise HTTPException(404, "Library not found")
            stores[lib] = found[0]
        try:
            out[i.song_id] = (stores[lib].get_song(i.song_id), stores[lib])
        except NotFound:
            raise HTTPException(400, f"Unknown song: {i.song_id}")
    return out


def _same_song_id(store: LibraryStore, song: Song) -> str | None:
    """This library's copy of a song from another library, if it has one: same title and artist."""
    want = (song.title.strip().lower(), song.author.strip().lower())
    return next((s.id for s in store.list_songs() if (s.title.strip().lower(), s.author.strip().lower()) == want), None)


def _bring_in(access: LibraryAccess, ctx: AppContext, user: User | None, data: SetIn) -> list[dict]:
    """Point a set's songs from other libraries at this library's copies, copying in the ones it
    doesn't have yet (with their audio and PDF files), so the saved set only holds its own songs:
    printing, reports, offline use and desktop sync all keep working as before.

    Returns one entry per song from elsewhere: its title, where it came from, and whether it was
    copied (False when this library already had it).
    """
    elsewhere = _songs_elsewhere(access, ctx, user, data.items)
    store = access.store
    done: dict[str, str] = {}
    out: list[dict] = []
    for i in data.items:
        if i.song_id not in elsewhere:
            continue
        if i.song_id not in done:
            song, source = elsewhere[i.song_id]
            target = _same_song_id(store, song)
            copied = target is None
            if target is None:
                copy = dataclasses.replace(song, extra=dict(song.extra), field_order=list(song.field_order))
                copy.uuid = copy.uuid or stable_uuid(copy.title)
                if store.find_song_id(uuid=copy.uuid):
                    # Another song here has this uuid (same title, another artist): saving under it would
                    # replace that song, so the copy gets a uuid of its own.
                    copy.uuid = str(uuidlib.uuid4())
                target = store.save_song(copy)
                for a in source.list_attachments(i.song_id):
                    try:
                        with source.attachment_path(a.id).open("rb") as f:
                            store.add_attachment(target, f, a.filename, label=a.label)
                    except (AttachmentError, NotFound, OSError):
                        continue  # the song still comes across; that file just stays behind
            done[i.song_id] = target
            out.append({"title": song.title, "library_id": i.library_id, "song_id": target, "copied": copied})
        i.song_id = done[i.song_id]
        i.library_id = None
    return out


class _WithSongs:
    """A library's store that also finds some songs from other libraries, to print or export an
    unsaved set that has them."""

    def __init__(self, store: LibraryStore, songs: dict[str, Song]):
        self._store = store
        self._songs = songs

    def get_song(self, song_id: str) -> Song:
        return self._songs[song_id] if song_id in self._songs else self._store.get_song(song_id)

    def __getattr__(self, name: str):
        return getattr(self._store, name)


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


@router.post("/sets", status_code=201)
def create_set(
    data: SetIn,
    access: LibraryAccess = Depends(editable_library),
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    """Save a set by name (overwrites a set with the same name, like v1).

    Songs from other libraries are copied into this one first (see _bring_in); ``brought_in`` says which.
    """
    store = access.store
    brought = _bring_in(access, ctx, user, data)
    existing = next((s.id for s in store.list_sets() if s.name == data.name.strip()), None)
    new_id = store.save_set(_set_from(store, data), existing)
    return {**_set_out(new_id, store.get_set(new_id)), "brought_in": brought}


@router.put("/sets/{set_id}")
def update_set(
    set_id: str,
    data: SetIn,
    access: LibraryAccess = Depends(editable_library),
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    store = access.store
    try:
        store.get_set(set_id)
    except NotFound as exc:
        raise _not_found(exc)
    brought = _bring_in(access, ctx, user, data)
    new_id = store.save_set(_set_from(store, data), set_id)
    return {**_set_out(new_id, store.get_set(new_id)), "brought_in": brought}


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
def export(
    req: ExportRequest,
    access: LibraryAccess = Depends(library_access),
    ctx: AppContext = Depends(get_ctx),
    user: User | None = Depends(current_user),
):
    store = access.store
    if req.items:
        # An unsaved set can hold songs from other libraries ("All libraries"); print them from there.
        elsewhere = _songs_elsewhere(access, ctx, user, req.items)
        if elsewhere:
            store = _WithSongs(store, {sid: song for sid, (song, _src) in elsewhere.items()})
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
    return _file_response(f)


# ---------------------------------------------------------------- import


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
    if commit:
        access.require("editor")
    uploads = [(f.filename or "upload", await f.read()) for f in files]
    try:
        candidates = analyse(access.store, read_upload(uploads))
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

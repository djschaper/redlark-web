"""Import and export of songs/sets in OpenSong, ChordPro, PDF, self-contained HTML and lyrics text."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal

from .core.chordpro import parse_chordpro, song_to_chordpro
from .core.lyrics import song_to_lyrics_text
from .core.model import SetItem, Song, SongSet
from .core.opensong import parse_set_xml, parse_song_xml, set_to_xml, song_to_xml, transpose_song
from .core.plaintext import looks_like_chordpro, parse_plain_text, title_from_filename
from .render.html_export import build_document
from .render.payload import song_payload
from .storage.base import LibraryStore, NotFound
from .storage.folder import safe_filename

Format = Literal["opensong", "chordpro", "pdf", "html", "text"]
Mode = Literal["chords", "lyrics"]

CHORDPRO_EXTS = {".cho", ".crd", ".chopro", ".chordpro", ".pro"}


@dataclass
class ExportItem:
    song_id: str
    key: str = ""  # target key; empty = song's own key


@dataclass
class ExportFile:
    filename: str
    content: bytes
    media_type: str


def _zip(files: Iterable[tuple[str, bytes]], name: str) -> ExportFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        used: set[str] = set()
        for path, content in files:
            base, n = path, 2
            while path in used:
                p = PurePosixPath(base)
                path = str(p.with_name(f"{p.stem} ({n}){p.suffix}"))
                n += 1
            used.add(path)
            zf.writestr(path, content)
    return ExportFile(f"{name}.zip", buf.getvalue(), "application/zip")


def _key_suffix(song: Song, key: str) -> str:
    return f" - {key}" if key else ""


def _render_doc(
    store: LibraryStore,
    items: list[ExportItem],
    title: str,
    mode: Mode,
    print_mode: bool,
    highlight_chords: bool = False,
    chord_colors: tuple[str, str] | None = None,
) -> str:
    payloads = [song_payload(store.get_song(i.song_id), i.song_id, i.key or None) for i in items]
    return build_document(
        payloads,
        title=title,
        mode=mode,
        print_mode=print_mode,
        highlight_chords=highlight_chords,
        chord_colors=chord_colors,
    )


def export_songs(
    store: LibraryStore,
    items: list[ExportItem],
    fmt: Format,
    *,
    mode: Mode = "chords",
    combine: bool = True,
    name: str = "Songs",
    numbered: bool = False,
    print_layout: bool = False,
    highlight_chords: bool = False,
    chord_colors: tuple[str, str] | None = None,
) -> ExportFile:
    """Export one or many songs. Many songs become a zip unless ``combine`` (PDF/HTML/text only).

    ``highlight_chords`` shows chords in Redlark blue in PDF and HTML, or in ``chord_colors``
    (light, dark) when given.
    """
    from .render.pdf import html_to_pdf

    if not items:
        raise ValueError("Nothing to export")
    single = len(items) == 1
    lyrics_tag = " (lyrics)" if mode == "lyrics" else ""

    if fmt == "text" and (single or combine):
        songs = [store.get_song(i.song_id) for i in items]
        text = "\n\n".join(song_to_lyrics_text(s) for s in songs)
        title = safe_filename(songs[0].title if single else name)
        return ExportFile(f"{title}.txt", text.encode("utf-8"), "text/plain; charset=utf-8")

    if fmt in ("pdf", "html") and (single or combine):
        title = store.get_song(items[0].song_id).title if single else name
        doc = _render_doc(
            store,
            items,
            title,
            mode,
            print_mode=(fmt == "pdf" or print_layout),
            highlight_chords=highlight_chords,
            chord_colors=chord_colors,
        )
        if single:
            song = store.get_song(items[0].song_id)
            title = safe_filename(song.title) + _key_suffix(song, items[0].key)
        else:
            title = safe_filename(name)
        title += lyrics_tag
        if fmt == "pdf":
            return ExportFile(f"{title}.pdf", html_to_pdf(doc), "application/pdf")
        return ExportFile(f"{title}.html", doc.encode("utf-8"), "text/html")

    files: list[tuple[str, bytes]] = []
    for n, item in enumerate(items, 1):
        song = store.get_song(item.song_id)
        if item.key:
            song = transpose_song(song, item.key)
        prefix = f"{n:02d} " if numbered else ""
        base = prefix + safe_filename(song.title)
        if fmt == "opensong":
            files.append((f"Songs/{base}" if not single else base, song_to_xml(song).encode("utf-8")))
        elif fmt == "chordpro":
            files.append((base + ".cho", song_to_chordpro(song).encode("utf-8")))
        elif fmt == "text":
            files.append((base + ".txt", song_to_lyrics_text(song).encode("utf-8")))
        elif fmt == "html":
            doc = _render_doc(store, [item], song.title, mode, False, highlight_chords, chord_colors)
            files.append((base + lyrics_tag + ".html", doc.encode("utf-8")))
        elif fmt == "pdf":
            doc = _render_doc(store, [item], song.title, mode, True, highlight_chords, chord_colors)
            files.append((base + _key_suffix(song, item.key) + lyrics_tag + ".pdf", html_to_pdf(doc)))
        else:
            raise ValueError(f"Unknown format: {fmt}")

    if single:
        fname, content = files[0]
        media = {"opensong": "application/xml", "chordpro": "text/plain"}.get(fmt, "application/octet-stream")
        return ExportFile(PurePosixPath(fname).name, content, media)
    return _zip(files, safe_filename(name))


def export_set(
    store: LibraryStore,
    song_set: SongSet,
    fmt: Format,
    *,
    mode: Mode = "chords",
    combine: bool = True,
    print_layout: bool = False,
    highlight_chords: bool = False,
    chord_colors: tuple[str, str] | None = None,
) -> ExportFile:
    items = [ExportItem(i.song_id, i.key) for i in song_set.items if i.song_id]
    if fmt == "opensong":
        files = [(f"Sets/{safe_filename(song_set.name)}", set_to_xml(song_set).encode("utf-8"))]
        for item in items:
            song = store.get_song(item.song_id)
            files.append((f"Songs/{safe_filename(song.title)}", song_to_xml(song).encode("utf-8")))
        return _zip(files, safe_filename(song_set.name))
    return export_songs(
        store,
        items,
        fmt,
        mode=mode,
        combine=combine,
        name=song_set.name,
        numbered=True,
        print_layout=print_layout,
        highlight_chords=highlight_chords,
        chord_colors=chord_colors,
    )


def export_library(store: LibraryStore, fmt: Literal["opensong", "chordpro"], name: str = "Library") -> ExportFile:
    files: list[tuple[str, bytes]] = []
    for summary in store.list_songs():
        song = store.get_song(summary.id)
        if fmt == "opensong":
            files.append((f"Songs/{safe_filename(song.title)}", song_to_xml(song).encode("utf-8")))
        else:
            files.append((f"{safe_filename(song.title)}.cho", song_to_chordpro(song).encode("utf-8")))
    if fmt == "opensong":
        for s in store.list_sets():
            files.append((f"Sets/{safe_filename(s.name)}", set_to_xml(store.get_set(s.id)).encode("utf-8")))
    return _zip(files, safe_filename(name))


def _unique_name(name: str, used: set[str]) -> str:
    """``name``, or ``name (2)`` and so on when taken. Compared without case, as on Windows and macOS."""
    out, n = name, 2
    while out.lower() in used:
        out = f"{name} ({n})"
        n += 1
    used.add(out.lower())
    return out


def folder_layout(store: LibraryStore) -> dict:
    """A library as the files of an OpenSong folder, for the installed app's storage folder.

    Same layout as a folder library: ``Songs/<title>`` and ``Sets/<name>`` as OpenSong files, and
    each song's sheet music and recordings in ``Attachments/<song file name>/``. Returns the text of
    every song and set file and where each attachment goes; the app downloads attachments itself.
    """
    songs: list[dict] = []
    sets: list[dict] = []
    attachments: list[dict] = []
    used_songs: set[str] = set()
    for summary in store.list_songs():
        try:
            song = store.get_song(summary.id)
        except NotFound:
            continue
        name = _unique_name(safe_filename(song.title), used_songs)
        songs.append({"id": summary.id, "file": f"Songs/{name}", "text": song_to_xml(song)})
        used_files: set[str] = set()
        for a in store.list_attachments(summary.id):
            filename = _unique_name(a.filename or "file", used_files)
            attachments.append(
                {"id": a.id, "song_id": summary.id, "kind": a.kind, "file": f"Attachments/{name}/{filename}"}
            )
    used_sets: set[str] = set()
    for summary in store.list_sets():
        try:
            song_set = store.get_set(summary.id)
        except NotFound:
            continue
        name = _unique_name(safe_filename(song_set.name), used_sets)
        sets.append({"id": summary.id, "file": f"Sets/{name}", "text": set_to_xml(song_set)})
    return {"songs": songs, "sets": sets, "attachments": attachments}


@dataclass
class FolderChange:
    file: str  # path in the library's folder, such as "Songs/Amazing Grace"
    text: str
    id: str | None = None  # the song or set it was written for; None for a file new to the folder


def apply_folder_changes(
    store: LibraryStore,
    songs: list[FolderChange],
    sets: list[FolderChange],
    delete_songs: list[str],
    delete_sets: list[str],
) -> dict:
    """Save edits made to a storage folder's files as if they were made in the app.

    An edited song or set file replaces that song or set (keeping its id), a new file adds one
    (OpenSong, ChordPro or a plain chord sheet, as Import reads them), and the ids in
    ``delete_songs`` and ``delete_sets`` are deleted. Songs go first so sets can find them.
    Returns what was saved: ``{"saved": [{file, kind, id}], "deleted": n, "errors": [{file, error}]}``.
    """
    import uuid as uuidlib

    saved: list[dict] = []
    errors: list[dict] = []
    for change in songs:
        name = PurePosixPath(change.file).name
        try:
            _fmt, song = song_from_text(change.text, name)
            if change.id:
                song.uuid = store.get_song(change.id).uuid
                new_id = store.save_song(song, change.id)
            else:
                if store.find_song_id(uuid=song.uuid):
                    song.uuid = str(uuidlib.uuid4())  # same title as a song already here: keep both
                new_id = store.save_song(song)
            saved.append({"file": change.file, "kind": "song", "id": new_id})
        except Exception as exc:  # a file that can't be read, or a song deleted meanwhile
            errors.append({"file": change.file, "error": str(exc) or exc.__class__.__name__})
    for change in sets:
        name = PurePosixPath(change.file).name
        try:
            if not re.search(r"<set[\s>]", change.text.lstrip()[:500]):
                raise ValueError("This isn't an OpenSong set file")
            song_set = parse_set_xml(change.text.encode("utf-8"), name)
            for item in song_set.items:
                item.song_id = store.find_song_id(title=item.name) or ""
            if change.id:
                store.get_set(change.id)  # still there
            new_id = store.save_set(song_set, change.id)
            saved.append({"file": change.file, "kind": "set", "id": new_id})
        except Exception as exc:
            errors.append({"file": change.file, "error": str(exc) or exc.__class__.__name__})
    deleted = 0
    for song_id in delete_songs:
        try:
            store.delete_song(song_id)
            deleted += 1
        except NotFound:
            pass
    for set_id in delete_sets:
        try:
            store.delete_set(set_id)
            deleted += 1
        except NotFound:
            pass
    return {"saved": saved, "deleted": deleted, "errors": errors}


# ------------------------------------------------------------------ import


@dataclass
class ImportCandidate:
    source: str  # file name inside the upload
    kind: Literal["song", "set"]
    format: Literal["opensong", "chordpro", "text"]
    title: str
    existing_id: str | None = None
    error: str = ""
    song: Song | None = field(default=None, repr=False)
    song_set: SongSet | None = field(default=None, repr=False)


def _decode(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", "replace")


def song_from_text(text: str, filename: str) -> tuple[Literal["opensong", "chordpro", "text"], Song]:
    """Read one song file's text: OpenSong XML, ChordPro, or a plain lyrics/chord sheet."""
    stripped = text.lstrip()
    if stripped.startswith("<") and re.search(r"<song[\s>]", stripped[:500]):
        return "opensong", parse_song_xml(text.encode("utf-8"), PurePosixPath(filename).name)
    if PurePosixPath(filename).suffix.lower() in CHORDPRO_EXTS or looks_like_chordpro(text):
        return "chordpro", parse_chordpro(text, fallback_title=title_from_filename(filename))
    return "text", parse_plain_text(text, filename)


def song_from_file(filename: str, content: bytes) -> Song:
    return song_from_text(_decode(content), filename)[1]


def _classify(name: str, content: bytes) -> ImportCandidate | None:
    path = PurePosixPath(name.replace("\\", "/"))
    base = path.name
    if not base or base.startswith(".") or base.lower() in ("desktop.ini", "thumbs.db"):
        return None
    suffix = path.suffix.lower()
    text = _decode(content)
    stripped = text.lstrip()
    try:
        if suffix in CHORDPRO_EXTS or (suffix == ".txt" and not stripped.startswith("<")):
            fmt, song = song_from_text(text, base)
            return ImportCandidate(name, "song", fmt, song.title, song=song)
        if stripped.startswith("<"):
            if re.search(r"<song[\s>]", stripped[:500]):
                song = parse_song_xml(text.encode("utf-8"), base)
                return ImportCandidate(name, "song", "opensong", song.title, song=song)
            if re.search(r"<set[\s>]", stripped[:500]):
                song_set = parse_set_xml(text.encode("utf-8"), base)
                return ImportCandidate(name, "set", "opensong", base, song_set=song_set)
    except Exception as exc:  # malformed file
        return ImportCandidate(name, "song", "opensong", base, error=str(exc) or exc.__class__.__name__)
    return None


# Limits on what a zip may expand to, so a small zip can't fill the server's memory.
ZIP_MAX_FILES = 5_000
ZIP_MAX_FILE_BYTES = 5_000_000
ZIP_MAX_TOTAL_BYTES = 200_000_000


class ImportTooLarge(ValueError):
    """An upload that would expand to more than Redlark reads in one import."""


def read_upload(files: list[tuple[str, bytes]]) -> list[ImportCandidate]:
    """Expand zips and classify every file as an OpenSong song/set or a ChordPro song."""
    out: list[ImportCandidate] = []
    for name, content in files:
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                entries = [i for i in zf.infolist() if not i.is_dir() and i.file_size <= ZIP_MAX_FILE_BYTES]
                if len(entries) > ZIP_MAX_FILES:
                    raise ImportTooLarge(f"That zip has more than {ZIP_MAX_FILES} files. Import it in smaller parts.")
                read = 0
                for info in entries:
                    # file_size is what the zip says; count what really comes out, in case it lies.
                    with zf.open(info) as fh:
                        data = fh.read(ZIP_MAX_FILE_BYTES + 1)
                    if len(data) > ZIP_MAX_FILE_BYTES:
                        continue
                    read += len(data)
                    if read > ZIP_MAX_TOTAL_BYTES:
                        raise ImportTooLarge("That zip expands to more than 200 MB. Import it in smaller parts.")
                    cand = _classify(info.filename, data)
                    if cand:
                        out.append(cand)
        else:
            cand = _classify(name, content)
            if cand:
                out.append(cand)
    return out


def analyse(store: LibraryStore, candidates: list[ImportCandidate]) -> list[ImportCandidate]:
    sets = {s.name: s.id for s in store.list_sets()}
    for c in candidates:
        if c.song:
            c.existing_id = store.find_song_id(uuid=c.song.uuid, title=c.song.title)
        elif c.song_set:
            c.existing_id = sets.get(c.song_set.name)
    return candidates


Decision = Literal["skip", "overwrite", "new"]


def apply_import(
    store: LibraryStore, candidates: list[ImportCandidate], decisions: dict[str, Decision]
) -> dict[str, int]:
    """Save candidates; songs first so sets can resolve their song references."""
    counts = {"songs": 0, "sets": 0, "skipped": 0, "errors": 0}
    for c in sorted(candidates, key=lambda c: c.kind != "song"):
        if c.error:
            counts["errors"] += 1
            continue
        decision = decisions.get(c.source, "overwrite" if c.existing_id else "new")
        if decision == "skip":
            counts["skipped"] += 1
            continue
        if c.song:
            song = c.song
            target = c.existing_id if decision == "overwrite" else None
            if decision == "new" and c.existing_id:
                import uuid as uuidlib

                song.uuid = str(uuidlib.uuid4())
            store.save_song(song, target, keep_timestamp=True)
            counts["songs"] += 1
        elif c.song_set:
            items: list[SetItem] = []
            for item in c.song_set.items:
                item.song_id = store.find_song_id(title=item.name) or ""
                items.append(item)
            c.song_set.items = items
            store.save_set(c.song_set, c.existing_id if decision == "overwrite" else None)
            counts["sets"] += 1
    return counts


__all__ = [
    "ExportFile",
    "ExportItem",
    "ImportCandidate",
    "NotFound",
    "analyse",
    "apply_import",
    "export_library",
    "export_set",
    "export_songs",
    "read_upload",
]

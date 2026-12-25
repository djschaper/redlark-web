"""A library backed directly by an OpenSong folder (``Songs/`` and ``Sets/``), as v1 did.

Song and set ids are their file names. Files are re-read only when their mtime/size change, so a
library on a synced drive (e.g. Google Drive) stays cheap to list.

Attachments are plain files in ``Attachments/<song file name>/``, outside ``Songs/`` so OpenSong
doesn't see them. ``.redlark/attachments.json`` keeps what OpenSong files have no room for: each
file's label, order and hash.
"""

from __future__ import annotations

import base64
import binascii
import copy
import json
import os
import re
import stat
import threading
from datetime import UTC
from pathlib import Path
from typing import BinaryIO

from ..core.model import Song, SongSet
from ..core.opensong import now_iso, parse_set_xml, parse_song_xml, set_to_xml, song_to_xml
from .attachments import (
    Attachment,
    AttachmentConfig,
    AttachmentError,
    clean_filename,
    detect,
    file_sha256,
    receive,
    unique_name,
)
from .base import NotFound, SetSummary, SongSummary, set_date, sort_sets, with_date

SONGS_SUB_FOLDER = "Songs"
SETS_SUB_FOLDER = "Sets"
ATTACHMENTS_SUB_FOLDER = "Attachments"
META_FOLDER = ".redlark"
ATTACHMENTS_README = """These are the audio recordings and sheet music (PDF) attached to songs in Redlark.

Each folder is named after a song file in the Songs folder and holds that song's files, as ordinary
MP3, M4A, WAV, OGG or PDF files that open in any player or PDF reader. Redlark keeps each file's
label and order in .redlark/attachments.json, next to this folder.
"""
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_filename(name: str) -> str:
    name = _BAD_CHARS.sub("", name).strip().rstrip(".")
    # OpenSong song/set files have no extension; v1 skipped any file containing a dot.
    name = name.replace(".", "")
    return name or "Untitled"


def _mtime_iso(p: Path, st: os.stat_result | None = None) -> str:
    from datetime import datetime

    ts = datetime.fromtimestamp((st or p.stat()).st_mtime, UTC)
    return ts.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _set_mtime(p: Path, iso: str) -> None:
    from datetime import datetime

    try:
        ts = datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
        os.utime(p, (ts, ts))
    except ValueError:
        pass


def _is_entry(p: Path) -> bool:
    return p.is_file() and "." not in p.name


def _entries(folder: Path) -> list[os.DirEntry]:
    """Song/set files in ``folder``. ``os.scandir`` gets the file type (and, on Windows, the stat)
    with the listing, so this avoids a per-file stat call, which is slow on synced drives."""
    with os.scandir(folder) as it:
        return [e for e in it if "." not in e.name and e.is_file()]


class FolderStore:
    def __init__(
        self,
        root: str | os.PathLike,
        set_song_path: str = "/",
        read_only: bool = False,
        max_attachment_bytes: int = AttachmentConfig.max_bytes,
    ):
        self.root = Path(root)
        self.set_song_path = set_song_path or "/"
        self.read_only = read_only
        self.max_attachment_bytes = max_attachment_bytes
        self._cache: dict[Path, tuple[tuple[float, int], object]] = {}
        self._lock = threading.Lock()
        self._index_lock = threading.RLock()

    @property
    def songs_dir(self) -> Path:
        return self.root / SONGS_SUB_FOLDER

    @property
    def sets_dir(self) -> Path:
        return self.root / SETS_SUB_FOLDER

    @property
    def attachments_dir(self) -> Path:
        return self.root / ATTACHMENTS_SUB_FOLDER

    @property
    def index_path(self) -> Path:
        return self.root / META_FOLDER / "attachments.json"

    # ------------------------------------------------------------ helpers
    def _cached(self, path: Path, loader, st: os.stat_result | None = None):
        st = st or path.stat()
        sig = (st.st_mtime, st.st_size)
        with self._lock:
            hit = self._cache.get(path)
            if hit and hit[0] == sig:
                return hit[1]
        value = loader(path)
        with self._lock:
            self._cache[path] = (sig, value)
        return value

    def _song_path(self, song_id: str) -> Path:
        p = self.songs_dir / song_id
        if p.parent != self.songs_dir or not _is_entry(p):
            raise NotFound(song_id)
        return p

    def _set_path(self, set_id: str) -> Path:
        p = self.sets_dir / set_id
        if p.parent != self.sets_dir or not _is_entry(p):
            raise NotFound(set_id)
        return p

    def _load_song(self, path: Path, st: os.stat_result | None = None) -> Song:
        def load(p: Path) -> Song:
            song = parse_song_xml(p.read_bytes(), p.name)
            if not song.last_modified:
                song.last_modified = _mtime_iso(p)
            return song

        return self._cached(path, load, st)

    def _check_writable(self) -> None:
        if self.read_only:
            raise PermissionError("This library is read-only")

    # ------------------------------------------------------------ songs
    def list_songs(self) -> list[SongSummary]:
        if not self.songs_dir.is_dir():
            return []
        out = []
        for e in _entries(self.songs_dir):
            p = Path(e.path)
            try:
                s = self._load_song(p, e.stat())
                out.append(SongSummary(p.name, p.name, s.author, s.key, s.uuid, s.last_modified))
            except Exception:  # unreadable file: still list it by name
                out.append(SongSummary(p.name, p.name))
        out.sort(key=lambda s: s.title.lower())
        return out

    def song_tags(self) -> dict[str, list[str]]:
        if not self.songs_dir.is_dir():
            return {}
        out = {}
        for e in _entries(self.songs_dir):
            try:
                tags = self._load_song(Path(e.path), e.stat()).tags
            except Exception:  # unreadable file: no tags
                continue
            if tags:
                out[e.name] = tags
        return out

    def get_song(self, song_id: str) -> Song:
        return copy.deepcopy(self._load_song(self._song_path(song_id)))

    def find_song_id(self, *, uuid: str = "", title: str = "") -> str | None:
        songs = self.list_songs()
        if uuid:
            for s in songs:
                if s.uuid == uuid:
                    return s.id
        if title:
            want = title.strip().lower()
            for s in songs:
                if s.title.lower() == want:
                    return s.id
        return None

    def save_song(self, song: Song, song_id: str | None = None, *, keep_timestamp: bool = False) -> str:
        self._check_writable()
        self.songs_dir.mkdir(parents=True, exist_ok=True)
        new_id = safe_filename(song.title)
        if song_id and song_id != new_id:
            # Title changed: rename the file, keeping the old one if the new name is taken.
            old = self._song_path(song_id)
            if (self.songs_dir / new_id).exists():
                new_id = song_id
            else:
                old.unlink()
                self._move_song_attachments(song_id, new_id)
        elif not song_id and (self.songs_dir / new_id).exists():
            base, n = new_id, 2
            while (self.songs_dir / f"{base} ({n})").exists():
                n += 1
            new_id = f"{base} ({n})"
        if not keep_timestamp or not song.last_modified:
            song.last_modified = now_iso()
        (self.songs_dir / new_id).write_text(song_to_xml(song), encoding="utf-8")
        return new_id

    def delete_song(self, song_id: str) -> None:
        self._check_writable()
        self._song_path(song_id).unlink()
        self._trash_song_attachments(song_id)

    # ------------------------------------------------------------ sets
    def list_sets(self) -> list[SetSummary]:
        if not self.sets_dir.is_dir():
            return []
        out = []
        for e in _entries(self.sets_dir):
            path, st = Path(e.path), e.stat()
            try:
                stored = self._parsed_set(path, st).date
            except (OSError, SyntaxError):  # unreadable or not XML: still listed, dated by its name
                stored = ""
            d = set_date(e.name, stored)
            out.append(SetSummary(e.name, e.name, _mtime_iso(path, st), d.isoformat() if d else ""))
        return sort_sets(out)

    def _parsed_set(self, path: Path, st: os.stat_result) -> SongSet:
        return self._cached(path, lambda p: parse_set_xml(p.read_bytes(), p.name), st)

    def get_set(self, set_id: str) -> SongSet:
        path = self.sets_dir / set_id
        try:
            st = path.stat()
        except OSError:
            raise NotFound(set_id) from None
        if path.parent != self.sets_dir or "." in path.name or not stat.S_ISREG(st.st_mode):
            raise NotFound(set_id)
        song_set: SongSet = with_date(copy.deepcopy(self._parsed_set(path, st)))
        song_set.last_modified = _mtime_iso(path, st)
        names = {e.name for e in _entries(self.songs_dir)} if self.songs_dir.is_dir() else set()
        for item in song_set.items:
            item.song_id = item.name if item.name in names else ""
        return song_set

    def save_set(self, song_set: SongSet, set_id: str | None = None, *, keep_timestamp: bool = False) -> str:
        self._check_writable()
        self.sets_dir.mkdir(parents=True, exist_ok=True)
        with_date(song_set)
        new_id = safe_filename(song_set.name)
        for item in song_set.items:
            if item.song_id:
                item.name = item.song_id
        target = self.sets_dir / new_id
        target.write_text(set_to_xml(song_set, self.set_song_path), encoding="utf-8")
        if keep_timestamp and song_set.last_modified:
            _set_mtime(target, song_set.last_modified)
        if set_id and set_id != new_id:
            try:
                self._set_path(set_id).unlink()
            except NotFound:
                pass
        return new_id

    def delete_set(self, set_id: str) -> None:
        self._check_writable()
        self._set_path(set_id).unlink()

    # ------------------------------------------------------------ attachments
    @staticmethod
    def _att_id(song_id: str, filename: str) -> str:
        return base64.urlsafe_b64encode(f"{song_id}/{filename}".encode()).decode().rstrip("=")

    def _split_id(self, attachment_id: str) -> tuple[str, str]:
        try:
            raw = base64.urlsafe_b64decode(attachment_id + "=" * (-len(attachment_id) % 4)).decode()
        except (binascii.Error, UnicodeDecodeError):
            raise NotFound(attachment_id) from None
        song_id, _, filename = raw.partition("/")
        if not song_id or not filename or "/" in filename or "\\" in filename or filename.startswith("."):
            raise NotFound(attachment_id)
        return song_id, filename

    def _song_att_dir(self, song_id: str) -> Path:
        d = self.attachments_dir / song_id
        if d.parent != self.attachments_dir or song_id.startswith("."):
            raise NotFound(song_id)
        return d

    def _load_index(self) -> dict:
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("songs"), dict):
                return data
        except (OSError, ValueError):
            pass
        return {"version": 1, "songs": {}}

    def _save_index(self, data: dict) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_name(self.index_path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.index_path)

    def _entries_for(self, index: dict, song_id: str) -> dict:
        song = index["songs"].setdefault(song_id, {})
        return song.setdefault("files", {})

    def _scan(self, song_id: str, index: dict) -> tuple[list[Attachment], bool]:
        """Attachments of one song, refreshing cached hashes. Returns (attachments, index changed)."""
        folder = self._song_att_dir(song_id)
        if not folder.is_dir():
            return [], False
        entries = self._entries_for(index, song_id)
        changed = False
        out: list[Attachment] = []
        with os.scandir(folder) as it:
            files = [e for e in it if e.is_file() and not e.name.startswith(".")]
        for e in files:
            st = e.stat()
            path = Path(e.path)
            try:
                with path.open("rb") as f:
                    found = detect(f.read(64))
            except OSError:
                continue
            if found is None:
                continue  # not an audio or PDF file: leave it alone
            meta = entries.get(e.name) or {}
            if meta.get("size") != st.st_size or meta.get("mtime") != st.st_mtime_ns or not meta.get("sha256"):
                meta = {**meta, "size": st.st_size, "mtime": st.st_mtime_ns, "sha256": file_sha256(path)}
                meta.setdefault("created_at", _mtime_iso(path, st))
                entries[e.name] = meta
                changed = True
            modified = max(_mtime_iso(path, st), meta.get("updated_at", ""))
            out.append(
                Attachment(
                    id=self._att_id(song_id, e.name),
                    song_id=song_id,
                    kind=found.kind,
                    filename=e.name,
                    label=meta.get("label", ""),
                    content_type=found.content_type,
                    size_bytes=st.st_size,
                    sha256=meta["sha256"],
                    sort_order=int(meta.get("sort_order", 0)),
                    created_at=meta.get("created_at", ""),
                    updated_at=modified,
                )
            )
        gone = set(entries) - {e.name for e in files}
        for name in gone:
            del entries[name]
            changed = True
        out.sort(key=lambda a: (a.sort_order, a.filename.lower()))
        return out, changed

    def _with_index(self, fn):
        with self._index_lock:
            index = self._load_index()
            result, changed = fn(index)
            if changed and not self.read_only:
                try:
                    self._save_index(index)
                except OSError:
                    pass  # only a cache of hashes; worked out again next time
            return result

    def list_attachments(self, song_id: str) -> list[Attachment]:
        self._song_path(song_id)
        return self._with_index(lambda index: self._scan(song_id, index))

    def all_attachments(self) -> list[Attachment]:
        if not self.attachments_dir.is_dir():
            return []
        songs = {e.name for e in _entries(self.songs_dir)} if self.songs_dir.is_dir() else set()

        def scan_all(index: dict):
            out, changed = [], False
            with os.scandir(self.attachments_dir) as it:
                folders = sorted(e.name for e in it if e.is_dir() and e.name in songs)
            for song_id in folders:
                atts, c = self._scan(song_id, index)
                out.extend(atts)
                changed = changed or c
            return out, changed

        return self._with_index(scan_all)

    def get_attachment(self, attachment_id: str) -> Attachment:
        song_id, filename = self._split_id(attachment_id)
        try:
            atts = self.list_attachments(song_id)
        except NotFound:
            raise NotFound(attachment_id) from None
        for a in atts:
            if a.filename == filename:
                return a
        raise NotFound(attachment_id)

    def attachment_path(self, attachment_id: str) -> Path:
        song_id, filename = self._split_id(attachment_id)
        self.get_attachment(attachment_id)
        return self._song_att_dir(song_id) / filename

    def _write_readme(self) -> None:
        readme = self.attachments_dir / "README.txt"
        if not readme.exists():
            readme.write_text(ATTACHMENTS_README, encoding="utf-8")

    def _store(
        self,
        song_id: str,
        src: BinaryIO,
        filename: str,
        *,
        label: str,
        sort_order: int | None,
        updated_at: str,
        replace: bool,
    ) -> Attachment:
        self._check_writable()
        self._song_path(song_id)
        folder = self._song_att_dir(song_id)
        self.attachments_dir.mkdir(parents=True, exist_ok=True)
        self._write_readme()
        got = receive(src, folder, self.max_attachment_bytes)
        try:
            with self._index_lock:
                index = self._load_index()
                current, _ = self._scan(song_id, index)
                name = clean_filename(filename, got.detected)
                taken = {p.name for p in folder.iterdir() if not p.name.startswith(".")}
                if not replace:
                    name = unique_name(name, taken)
                existing = next((a for a in current if a.filename.lower() == name.lower()), None)
                if existing:
                    name = existing.filename
                target = folder / name
                os.replace(got.path, target)
                if updated_at:
                    _set_mtime(target, updated_at)
                entries = self._entries_for(index, song_id)
                st = target.stat()
                meta = entries.get(name, {})
                meta.update(
                    size=st.st_size,
                    mtime=st.st_mtime_ns,
                    sha256=got.sha256,
                    label=label.strip()[:255],
                    updated_at=updated_at or now_iso(),
                )
                meta.setdefault("created_at", now_iso())
                if sort_order is not None:
                    meta["sort_order"] = sort_order
                elif "sort_order" not in meta:
                    meta["sort_order"] = max((a.sort_order for a in current), default=-1) + 1
                entries[name] = meta
                self._save_index(index)
        except BaseException:
            got.path.unlink(missing_ok=True)
            raise
        return self.get_attachment(self._att_id(song_id, name))

    def add_attachment(
        self, song_id: str, src: BinaryIO, filename: str, *, label: str = "", created_by: str | None = None
    ) -> Attachment:
        return self._store(song_id, src, filename, label=label, sort_order=None, updated_at="", replace=False)

    def put_attachment(
        self,
        song_id: str,
        src: BinaryIO,
        filename: str,
        *,
        label: str = "",
        sort_order: int | None = None,
        updated_at: str = "",
    ) -> Attachment:
        return self._store(
            song_id, src, filename, label=label, sort_order=sort_order, updated_at=updated_at, replace=True
        )

    def update_attachment(
        self, attachment_id: str, *, label: str | None = None, sort_order: int | None = None
    ) -> Attachment:
        self._check_writable()
        song_id, filename = self._split_id(attachment_id)
        self.get_attachment(attachment_id)
        with self._index_lock:
            index = self._load_index()
            meta = self._entries_for(index, song_id).setdefault(filename, {})
            if label is not None:
                meta["label"] = label.strip()[:255]
            if sort_order is not None:
                meta["sort_order"] = sort_order
            meta["updated_at"] = now_iso()
            self._save_index(index)
        return self.get_attachment(attachment_id)

    def delete_attachment(self, attachment_id: str) -> None:
        self._check_writable()
        path = self.attachment_path(attachment_id)
        song_id, _ = self._split_id(attachment_id)
        path.unlink()
        self.list_attachments(song_id)  # drops it from the index
        folder = self._song_att_dir(song_id)
        try:
            folder.rmdir()  # only if now empty
        except OSError:
            pass

    def _move_song_attachments(self, old_id: str, new_id: str) -> None:
        src, dst = self.attachments_dir / old_id, self.attachments_dir / new_id
        if not src.is_dir() or dst.exists():
            return
        with self._index_lock:
            src.rename(dst)
            index = self._load_index()
            if old_id in index["songs"]:
                index["songs"][new_id] = index["songs"].pop(old_id)
                self._save_index(index)

    def _trash_song_attachments(self, song_id: str) -> None:
        """A deleted song's files go to .redlark/trash rather than being removed."""
        src = self.attachments_dir / song_id
        if not src.is_dir():
            return
        trash = self.root / META_FOLDER / "trash"
        trash.mkdir(parents=True, exist_ok=True)
        stamp = now_iso().replace(":", "").replace(".", "")
        with self._index_lock:
            src.rename(trash / f"{stamp} {song_id}")
            index = self._load_index()
            if index["songs"].pop(song_id, None) is not None:
                self._save_index(index)


__all__ = ["AttachmentError", "FolderStore", "safe_filename"]

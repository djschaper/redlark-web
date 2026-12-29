"""A library stored in SQL (one ``Library`` row; many libraries share the same database)."""

from __future__ import annotations

import os
import threading
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ..core.model import SetItem, Song, SongSet
from ..core.opensong import now_iso, stable_uuid
from ..core.tags import TAG_FIELD, parse_tags
from ..db.models import AttachmentRow, Library, SetItemRow, SetRow, SongRow
from .attachments import Attachment, AttachmentConfig, AttachmentError, clean_filename, receive, unique_name
from .base import NotFound, SetSummary, SongSummary, set_date, sort_sets, with_date

_SONG_COLS = (
    "title",
    "author",
    "copyright",
    "ccli",
    "key",
    "tempo",
    "time_sig",
    "capo",
    "link_youtube",
    "notes",
    "lyrics",
    "uuid",
    "last_modified",
    "extra",
    "field_order",
)


def row_to_song(row: SongRow) -> Song:
    return Song(
        **{c: (getattr(row, c) or ({} if c == "extra" else [] if c == "field_order" else "")) for c in _SONG_COLS}
    )


def row_to_attachment(row: AttachmentRow) -> Attachment:
    return Attachment(
        id=row.id,
        song_id=row.song_id,
        kind=row.kind,  # type: ignore[arg-type]
        filename=row.filename,
        label=row.label or "",
        content_type=row.content_type,
        size_bytes=row.size_bytes or 0,
        sha256=row.sha256 or "",
        sort_order=row.sort_order or 0,
        created_at=row.created_at or "",
        updated_at=row.updated_at or "",
    )


def _size_text(n: int) -> str:
    gb = n / (1024**3)
    if gb >= 1:
        return f"{gb:g} GB" if gb == int(gb) else f"{gb:.1f} GB"
    return f"{round(n / (1024**2))} MB"


# Held while an attachment's space is checked and its row saved (one server process).
_quota_lock = threading.Lock()


class SqlStore:
    def __init__(
        self,
        sessions: sessionmaker,
        library_id: str,
        read_only: bool = False,
        attachments: AttachmentConfig | None = None,
        song_libraries: list[str] | None = None,
        org_quota: tuple[str, int] | None = None,
    ):
        self.sessions = sessions
        self.library_id = library_id
        self.read_only = read_only
        # Libraries whose songs this library's sets may use and get_song may read: just this one,
        # except for an org's sets made with "All libraries" (see orgs.shared_sets_library).
        self.song_libraries = frozenset(song_libraries if song_libraries is not None else (library_id,))
        # Attachment bytes live at <root>/<library id>/<attachment id>.
        self.attachments = attachments
        # (organization id, bytes): the cap on song files across all of the organization's libraries.
        self.org_quota = org_quota

    @classmethod
    def ensure_library(cls, sessions: sessionmaker, name: str, library_id: str | None = None) -> str:
        with sessions() as db:
            lib = db.get(Library, library_id) if library_id else db.scalar(select(Library).limit(1))
            if lib is None:
                lib = Library(id=library_id, name=name) if library_id else Library(name=name)
                db.add(lib)
                db.commit()
            return lib.id

    def _check_writable(self) -> None:
        if self.read_only:
            raise PermissionError("This library is read-only")

    def _check_holds_songs(self) -> None:
        if self.song_libraries != {self.library_id}:
            raise PermissionError(
                "Sets made with All libraries have no songs of their own; edit songs in their library"
            )

    def _song_row(self, db: Session, song_id: str, *, reading: bool = False) -> SongRow:
        """A song of this library. ``reading`` also finds one in the libraries its sets may use
        (song_libraries); changes always stay within this library."""
        row = db.get(SongRow, song_id)
        allowed = self.song_libraries if reading else (self.library_id,)
        if row is None or row.library_id not in allowed:
            raise NotFound(song_id)
        return row

    def _set_row(self, db: Session, set_id: str) -> SetRow:
        row = db.get(SetRow, set_id)
        if row is None or row.library_id != self.library_id:
            raise NotFound(set_id)
        return row

    # ------------------------------------------------------------ songs
    def list_songs(self) -> list[SongSummary]:
        with self.sessions() as db:
            rows = db.execute(
                select(SongRow.id, SongRow.title, SongRow.author, SongRow.key, SongRow.uuid, SongRow.last_modified)
                .where(SongRow.library_id == self.library_id)
                .order_by(func.lower(SongRow.title))
            ).all()
            return [SongSummary(*r) for r in rows]

    def get_song(self, song_id: str) -> Song:
        with self.sessions() as db:
            return row_to_song(self._song_row(db, song_id, reading=True))

    def song_tags(self) -> dict[str, list[str]]:
        with self.sessions() as db:
            rows = db.execute(select(SongRow.id, SongRow.extra).where(SongRow.library_id == self.library_id)).all()
        out = {}
        for song_id, extra in rows:
            if tags := parse_tags((extra or {}).get(TAG_FIELD, "")):
                out[song_id] = tags
        return out

    def find_song_id(self, *, uuid: str = "", title: str = "") -> str | None:
        with self.sessions() as db:
            q = select(SongRow.id).where(SongRow.library_id == self.library_id)
            if uuid:
                hit = db.scalar(q.where(SongRow.uuid == uuid))
                if hit:
                    return hit
            if title:
                return db.scalar(q.where(func.lower(SongRow.title) == title.strip().lower()))
            return None

    def save_song(self, song: Song, song_id: str | None = None, *, keep_timestamp: bool = False) -> str:
        self._check_writable()
        self._check_holds_songs()
        if not song.uuid:
            song.uuid = stable_uuid(song.title)
        if not keep_timestamp or not song.last_modified:
            song.last_modified = now_iso()
        with self.sessions() as db:
            if song_id:
                row = self._song_row(db, song_id)
            else:
                existing = db.scalar(
                    select(SongRow).where(SongRow.library_id == self.library_id, SongRow.uuid == song.uuid)
                )
                row = existing or SongRow(library_id=self.library_id)
                if existing is None:
                    db.add(row)
            for c in _SONG_COLS:
                setattr(row, c, getattr(song, c))
            db.commit()
            return row.id

    def delete_song(self, song_id: str) -> None:
        self._check_writable()
        with self.sessions() as db:
            row = self._song_row(db, song_id)
            keys = db.scalars(select(AttachmentRow.storage_key).where(AttachmentRow.song_id == song_id)).all()
            db.delete(row)  # the database deletes the song's attachment rows with it
            db.commit()
        for key in keys:
            self._unlink(key)

    # ------------------------------------------------------------ sets
    def list_sets(self) -> list[SetSummary]:
        with self.sessions() as db:
            rows = db.execute(
                select(SetRow.id, SetRow.name, SetRow.last_modified, SetRow.set_date).where(
                    SetRow.library_id == self.library_id
                )
            ).all()
            out = []
            for set_id, name, modified, stored in rows:
                d = set_date(name, stored or "")
                out.append(SetSummary(set_id, name, modified, d.isoformat() if d else ""))
            return sort_sets(out)

    def get_set(self, set_id: str) -> SongSet:
        with self.sessions() as db:
            row = self._set_row(db, set_id)
            items = []
            for it in row.items:
                name = it.name
                if it.song_id:
                    song = db.get(SongRow, it.song_id)
                    name = song.title if song else name
                items.append(
                    SetItem(name=name, key=it.key, type=it.type, song_id=it.song_id or "", attrs=it.attrs or {})
                )
            return with_date(SongSet(name=row.name, items=items, last_modified=row.last_modified, date=row.set_date))

    def save_set(self, song_set: SongSet, set_id: str | None = None, *, keep_timestamp: bool = False) -> str:
        self._check_writable()
        with self.sessions() as db:
            if set_id:
                row = self._set_row(db, set_id)
            else:
                row = db.scalar(
                    select(SetRow).where(SetRow.library_id == self.library_id, SetRow.name == song_set.name)
                )
                if row is None:
                    row = SetRow(library_id=self.library_id)
                    db.add(row)
            row.name = song_set.name
            row.set_date = with_date(song_set).date
            row.last_modified = song_set.last_modified if keep_timestamp and song_set.last_modified else now_iso()
            row.items.clear()
            db.flush()
            for pos, item in enumerate(song_set.items):
                song_id = item.song_id or None
                if song_id and (s := db.get(SongRow, song_id)) is not None and s.library_id not in self.song_libraries:
                    song_id = None
                row.items.append(
                    SetItemRow(
                        position=pos, song_id=song_id, name=item.name, key=item.key, type=item.type, attrs=item.attrs
                    )
                )
            db.commit()
            return row.id

    def delete_set(self, set_id: str) -> None:
        self._check_writable()
        with self.sessions() as db:
            db.delete(self._set_row(db, set_id))
            db.commit()

    # ------------------------------------------------------------ attachments
    def _att_config(self) -> AttachmentConfig:
        if self.attachments is None:
            raise AttachmentError("Attachments aren't set up for this library")
        return self.attachments

    def _att_file(self, storage_key: str) -> Path:
        return self._att_config().root / storage_key

    def _unlink(self, storage_key: str) -> None:
        if self.attachments is not None:
            (self.attachments.root / storage_key).unlink(missing_ok=True)

    def _att_row(self, db: Session, attachment_id: str) -> AttachmentRow:
        row = db.get(AttachmentRow, attachment_id)
        if row is None or row.library_id != self.library_id or row.deleted_at:
            raise NotFound(attachment_id)
        return row

    def _live_atts(self, db: Session, song_id: str | None = None) -> list[AttachmentRow]:
        q = select(AttachmentRow).where(AttachmentRow.library_id == self.library_id, AttachmentRow.deleted_at.is_(None))
        if song_id is not None:
            q = q.where(AttachmentRow.song_id == song_id)
        return list(db.scalars(q.order_by(AttachmentRow.sort_order, func.lower(AttachmentRow.filename))).all())

    def list_attachments(self, song_id: str) -> list[Attachment]:
        with self.sessions() as db:
            self._song_row(db, song_id)
            return [row_to_attachment(r) for r in self._live_atts(db, song_id)]

    def all_attachments(self) -> list[Attachment]:
        with self.sessions() as db:
            return [row_to_attachment(r) for r in self._live_atts(db)]

    def get_attachment(self, attachment_id: str) -> Attachment:
        with self.sessions() as db:
            return row_to_attachment(self._att_row(db, attachment_id))

    def attachment_path(self, attachment_id: str) -> Path:
        with self.sessions() as db:
            path = self._att_file(self._att_row(db, attachment_id).storage_key)
        if not path.is_file():
            raise NotFound(attachment_id)
        return path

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
        created_by: str | None = None,
    ) -> Attachment:
        self._check_writable()
        cfg = self._att_config()
        with self.sessions() as db:
            self._song_row(db, song_id)
            used = db.scalar(
                select(func.coalesce(func.sum(AttachmentRow.size_bytes), 0)).where(AttachmentRow.deleted_at.is_(None))
            )
            org_used = 0
            if self.org_quota is not None:
                from ..orgs import storage_used_bytes

                org_used = storage_used_bytes(db, self.org_quota[0])
        folder = cfg.root / self.library_id
        got = receive(src, folder, cfg.max_bytes)
        try:
            # One file at a time from here to the commit, with the space used counted again inside, so
            # uploads at the same moment can't each see room that only one of them fits in.
            with _quota_lock, self.sessions() as db:
                used = db.scalar(
                    select(func.coalesce(func.sum(AttachmentRow.size_bytes), 0)).where(
                        AttachmentRow.deleted_at.is_(None)
                    )
                )
                if self.org_quota is not None:
                    from ..orgs import storage_used_bytes

                    org_used = storage_used_bytes(db, self.org_quota[0])
                live = self._live_atts(db, song_id)
                name = clean_filename(filename, got.detected)
                existing = next((r for r in live if r.filename.lower() == name.lower()), None) if replace else None
                freed = existing.size_bytes if existing else 0
                if (used or 0) - freed + got.size_bytes > cfg.max_total_bytes:
                    raise AttachmentError("There's no room left for attachments on this server", 507)
                if self.org_quota is not None and org_used - freed + got.size_bytes > self.org_quota[1]:
                    limit = self.org_quota[1]
                    raise AttachmentError(
                        f"Your organization has used its {_size_text(limit)} of space for song files. "
                        "Delete some files to make room, or ask the site's admin for more.",
                        507,
                    )
                now = now_iso()
                if existing is None:
                    if not replace:
                        name = unique_name(name, {r.filename for r in live})
                    att_id = str(uuid.uuid4())
                    row = AttachmentRow(
                        id=att_id,
                        storage_key=f"{self.library_id}/{att_id}",
                        library_id=self.library_id,
                        song_id=song_id,
                        filename=name,
                        created_by=created_by,
                        created_at=now,
                        sort_order=max((r.sort_order for r in live), default=-1) + 1,
                    )
                    db.add(row)
                    old_key = None
                else:
                    row = existing
                    old_key = row.storage_key
                    # A new key for the new bytes, so a reader of the old file never sees a mix.
                    row.storage_key = f"{self.library_id}/{uuid.uuid4()}"
                row.kind = got.detected.kind
                row.content_type = got.detected.content_type
                row.size_bytes = got.size_bytes
                row.sha256 = got.sha256
                row.label = label.strip()[:255]
                if sort_order is not None:
                    row.sort_order = sort_order
                row.updated_at = updated_at or now
                os.replace(got.path, cfg.root / row.storage_key)
                db.commit()
                out = row_to_attachment(row)
        except BaseException:
            got.path.unlink(missing_ok=True)
            raise
        if old_key:
            self._unlink(old_key)
        return out

    def add_attachment(
        self, song_id: str, src: BinaryIO, filename: str, *, label: str = "", created_by: str | None = None
    ) -> Attachment:
        return self._store(
            song_id, src, filename, label=label, sort_order=None, updated_at="", replace=False, created_by=created_by
        )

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
        with self.sessions() as db:
            row = self._att_row(db, attachment_id)
            if label is not None:
                row.label = label.strip()[:255]
            if sort_order is not None:
                row.sort_order = sort_order
            row.updated_at = now_iso()
            db.commit()
            return row_to_attachment(row)

    def delete_attachment(self, attachment_id: str) -> None:
        self._check_writable()
        with self.sessions() as db:
            row = self._att_row(db, attachment_id)
            row.deleted_at = row.updated_at = now_iso()
            key = row.storage_key
            db.commit()
        self._unlink(key)

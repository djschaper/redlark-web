"""Copy a whole library into an organization (hosted app only).

What a copy takes: the library's songs (with their tags and every other field), its sets (pointing
at the copied songs), its song files (audio and PDFs) and its set-song path. What it leaves out:
who can use the library (the person copying becomes its owner, and the target organization's owners
and admins reach it as with any library), set rosters (people and teams belong to one organization),
and the organization's "All libraries" sets, which live in their own hidden library.

The copy is independent of the original: editing one doesn't change the other. Song files are
hard-linked where the disk allows it, so a copy takes no extra disk space; that's safe because a
stored file is never changed in place (a replaced file gets a new key, a deleted one is unlinked).
Each organization's storage cap still counts the copied files in full.
"""

from __future__ import annotations

import copy
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import orgs
from .db.models import (
    AttachmentRow,
    Library,
    Organization,
    OrgLibrary,
    OrgSharedSets,
    SetItemRow,
    SetRow,
    SongRow,
    User,
)
from .storage.sql import _SONG_COLS, _quota_lock, _size_text


class CopyError(ValueError):
    """The library can't be copied. ``status`` is the HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class CopyResult:
    library: Library
    org: Organization
    songs: int
    sets: int
    files: int
    # Files listed on a song whose bytes weren't on the server's disk, so they were left out.
    missing_files: int

    def to_json(self) -> dict:
        return {
            "id": self.library.id,
            "name": self.library.name,
            "org_id": self.org.id,
            "org_name": self.org.name,
            "songs": self.songs,
            "sets": self.sets,
            "files": self.files,
            "missing_files": self.missing_files,
        }


def unique_library_name(db: Session, org_id: str, wanted: str) -> str:
    """``wanted``, or "wanted (copy)", "wanted (copy 2)"… if the organization already has a library
    by that name (case ignored; the hidden "All libraries" home doesn't count)."""
    hidden = select(OrgSharedSets.library_id)
    taken = {
        n.lower()
        for n in db.scalars(
            select(Library.name)
            .join(OrgLibrary, OrgLibrary.library_id == Library.id)
            .where(OrgLibrary.org_id == org_id, Library.id.not_in(hidden))
        )
    }
    if wanted.lower() not in taken:
        return wanted
    n = 1
    while True:
        name = f"{wanted} (copy)" if n == 1 else f"{wanted} (copy {n})"
        if name.lower() not in taken:
            return name
        n += 1


def _link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def copy_library(
    db: Session,
    user: User,
    source_id: str,
    org_id: str,
    name: str,
    *,
    attachments_root: Path,
    default_storage_mb: int,
    server_max_bytes: int,
) -> CopyResult:
    """Copy library ``source_id`` into organization ``org_id`` as a new library owned by ``user``.

    Permission checks are the caller's (see api/account.py): owner of the library, and an admin or
    owner of the target organization. Commits on success; on failure nothing is kept.
    """
    src = db.get(Library, source_id)
    if src is None:
        raise CopyError("Library not found", 404)
    if db.scalar(select(OrgSharedSets).where(OrgSharedSets.library_id == source_id)) is not None:
        raise CopyError("Sets made with All libraries can't be copied as a library")
    org = db.get(Organization, org_id)
    if org is None:
        raise CopyError("Organization not found", 404)

    atts = db.scalars(
        select(AttachmentRow).where(AttachmentRow.library_id == source_id, AttachmentRow.deleted_at.is_(None))
    ).all()
    present = [a for a in atts if a.storage_key and (attachments_root / a.storage_key).is_file()]
    need = sum(a.size_bytes or 0 for a in present)

    new_lib_id: str | None = None
    made: list[Path] = []
    # One check-and-save at a time with file uploads, so a copy and an upload can't both fit in room
    # that only one of them fits in.
    with _quota_lock:
        try:
            if need:
                limit = orgs.storage_limit_bytes(org, default_storage_mb)
                used = orgs.storage_used_bytes(db, org.id)
                if limit is not None and used + need > limit:
                    raise CopyError(
                        f"This library's song files take {_size_text(need)}, and {org.name} has "
                        f"{_size_text(max(limit - used, 0))} left of its {_size_text(limit)}. "
                        "Delete some files there, or ask the site's admin for more space.",
                        507,
                    )
                all_used = db.scalar(
                    select(func.coalesce(func.sum(AttachmentRow.size_bytes), 0)).where(
                        AttachmentRow.deleted_at.is_(None)
                    )
                )
                if (all_used or 0) + need > server_max_bytes:
                    raise CopyError("There's no room left for song files on this server", 507)

            lib = orgs.create_library(
                db, org.id, unique_library_name(db, org.id, (name.strip() or src.name)[:255]), user
            )
            lib.set_song_path = src.set_song_path
            new_lib_id = lib.id

            song_ids: dict[str, str] = {}
            songs = db.scalars(select(SongRow).where(SongRow.library_id == source_id)).all()
            for s in songs:
                new_id = str(uuid.uuid4())
                song_ids[s.id] = new_id
                db.add(SongRow(id=new_id, library_id=lib.id, **{c: copy.deepcopy(getattr(s, c)) for c in _SONG_COLS}))
            db.flush()

            sets = db.scalars(select(SetRow).where(SetRow.library_id == source_id)).all()
            for st in sets:
                new_set = SetRow(library_id=lib.id, name=st.name, last_modified=st.last_modified, set_date=st.set_date)
                db.add(new_set)
                for it in st.items:
                    new_set.items.append(
                        SetItemRow(
                            position=it.position,
                            song_id=song_ids.get(it.song_id) if it.song_id else None,
                            name=it.name,
                            key=it.key,
                            type=it.type,
                            attrs=copy.deepcopy(it.attrs or {}),
                        )
                    )
            db.flush()

            folder = attachments_root / lib.id
            if present:
                folder.mkdir(parents=True, exist_ok=True)
            for a in present:
                att_id = str(uuid.uuid4())
                key = f"{lib.id}/{att_id}"
                dst = attachments_root / key
                _link_or_copy(attachments_root / a.storage_key, dst)
                made.append(dst)
                db.add(
                    AttachmentRow(
                        id=att_id,
                        library_id=lib.id,
                        song_id=song_ids[a.song_id],
                        kind=a.kind,
                        filename=a.filename,
                        label=a.label,
                        content_type=a.content_type,
                        size_bytes=a.size_bytes,
                        sha256=a.sha256,
                        storage_key=key,
                        sort_order=a.sort_order,
                        created_by=user.id,
                        created_at=a.created_at,
                        updated_at=a.updated_at,
                    )
                )
            db.commit()
        except BaseException:
            db.rollback()
            for path in made:
                path.unlink(missing_ok=True)
            if new_lib_id:
                try:
                    (attachments_root / new_lib_id).rmdir()
                except OSError:
                    pass
            raise

    db.refresh(lib)
    return CopyResult(
        library=lib,
        org=org,
        songs=len(songs),
        sets=len(sets),
        files=len(present),
        missing_files=len(atts) - len(present),
    )

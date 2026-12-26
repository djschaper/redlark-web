"""Library storage interface, shared by the OpenSong-folder and SQL stores."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import BinaryIO, Protocol

from ..core.model import Song, SongSet
from .attachments import Attachment


class NotFound(KeyError):
    pass


@dataclass
class SongSummary:
    id: str
    title: str
    author: str = ""
    key: str = ""
    uuid: str = ""
    last_modified: str = ""


@dataclass
class SetSummary:
    id: str
    name: str
    last_modified: str = ""
    date: str = ""  # YYYY-MM-DD, or "" for a set with no date


class LibraryStore(Protocol):
    read_only: bool

    def list_songs(self) -> list[SongSummary]: ...
    def get_song(self, song_id: str) -> Song: ...
    def save_song(self, song: Song, song_id: str | None = None, *, keep_timestamp: bool = False) -> str: ...
    def delete_song(self, song_id: str) -> None: ...
    def find_song_id(self, *, uuid: str = "", title: str = "") -> str | None: ...
    def song_tags(self) -> dict[str, list[str]]: ...  # song id -> tags, for songs that have any

    def list_sets(self) -> list[SetSummary]: ...
    def get_set(self, set_id: str) -> SongSet: ...
    def save_set(self, song_set: SongSet, set_id: str | None = None, *, keep_timestamp: bool = False) -> str: ...
    def delete_set(self, set_id: str) -> None: ...

    # Attachments (audio and PDF files on a song). ``add`` picks a free file name; ``put`` (sync)
    # replaces the song's file of that name. Both raise AttachmentError for a file that can't be kept.
    def list_attachments(self, song_id: str) -> list[Attachment]: ...
    def all_attachments(self) -> list[Attachment]: ...
    def get_attachment(self, attachment_id: str) -> Attachment: ...
    def attachment_path(self, attachment_id: str) -> Path: ...
    def add_attachment(
        self, song_id: str, src: BinaryIO, filename: str, *, label: str = "", created_by: str | None = None
    ) -> Attachment: ...
    def put_attachment(
        self,
        song_id: str,
        src: BinaryIO,
        filename: str,
        *,
        label: str = "",
        sort_order: int | None = None,
        updated_at: str = "",
    ) -> Attachment: ...
    def update_attachment(
        self, attachment_id: str, *, label: str | None = None, sort_order: int | None = None
    ) -> Attachment: ...
    def delete_attachment(self, attachment_id: str) -> None: ...


def parse_set_date(name: str) -> date | None:
    """Sets named like '2026-10-25' (optionally followed by text) are dated sets."""
    try:
        return date.fromisoformat(name.strip()[:10])
    except ValueError:
        return None


def set_date(name: str, stored: str = "") -> date | None:
    """A set's date: the one saved with it, else one at the start of its name (sets saved before
    sets had their own date, or by an older Redlark)."""
    if stored:
        try:
            return date.fromisoformat(stored.strip())
        except ValueError:
            pass
    return parse_set_date(name)


def with_date(song_set: SongSet) -> SongSet:
    """``song_set`` with its date in YYYY-MM-DD form, taken from its name when it came without one."""
    d = set_date(song_set.name, song_set.date)
    song_set.date = d.isoformat() if d else ""
    return song_set


def sort_sets(sets: list[SetSummary]) -> list[SetSummary]:
    """Newest date first; sets with no date after them, by name."""
    return sorted(sets, key=lambda s: (bool(s.date), s.date, s.name), reverse=True)


def recent_sets(sets: list[SetSummary], limit: int) -> list[SetSummary]:
    """The ``limit`` newest sets: by the set's date (planned ones first), else the day last changed."""

    def when(s: SetSummary) -> str:
        d = set_date(s.name, s.date)
        return d.isoformat() if d else (s.last_modified or "")[:10]

    return sorted(sets, key=lambda s: (when(s), s.name), reverse=True)[:limit]


@dataclass
class Recency:
    set_name: str
    index: int  # 0 = the most recent dated set


class WithSharedSets:
    """A library's store that also lists its organization's sets made with "All libraries" picked,
    when they use this library's songs, holding only those songs. For the "last set" dots and the
    song usage report, so a song counts wherever it was used."""

    def __init__(self, store: LibraryStore, shared: LibraryStore):
        self._store = store
        self._shared = shared
        self._sets: dict[str, SongSet] | None = None
        self._summaries: list[SetSummary] = []

    def _shared_sets(self) -> dict[str, SongSet]:
        if self._sets is None:
            own = {s.id for s in self._store.list_songs()}
            self._sets = {}
            for summary in self._shared.list_sets():
                try:
                    song_set = self._shared.get_set(summary.id)
                except NotFound:
                    continue
                items = [i for i in song_set.items if i.song_id and i.song_id in own]
                if items:
                    self._sets[summary.id] = replace(song_set, items=items)
                    self._summaries.append(summary)
        return self._sets

    def list_sets(self) -> list[SetSummary]:
        self._shared_sets()
        return sort_sets(self._store.list_sets() + self._summaries)

    def get_set(self, set_id: str) -> SongSet:
        sets = self._shared_sets()
        return sets[set_id] if set_id in sets else self._store.get_set(set_id)

    def __getattr__(self, name: str):
        return getattr(self._store, name)


def song_recency(store: LibraryStore, today: date | None = None) -> dict[str, Recency]:
    """For each song id, the most recent past dated set it appeared in (v1 'recent' dot)."""
    today = today or date.today()
    dated = [(d, s) for s in store.list_sets() if (d := set_date(s.name, s.date)) is not None and d <= today]
    dated.sort(key=lambda x: (x[0], x[1].name), reverse=True)
    result: dict[str, Recency] = {}
    for idx, (_, summary) in enumerate(dated):
        try:
            song_set = store.get_set(summary.id)
        except NotFound:
            continue
        for item in song_set.items:
            if item.song_id and item.song_id not in result:
                result[item.song_id] = Recency(summary.name, idx)
    return result

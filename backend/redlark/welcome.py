"""The sample song a new organization's first library starts with, so someone who just signed up
sees how a song, its chords and a set work before they bring in their own.

It's an ordinary song: people can edit it, put it in a set or delete it. The app shows a short
welcome above the song list while a library holds no other songs (frontend lib/welcome.ts), which
finds the sample by WELCOME_SONG_UUID. The hymn is in the public domain (John Newton, 1779), so the
sample needs no licence.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .core.opensong import now_iso
from .db.models import SongRow

# Keep in step with WELCOME_SONG_UUID in frontend/src/lib/welcome.ts.
WELCOME_SONG_UUID = "0d6e1c0b-5a3b-4e1f-8b8e-77656c636f6d"
WELCOME_SONG_TITLE = "Amazing Grace (sample)"

_LYRICS = (
    "[V1]\n"
    ".G         C        G\n"
    " Amazing grace, how sweet the sound\n"
    ".G                  D\n"
    " That saved a wretch like me\n"
    ".G          C       G\n"
    " I once was lost, but now am found\n"
    ".G          D       G\n"
    " Was blind, but now I see\n"
    "[V2]\n"
    ".G         C        G\n"
    " 'Twas grace that taught my heart to fear\n"
    ".G                  D\n"
    " And grace my fears relieved\n"
    ".G          C       G\n"
    " How precious did that grace appear\n"
    ".G          D       G\n"
    " The hour I first believed\n"
)

_NOTES = (
    "This sample song shows how Redlark works: tap the key to change it, add the song to a set, "
    "or edit it to see the chord format. Delete it whenever you like."
)


def add_welcome_song(db: Session, library_id: str) -> SongRow:
    row = SongRow(
        library_id=library_id,
        uuid=WELCOME_SONG_UUID,
        title=WELCOME_SONG_TITLE,
        author="John Newton",
        copyright="Public domain",
        key="G",
        time_sig="3/4",
        notes=_NOTES,
        lyrics=_LYRICS,
        extra={},
        field_order=[],
        last_modified=now_iso(),
    )
    db.add(row)
    db.flush()
    return row

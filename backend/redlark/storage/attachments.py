"""Song attachments (audio recordings and sheet-music PDFs): shared types and file helpers.

Both library stores keep attachment bytes as plain files on disk. Uploads are first written to a
temporary file beside their destination (hashing and size-checking as they go), then renamed into
place, so a failed or cut-off upload never leaves half a file behind.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal

Kind = Literal["audio", "pdf"]

CHUNK = 1024 * 1024


class AttachmentError(ValueError):
    """The file can't be attached (wrong type, too big, out of space). ``status`` is the HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class Attachment:
    id: str
    song_id: str
    kind: Kind
    filename: str
    label: str = ""
    content_type: str = ""
    size_bytes: int = 0
    sha256: str = ""
    sort_order: int = 0
    created_at: str = ""
    updated_at: str = ""

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "song_id": self.song_id,
            "kind": self.kind,
            "filename": self.filename,
            "label": self.label,
            "content_type": self.content_type,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "sort_order": self.sort_order,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class AttachmentConfig:
    """Where a store keeps attachment bytes, and the size limits."""

    root: Path
    max_bytes: int = 50 * 1024 * 1024
    max_total_bytes: int = 10 * 1024 * 1024 * 1024


@dataclass
class Detected:
    kind: Kind
    content_type: str
    ext: str


def detect(head: bytes) -> Detected | None:
    """Identify an allowed file from its first bytes (not its name)."""
    if head.startswith(b"%PDF-"):
        return Detected("pdf", "application/pdf", ".pdf")
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        # ID3 tag, or a bare MPEG audio frame sync. (0xFFF? without ID3 is also ADTS AAC, which browsers play.)
        return Detected("audio", "audio/mpeg", ".mp3")
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return Detected("audio", "audio/mp4", ".m4a")
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return Detected("audio", "audio/wav", ".wav")
    if head.startswith(b"OggS"):
        return Detected("audio", "audio/ogg", ".ogg")
    return None


_EXTS = {"pdf": {".pdf"}, "audio": {".mp3", ".m4a", ".mp4", ".aac", ".wav", ".ogg", ".oga", ".opus"}}
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def clean_filename(name: str, detected: Detected | None = None) -> str:
    """A file name that is safe on Windows, macOS and Linux, with an extension that matches the file."""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]  # drop any folder part
    name = _BAD.sub("", name).strip().strip(".").strip()
    stem, ext = os.path.splitext(name)
    if detected and ext.lower() not in _EXTS[detected.kind]:
        stem, ext = name, detected.ext  # wrong or no extension: keep the name whole and add the right one
    stem = stem.strip().rstrip(". ")[:120].rstrip(". ") or "Attachment"
    if stem.split(".")[0].upper() in _RESERVED:
        stem = f"{stem}_"
    return f"{stem}{ext.lower()}"


_BY_TYPE = {
    "application/pdf": Detected("pdf", "application/pdf", ".pdf"),
    "audio/mpeg": Detected("audio", "audio/mpeg", ".mp3"),
    "audio/mp4": Detected("audio", "audio/mp4", ".m4a"),
    "audio/wav": Detected("audio", "audio/wav", ".wav"),
    "audio/ogg": Detected("audio", "audio/ogg", ".ogg"),
}


def sync_name(filename: str, content_type: str = "") -> str:
    """The name a file gets on the other side of a sync, lowercased, to match the two sides by."""
    return clean_filename(filename, _BY_TYPE.get(content_type)).lower()


def unique_name(name: str, taken: set[str]) -> str:
    """``name``, or ``name (2)``, ``name (3)``... if that's already used (compared case-insensitively)."""
    lowered = {t.lower() for t in taken}
    if name.lower() not in lowered:
        return name
    stem, ext = os.path.splitext(name)
    n = 2
    while f"{stem} ({n}){ext}".lower() in lowered:
        n += 1
    return f"{stem} ({n}){ext}"


@dataclass
class Received:
    path: Path  # temporary file, in the destination folder
    detected: Detected
    size_bytes: int
    sha256: str


def receive(src: BinaryIO, folder: Path, max_bytes: int) -> Received:
    """Copy ``src`` into a temporary file in ``folder``, checking type and size. The caller renames it."""
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".upload-", suffix=".part", dir=folder)
    path = Path(tmp)
    digest = hashlib.sha256()
    size = 0
    detected: Detected | None = None
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := src.read(CHUNK):
                if detected is None:
                    detected = detect(chunk[:64])
                    if detected is None:
                        raise AttachmentError("Only MP3, M4A, WAV and OGG audio, or PDF files, can be attached", 415)
                size += len(chunk)
                if size > max_bytes:
                    raise AttachmentError(f"The file is larger than the {max_bytes // (1024 * 1024)} MB limit", 413)
                digest.update(chunk)
                out.write(chunk)
        if detected is None:
            raise AttachmentError("The file is empty")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return Received(path, detected, size, digest.hexdigest())


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()

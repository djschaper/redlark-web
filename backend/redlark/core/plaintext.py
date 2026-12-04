"""Plain-text song sheets (SongSelect lyrics/chord-sheet .txt and similar) -> Song.

The shape it expects, every part optional::

    Title
    Key - G | Tempo - 72 | Time - 4/4       <- metadata lines before the first section
    Words and Music by ...

    Verse 1                                 <- section labels, also "[Chorus]" or "Bridge:"
    G          C        G                   <- chord-only lines sit above their lyric line
    Amazing grace how sweet the sound

    Author One, Author Two                  <- SongSelect footer: authors, CCLI #, copyright,
    CCLI Song #1234567                         licence lines
    © 2013 Some Publisher

Lyrics come out as OpenSong text, chord columns kept in line with the lyric under them. A lyric
line with no chords gets an empty ``.`` chord line above it, ready for chords to be typed in.
Without any section labels, each blank-line separated paragraph becomes a verse.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from .model import Section, Song
from .opensong import header_code, parse_header, stable_uuid

_SECTION_WORDS = (
    r"intro|verse|pre[- ]?chorus|chorus|bridge|tag|ending|outro|interlude|instrumental"
    r"|turnaround|refrain|coda|vamp|misc"
)
_SECTION = re.compile(rf"^\[?\s*({_SECTION_WORDS})\s*(\d+[a-z]?)?\s*\]?\s*:?$", re.IGNORECASE)

_CHORD = re.compile(
    r"^\(?[A-G][b#]?"
    r"(?:maj|min|m|M|dim|aug|sus|add|\+|°|ø)?\d{0,2}"
    r"(?:(?:sus|add|maj|no|b|#)\d{0,2})*"
    r"(?:/[A-G][b#]?)?\)?$"
)
_BAR = re.compile(r"^(?:\|+:?|:?\|+|/+|-+|%|\.|\(?x\d+\)?|\(|\)|N\.?C\.?)$", re.IGNORECASE)

_META = re.compile(
    r"\b(key|tempo|bpm|time(?:\s+signature)?|capo)\s*(?:[-:=]\s*)?([^|,;]+?)\s*(?=$|[|,;]|\s{2,})",
    re.IGNORECASE,
)
_META_FIELD = {"key": "key", "tempo": "tempo", "bpm": "tempo", "time": "time_sig", "capo": "capo"}
_AUTHOR_LINE = re.compile(r"^(?:words\s+(?:and|&)\s+music|words|music|written)\s+by\s*:?\s*(.+)$", re.IGNORECASE)

_CCLI_SONG = re.compile(r"CCLI\s+Song\s*(?:No\.?|Number|#)?\s*:?\s*(\d+)", re.IGNORECASE)
_COPYRIGHT = re.compile(r"^(?:©|\(c\)|copyright\b)\s*", re.IGNORECASE)
_FOOTER_MARK = re.compile(
    r"^(?:CCLI\b|©|\(c\)|copyright\b|for use solely|all rights reserved|www\.ccli\.com)", re.IGNORECASE
)
_FILE_SUFFIX = re.compile(r"[\s_-]*(?:lyrics?|chords?|chord\s*sheet|chordsheet|lead\s*sheet)$", re.IGNORECASE)


def is_chord_line(line: str) -> bool:
    tokens = line.split()
    return (
        bool(tokens) and all(_CHORD.match(t) or _BAR.match(t) for t in tokens) and any(_CHORD.match(t) for t in tokens)
    )


def _section_label(line: str) -> str | None:
    m = _SECTION.match(line.strip())
    if not m:
        return None
    word = re.sub(r"pre[- ]?chorus", "Pre-Chorus", m.group(1), flags=re.IGNORECASE)
    word = word if word == "Pre-Chorus" else word.title()
    return f"{word} {m.group(2) or ''}".strip()


def _meta_pairs(line: str) -> dict[str, str] | None:
    """{'key': 'G', 'tempo': '72'} when the whole line is metadata, else None."""
    pairs = {}
    rest = line
    for m in _META.finditer(line):
        field = _META_FIELD[m.group(1).split()[0].lower()]
        pairs.setdefault(field, m.group(2).strip())
        rest = rest.replace(m.group(0), "", 1)
    if pairs and not re.sub(r"[\s|,;]", "", rest):
        return pairs
    return None


def title_from_filename(name: str) -> str:
    stem = PurePosixPath(name.replace("\\", "/")).stem
    return _FILE_SUFFIX.sub("", stem).strip() or stem


def _split_footer(song: Song, lines: list[str]) -> list[str]:
    """Take the SongSelect footer paragraph off the end, filling author/CCLI/copyright."""
    end = len(lines)
    while end and not lines[end - 1].strip():
        end -= 1
    start = end
    while start and lines[start - 1].strip():
        start -= 1
    para = lines[start:end]
    marks = [i for i, ln in enumerate(para) if _FOOTER_MARK.match(ln.strip())]
    if not marks:
        return lines
    first = marks[0]
    cut = first
    # The line just above "CCLI Song #" is the writers' names (unless it's a lyric under chords).
    if first and not is_chord_line(para[first - 1]) and not (first > 1 and is_chord_line(para[first - 2])):
        if not _section_label(para[first - 1]):
            song.author = para[first - 1].strip()
            cut = first - 1
    for ln in para[first:]:
        text = ln.strip()
        if m := _CCLI_SONG.search(text):
            song.ccli = song.ccli or m.group(1)
        elif _COPYRIGHT.match(text) and not song.copyright:
            song.copyright = _COPYRIGHT.sub("", text)
    return lines[: start + cut]


def _dedent(lines: list[str]) -> list[str]:
    indents = [len(ln) - len(ln.lstrip(" ")) for ln in lines if ln.strip()]
    n = min(indents, default=0)
    return [ln[n:] for ln in lines]


def _body_to_opensong(blocks: list[tuple[str | None, list[str]]]) -> str:
    out = []
    verse = 0
    for label, lines in blocks:
        lines = _dedent(lines)
        rows: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i].rstrip()
            i += 1
            if not line.strip():
                continue
            if is_chord_line(line):
                rows.append("." + line)
                if i < len(lines) and lines[i].strip() and not is_chord_line(lines[i]):
                    rows.append(" " + lines[i].rstrip())
                    i += 1
            else:
                # An empty chord line above every bare lyric line, ready for chords to be typed in.
                rows.extend([".", " " + line])
        if not rows:
            continue
        if label is None:
            verse += 1
            label = f"Verse {verse}"
        kind, full = parse_header(label)
        code = header_code(Section(code="", kind=kind, label=full))
        out.append("\n".join([f"[{code}]", *rows]))
    return "\n\n".join(out)


def parse_plain_text(text: str, filename: str = "") -> Song:
    song = Song()
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").expandtabs(4).split("\n")
    lines = _split_footer(song, lines)

    # Title: the first line, unless the sheet starts straight in with a label, chords or metadata.
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines):
        first = lines[i].strip()
        if not (_section_label(first) or is_chord_line(first) or _meta_pairs(first)):
            song.title = first
            i += 1

    has_labels = any(_section_label(ln) for ln in lines[i:])
    # Preamble metadata (before the first label, or before the first blank line when there are none).
    preamble_end = i
    while preamble_end < len(lines):
        ln = lines[preamble_end].strip()
        if has_labels and _section_label(ln):
            break
        if not has_labels and not ln and preamble_end > i:
            break
        if ln and (pairs := _meta_pairs(ln)):
            for field, value in pairs.items():
                if not getattr(song, field):
                    setattr(song, field, value)
            lines[preamble_end] = ""
        elif ln and (m := _AUTHOR_LINE.match(ln)):
            song.author = song.author or m.group(1).strip()
            lines[preamble_end] = ""
        elif ln and not has_labels:
            break  # no labels: the song starts here
        preamble_end += 1

    body = lines[i:]
    blocks: list[tuple[str | None, list[str]]] = []
    current: list[str] = []
    label: str | None = None
    for ln in body:
        new_label = _section_label(ln)
        if new_label or (not has_labels and not ln.strip()):
            if current:
                blocks.append((label, current))
            current, label = [], new_label
        else:
            current.append(ln)
    if current:
        blocks.append((label, current))

    song.lyrics = _body_to_opensong(blocks)
    song.title = song.title or title_from_filename(filename)
    song.uuid = stable_uuid(song.title)
    return song


_DIRECTIVE_LINE = re.compile(r"^\s*\{\s*[A-Za-z_]+\s*(?:[:\s][^}]*)?\}\s*$", re.MULTILINE)
_INLINE_CHORD = re.compile(r"\[([^\]\s]+)\]")


def looks_like_chordpro(text: str) -> bool:
    """ChordPro directives or inline [G]chords, as opposed to chords sitting on their own lines."""
    if _DIRECTIVE_LINE.search(text or ""):
        return True
    return any(_CHORD.match(m.group(1)) for m in _INLINE_CHORD.finditer(text or ""))

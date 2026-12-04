"""Lyrics-only projection of a song: no chords, no chord-only lines/sections, joined syllables."""

from __future__ import annotations

import re

from .model import Line, Section, Segment, Song
from .opensong import parse_lyrics

_SYLLABLE_SPLIT = re.compile(r"(?<=\w)\s*-\s+(?=\w)|(?<=\w)\s+-\s*(?=\w)")


def clean_lyric(text: str) -> str:
    text = _SYLLABLE_SPLIT.sub("", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def lyrics_only(sections: list[Section]) -> list[Section]:
    out = []
    for s in sections:
        lines = []
        for ln in s.lines:
            if ln.kind == "comment":
                continue
            text = clean_lyric(ln.lyric_text)
            if text:
                lines.append(Line([Segment("", text)]))
        if lines:
            out.append(Section(s.code, s.kind, s.label, lines))
    return out


def song_to_lyrics_text(song: Song) -> str:
    """Plain lyrics sheet in the SongSelect .txt shape, so importing it gives the song back.

    Title, section labels and lyric lines, then a footer with writers, CCLI number and copyright.
    """
    authors = ", ".join(a.strip() for a in song.author.split("|") if a.strip())
    footer = []
    if song.ccli:
        footer.append(f"CCLI Song # {song.ccli}")
    if song.copyright:
        footer.append(f"© {song.copyright}")
    out = [song.title]
    if authors and not footer:
        # The importer reads writers from the footer only when a CCLI/copyright line marks it.
        out.append(f"Words and Music by {authors}")
    for sec in lyrics_only(parse_lyrics(song.lyrics)):
        out.append("")
        out.append(sec.label)
        out.extend(ln.lyric_text for ln in sec.lines)
    if footer:
        out.append("")
        if authors:
            out.append(authors)
        out.extend(footer)
    return "\n".join(out) + "\n"

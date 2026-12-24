"""Song tags (e.g. "Christmas", "Easter", "Communion").

Tags live in the OpenSong ``<theme>`` field, which OpenSong itself uses for a song's themes,
separated by semicolons. Keeping them there means they need no extra table and travel with the
song everywhere it already goes: OpenSong folders, the SQL ``extra`` column and desktop sync.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

TAG_FIELD = "theme"
SEPARATOR = ";"
MAX_TAG_LENGTH = 40
_SPACES = re.compile(r"\s+")


def normalize_tag(tag: str) -> str:
    """Trim, collapse inner whitespace and drop the separator, which can't appear inside a tag."""
    return _SPACES.sub(" ", tag.replace(SEPARATOR, " ")).strip()[:MAX_TAG_LENGTH].strip()


def clean_tags(tags: Iterable[str]) -> list[str]:
    """Normalised tags with blanks and case-insensitive duplicates removed (first spelling wins)."""
    out: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        t = normalize_tag(tag)
        if t and t.casefold() not in seen:
            seen.add(t.casefold())
            out.append(t)
    return out


def parse_tags(text: str) -> list[str]:
    return clean_tags((text or "").split(SEPARATOR))


def format_tags(tags: Iterable[str]) -> str:
    return f"{SEPARATOR} ".join(clean_tags(tags))


def tag_counts(tag_lists: Iterable[list[str]]) -> list[dict[str, int | str]]:
    """Every tag in use with the number of songs that have it, most used first.

    Tags that differ only by case count as one, under their most common spelling."""
    counts: dict[str, dict[str, int]] = {}
    for tags in tag_lists:
        for t in clean_tags(tags):
            spellings = counts.setdefault(t.casefold(), {})
            spellings[t] = spellings.get(t, 0) + 1
    rows = []
    for spellings in counts.values():
        name = max(spellings, key=lambda s: (spellings[s], s))
        rows.append({"name": name, "count": sum(spellings.values())})
    rows.sort(key=lambda r: (-int(r["count"]), str(r["name"]).casefold()))
    return rows


def match_existing(tags: Iterable[str], existing: Iterable[str]) -> list[str]:
    """Use the library's existing spelling for any tag that matches one ignoring case."""
    known = {e.casefold(): e for e in existing}
    return clean_tags(known.get(normalize_tag(t).casefold(), t) for t in tags)

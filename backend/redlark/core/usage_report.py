"""Song usage report: which songs were used in the sets within a date range (for reporting to CCLI).

CCLI takes reports typed into its reporting site song by song (auto-reporting is only open to
its paid partners), so this builds a list to work from: one row per song with its CCLI number,
how many sets it was in and the dates, plus the sets themselves.

A set is placed by its date (see :func:`redlark.storage.base.set_date`: the date saved with it,
else a ``YYYY-MM-DD`` at the start of its name); sets without one are listed so none go missing
unnoticed. A song that appears twice in one set counts once for that set.
"""

from __future__ import annotations

import csv
import html
import io
from dataclasses import asdict, dataclass, field
from datetime import date

from ..storage.base import LibraryStore, NotFound, set_date


@dataclass
class ReportSong:
    title: str
    ccli: str = ""
    author: str = ""
    copyright: str = ""
    song_id: str = ""  # empty when the set names a song that isn't in the library
    uses: int = 0  # number of sets in the range the song was in
    dates: list[str] = field(default_factory=list)  # ISO dates, oldest first, one per set

    @property
    def in_library(self) -> bool:
        return bool(self.song_id)


@dataclass
class ReportSet:
    id: str
    name: str
    date: str  # ISO date
    songs: list[str] = field(default_factory=list)  # song titles in set order


@dataclass
class UsageReport:
    start: str
    end: str
    songs: list[ReportSong] = field(default_factory=list)  # with a CCLI number first, then by title
    sets: list[ReportSet] = field(default_factory=list)  # oldest first
    undated_sets: list[str] = field(default_factory=list)

    @property
    def missing_numbers(self) -> list[ReportSong]:
        return [s for s in self.songs if not s.ccli]

    def to_dict(self) -> dict:
        d = asdict(self)
        for song, out in zip(self.songs, d["songs"], strict=True):
            out["in_library"] = song.in_library
        d["missing_numbers"] = len(self.missing_numbers)
        return d


def build_report(store: LibraryStore, start: date, end: date) -> UsageReport:
    if end < start:
        raise ValueError("The end date is before the start date")
    report = UsageReport(start=start.isoformat(), end=end.isoformat())

    dated: list[tuple[date, str, str]] = []
    for summary in store.list_sets():
        d = set_date(summary.name, summary.date)
        if d is None:
            report.undated_sets.append(summary.name)
        elif start <= d <= end:
            dated.append((d, summary.name, summary.id))
    dated.sort()
    report.undated_sets.sort(key=str.lower)

    by_key: dict[str, ReportSong] = {}
    song_cache: dict[str, ReportSong] = {}
    for d, name, set_id in dated:
        try:
            song_set = store.get_set(set_id)
        except NotFound:
            continue
        report_set = ReportSet(id=set_id, name=name, date=d.isoformat())
        seen: set[str] = set()
        for item in song_set.items:
            if item.type and item.type != "song":
                continue
            entry = _song_entry(store, item.song_id, item.name, song_cache)
            report_set.songs.append(entry.title)
            key = item.song_id or f"name:{item.name.strip().lower()}"
            if key in seen:
                continue
            seen.add(key)
            entry = by_key.setdefault(key, entry)
            entry.uses += 1
            entry.dates.append(d.isoformat())
        report.sets.append(report_set)

    report.songs = sorted(by_key.values(), key=lambda s: (not s.ccli, s.title.lower()))
    return report


def _song_entry(store: LibraryStore, song_id: str, name: str, cache: dict[str, ReportSong]) -> ReportSong:
    if song_id:
        if song_id not in cache:
            try:
                song = store.get_song(song_id)
                cache[song_id] = ReportSong(
                    title=song.title or name,
                    ccli=song.ccli.strip(),
                    author=song.author.strip(),
                    copyright=song.copyright.strip(),
                    song_id=song_id,
                )
            except NotFound:
                cache[song_id] = ReportSong(title=name)
        cached = cache[song_id]
        return ReportSong(**{k: v for k, v in asdict(cached).items() if k not in ("uses", "dates")})
    return ReportSong(title=name)


# ---------------------------------------------------------------- files

CSV_COLUMNS = ["CCLI Song Number", "Title", "Author", "Copyright", "Sets", "Digital", "Dates Used"]


def _cell(text: str) -> str:
    """Text a spreadsheet would read as a formula (=, +, -, @ at the start) gets a ' in front, so a
    song titled "=HYPERLINK(...)" shows as text when the report is opened in Excel."""
    return "'" + text if text and text[0] in "=+-@\t\r" else text


def report_csv(report: UsageReport) -> str:
    """One row per song. Digital (lyrics on screen) is assumed for every set the song was in."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for s in report.songs:
        writer.writerow([_cell(s.ccli), _cell(s.title), _cell(s.author), _cell(s.copyright), s.uses, s.uses, "; ".join(s.dates)])
    # Excel opens a UTF-8 CSV correctly only with a byte order mark.
    return "\ufeff" + buf.getvalue()


def _fmt(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def report_html(report: UsageReport, library_name: str = "") -> str:
    """A self-contained page to print or save as PDF."""
    e = html.escape
    title = f"Song usage: {_fmt(report.start)} to {_fmt(report.end)}"
    parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        f"<title>{e(title)}</title>",
        f"<style>{_CSS}</style></head><body>",
        f"<h1>{e(title)}</h1>",
    ]
    summary = f"{len(report.songs)} songs in {len(report.sets)} sets"
    if library_name:
        summary = f"{e(library_name)}: {summary}"
    parts.append(f"<p class='muted'>{summary}. Digital assumes the lyrics were shown on screen at each set.</p>")

    parts.append("<h2>Songs</h2>")
    if report.songs:
        parts.append(
            "<table><thead><tr><th>CCLI #</th><th>Title</th><th>Author</th>"
            "<th class='num'>Sets</th><th class='num'>Digital</th><th>Dates used</th></tr></thead><tbody>"
        )
        for s in report.songs:
            ccli = e(s.ccli) if s.ccli else "<span class='warn'>missing</span>"
            title_cell = e(s.title) + ("" if s.in_library else " <span class='muted'>(not in library)</span>")
            dates = ", ".join(_fmt(d) for d in s.dates)
            parts.append(
                f"<tr><td>{ccli}</td><td>{title_cell}</td><td>{e(s.author)}</td>"
                f"<td class='num'>{s.uses}</td><td class='num'>{s.uses}</td><td>{e(dates)}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>No songs were used in sets in this date range.</p>")

    missing = report.missing_numbers
    if missing:
        parts.append(f"<h2>Songs without a CCLI number ({len(missing)})</h2>")
        parts.append(
            "<p class='muted'>Add the number on the song's edit page, or leave the song out of your report "
            "if it's public domain.</p><ul>"
        )
        parts.extend(f"<li>{e(s.title)}</li>" for s in missing)
        parts.append("</ul>")

    parts.append("<h2>Sets</h2>")
    if report.sets:
        parts.append("<table><thead><tr><th>Date</th><th>Set</th><th>Songs</th></tr></thead><tbody>")
        for st in report.sets:
            parts.append(
                f"<tr><td class='nowrap'>{e(_fmt(st.date))}</td><td>{e(st.name)}</td>"
                f"<td>{e(', '.join(st.songs))}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>No dated sets in this range.</p>")

    if report.undated_sets:
        parts.append(f"<h2>Sets without a date ({len(report.undated_sets)})</h2>")
        parts.append(
            "<p class='muted'>These aren't in the report because their names don't start with a date "
            "like 2026-10-25.</p><ul>"
        )
        parts.extend(f"<li>{e(n)}</li>" for n in report.undated_sets)
        parts.append("</ul>")

    parts.append("<script>window.__REDLARK_READY__ = true</script></body></html>")
    return "".join(parts)


_CSS = """
body { font: 13px/1.45 system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif; color: #1d1d1f; margin: 24px; }
h1 { font-size: 20px; margin: 0 0 4px; }
h2 { font-size: 15px; margin: 22px 0 6px; }
.muted { color: #6b6b70; }
.warn { color: #b3261e; font-weight: 600; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: 5px 8px; border-bottom: 1px solid #ddd; vertical-align: top; }
th { font-weight: 600; background: #f4f4f6; }
.num { text-align: right; }
.nowrap { white-space: nowrap; }
ul { margin: 4px 0; padding-left: 20px; }
@media print { body { margin: 0; } tr { break-inside: avoid; } }
"""

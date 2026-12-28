"""Backing up the hosted SQLite database, and checking that a backup can be restored.

``deploy/lightsail/backup.sh`` runs ``redlark backup`` nightly and ``restore.sh`` runs
``redlark check-backup`` before it puts a backup back, so both use the code here.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

# Tables whose row counts are shown after a check, so a restore that came back empty stands out.
COUNTED_TABLES = ("users", "organizations", "libraries", "songs", "sets", "attachments")


class BackupError(Exception):
    pass


def sqlite_path(database_url: str) -> Path:
    """The file behind a ``sqlite:///...`` URL."""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix) or ":memory:" in database_url:
        raise BackupError("Backups need a SQLite database file (REDLARK_DATABASE_URL=sqlite:///...)")
    return Path(database_url[len(prefix) :])


def backup_sqlite(source: Path, dest: Path) -> None:
    """Copy a live SQLite database with SQLite's backup API, which gives a consistent copy even
    while the app is writing, then check the copy before anyone relies on it."""
    if not source.is_file():
        raise BackupError(f"No database at {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".partial")
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(source)
    try:
        out = sqlite3.connect(tmp)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()
    problems = _integrity(tmp)
    if problems:
        tmp.unlink(missing_ok=True)
        raise BackupError("The copy failed SQLite's integrity check: " + "; ".join(problems[:5]))
    tmp.replace(dest)


@dataclass
class BackupReport:
    path: Path
    problems: list[str] = field(default_factory=list)
    revision: str = ""  # the database's migration (alembic_version), "" if it has none
    head: str = ""  # the newest migration this version of Redlark knows
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.problems

    def lines(self) -> list[str]:
        out = [f"Backup: {self.path}"]
        if self.revision:
            note = "" if self.revision == self.head else f" (this version is at {self.head}; it updates on start)"
            out.append(f"Migration: {self.revision}{note}")
        out += [f"  {name}: {n}" for name, n in self.counts.items()]
        out += [f"Problem: {p}" for p in self.problems]
        out.append("OK: this backup can be restored" if self.ok else "NOT OK: don't restore this backup")
        return out


def check_backup(path: Path) -> BackupReport:
    """Whether a backup file is a whole, readable Redlark database: SQLite's integrity and foreign
    key checks pass, its migration is one this version knows, and its tables can be read."""
    report = BackupReport(path=path, head=_migration_head())
    if not path.is_file():
        report.problems.append("file not found")
        return report
    with path.open("rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            report.problems.append("not a SQLite database (if it ends in .gz, gunzip it first)")
            return report
    report.problems += _integrity(path)
    if report.problems:
        return report
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "users" not in tables:
            report.problems.append("no users table: this isn't a Redlark server database")
            return report
        if "alembic_version" in tables:
            row = con.execute("SELECT version_num FROM alembic_version").fetchone()
            report.revision = row[0] if row else ""
        if not report.revision:
            report.problems.append("no migration history (restore it with `redlark migrate --adopt-existing`)")
        elif report.revision not in _known_revisions():
            report.problems.append(f"migration {report.revision} is newer than this version of Redlark")
        bad_fks = con.execute("PRAGMA foreign_key_check").fetchall()
        if bad_fks:
            report.problems.append(f"{len(bad_fks)} rows point at missing rows (foreign key check)")
        for name in COUNTED_TABLES:
            if name in tables:
                report.counts[name] = con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
    except sqlite3.Error as exc:
        report.problems.append(f"couldn't read it: {exc}")
    finally:
        con.close()
    return report


def _integrity(path: Path) -> list[str]:
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            rows = [r[0] for r in con.execute("PRAGMA integrity_check").fetchall()]
        finally:
            con.close()
    except sqlite3.Error as exc:
        return [f"couldn't open it: {exc}"]
    return [] if rows == ["ok"] else rows


def _script():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    here = Path(__file__).resolve().parent / "db"
    cfg = Config(str(here / "alembic.ini"))
    cfg.set_main_option("script_location", str(here / "migrations"))
    return ScriptDirectory.from_config(cfg)


def _migration_head() -> str:
    return ",".join(_script().get_heads())


def _known_revisions() -> set[str]:
    return {rev.revision for rev in _script().walk_revisions()}

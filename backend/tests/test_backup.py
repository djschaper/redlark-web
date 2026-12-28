"""Backups of the hosted SQLite database: taking them, checking them, and restoring one to a working app.

The shell scripts in deploy/lightsail are run here with stand-ins for docker and curl, so their
failure handling is tested without a server.
"""

import gzip
import os
import shutil
import sqlite3
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from redlark.app import create_app
from redlark.backup import BackupError, backup_sqlite, check_backup, sqlite_path
from redlark.cli import app as cli
from redlark.config import Settings, get_settings
from redlark.core.model import Song

DEPLOY = Path(__file__).resolve().parents[2] / "deploy" / "lightsail"
runner = CliRunner()


def _cli(args, db: Path):
    get_settings.cache_clear()
    try:
        return runner.invoke(cli, args, env={"REDLARK_DATABASE_URL": f"sqlite:///{db}"}, catch_exceptions=False)
    finally:
        get_settings.cache_clear()


@pytest.fixture
def live_db(tmp_path):
    """A hosted database set up the way the server's is: by migrations, with a user, a library and a song."""
    db = tmp_path / "live" / "redlark.db"
    db.parent.mkdir()
    assert _cli(["migrate"], db).exit_code == 0
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{db}"))
    from redlark.auth import create_user
    from redlark.orgs import create_library, create_org

    with app.state.ctx.sessions() as s:
        user = create_user(s, "derek@x.org", "password1", "Derek")
        org = create_org(s, "Fort Langley", user)
        lib = create_library(s, org.id, "Sunday", user)
        s.commit()
        lib_id = lib.id
    from redlark.storage.sql import SqlStore

    SqlStore(app.state.ctx.sessions, lib_id).save_song(
        Song(title="10,000 Reasons", key="G", lyrics="[V1]\n.G\n Bless the Lord")
    )
    return db, lib_id


def test_backup_restores_to_a_working_app(live_db, tmp_path):
    db, lib_id = live_db
    # As backup.sh does: `redlark backup` inside the container, then gzip.
    copy = tmp_path / "backups" / "redlark-2026-12-28T101500Z.db"
    r = _cli(["backup", str(copy)], db)
    assert r.exit_code == 0, r.output
    with copy.open("rb") as f, gzip.open(f"{copy}.gz", "wb") as g:
        shutil.copyfileobj(f, g)
    copy.unlink()

    # As restore.sh does: gunzip into a scratch folder and check it.
    scratch = tmp_path / "scratch" / "redlark.db"
    scratch.parent.mkdir()
    with gzip.open(f"{copy}.gz", "rb") as g, scratch.open("wb") as f:
        shutil.copyfileobj(g, f)
    r = _cli(["check-backup", str(scratch)], scratch)
    assert r.exit_code == 0, r.output
    assert "OK: this backup can be restored" in r.output
    assert "users: 1" in r.output and "songs: 1" in r.output
    assert _cli(["migrate"], scratch).exit_code == 0

    # The restored copy runs the app: the account signs in and the song is there.
    restored = create_app(Settings(mode="server", database_url=f"sqlite:///{scratch}"))
    c = TestClient(restored)
    assert c.post("/api/auth/login", json={"email": "derek@x.org", "password": "password1"}).status_code == 200
    libs = c.get("/api/libraries").json()
    assert any(lib["id"] == lib_id for lib in libs)
    songs = c.get(f"/api/libraries/{lib_id}/songs").json()
    assert [s["title"] for s in songs] == ["10,000 Reasons"]
    assert c.get("/health").json()["status"] == "ok"


def test_backup_is_consistent_while_the_app_is_writing(live_db, tmp_path):
    db, _ = live_db
    writer = sqlite3.connect(db)
    writer.execute("BEGIN")
    writer.execute("UPDATE songs SET title = 'half-saved'")
    try:
        backup_sqlite(db, tmp_path / "copy.db")
    finally:
        writer.rollback()
        writer.close()
    con = sqlite3.connect(tmp_path / "copy.db")
    assert con.execute("SELECT title FROM songs").fetchall() == [("10,000 Reasons",)]
    con.close()
    assert not (tmp_path / "copy.db.partial").exists()


def test_backup_fails_loudly_without_a_database(tmp_path):
    with pytest.raises(BackupError):
        backup_sqlite(tmp_path / "missing.db", tmp_path / "copy.db")
    r = _cli(["backup", str(tmp_path / "copy.db")], tmp_path / "missing.db")
    assert r.exit_code == 1
    assert "Backup failed" in r.output


def test_backups_need_sqlite():
    with pytest.raises(BackupError):
        sqlite_path("postgresql+psycopg://redlark@db/redlark")
    with pytest.raises(BackupError):
        sqlite_path("sqlite:///:memory:")
    assert sqlite_path("sqlite:////data/redlark.db") == Path("/data/redlark.db")


def test_check_spots_a_gzipped_or_foreign_file(tmp_path):
    gz = tmp_path / "b.db.gz"
    gz.write_bytes(gzip.compress(b"SQLite format 3\x00" + b"\x00" * 100))
    report = check_backup(gz)
    assert not report.ok and "gunzip" in report.problems[0]
    assert not check_backup(tmp_path / "nope.db").ok


def test_check_spots_a_damaged_backup(live_db, tmp_path):
    db, _ = live_db
    copy = tmp_path / "copy.db"
    backup_sqlite(db, copy)
    data = bytearray(copy.read_bytes())
    page = 4096
    assert len(data) > 3 * page
    data[2 * page : 3 * page] = b"\xff" * page  # scribble over a page in the middle
    copy.write_bytes(bytes(data))
    report = check_backup(copy)
    assert not report.ok
    r = _cli(["check-backup", str(copy)], copy)
    assert r.exit_code == 1
    assert "NOT OK" in r.output


def test_check_spots_a_database_that_isnt_redlarks(tmp_path):
    other = tmp_path / "other.db"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE notes (id INTEGER)")
    con.commit()
    con.close()
    report = check_backup(other)
    assert not report.ok and "users" in report.problems[0]


def test_check_spots_a_backup_from_a_newer_version(live_db, tmp_path):
    db, _ = live_db
    copy = tmp_path / "copy.db"
    backup_sqlite(db, copy)
    con = sqlite3.connect(copy)
    con.execute("UPDATE alembic_version SET version_num = '9999'")
    con.commit()
    con.close()
    report = check_backup(copy)
    assert not report.ok
    assert "newer" in report.problems[0]


# ------------------------------------------------------------------ the shell scripts
needs_bash = pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="needs bash")


def _fake_bin(tmp_path: Path) -> Path:
    """Stand-ins for docker and curl that log their arguments, and fail when asked to."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(
        textwrap.dedent(
            """\
            #!/usr/bin/env bash
            echo "docker $*" >> "$FAKE_LOG"
            if [ -n "${FAKE_FAIL:-}" ] && [[ "$*" == *"$FAKE_FAIL"* ]]; then echo "simulated failure" >&2; exit 3; fi
            if [ "$1 $2" = "compose cp" ]; then printf 'SQLite format 3\\0' > "$4"; fi
            if [ "$1 $2" = "compose ps" ]; then echo abc123; fi
            if [ "$1" = run ]; then
              for a in "$@"; do case $a in *:/restore) cp "${a%:/restore}/redlark.db" "$FAKE_SEEN";; esac; done
            fi
            if [[ "$*" =~ -v\\ ([^ ]+):/out.*redlark\\ backup\\ /out/([^ ]+) ]]; then
              printf 'SQLite format 3\0' > "${BASH_REMATCH[1]}/${BASH_REMATCH[2]}"
            fi
            exit 0
            """
        )
    )
    (bin_dir / "curl").write_text('#!/usr/bin/env bash\necho "curl $*" >> "$FAKE_LOG"\n')
    for f in bin_dir.iterdir():
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    return bin_dir


def _run_script(tmp_path, name, args=(), env_file="", fail="", stdin=""):
    work = tmp_path / "lightsail"
    work.mkdir(exist_ok=True)
    shutil.copy(DEPLOY / name, work / name)
    (work / ".env").write_text(env_file)
    log = tmp_path / "calls.log"
    log.write_text("")
    env = {
        **os.environ,
        "PATH": f"{_fake_bin(tmp_path) if not (tmp_path / 'bin').exists() else tmp_path / 'bin'}:{os.environ['PATH']}",
        "FAKE_LOG": str(log),
        "FAKE_FAIL": fail,
        "FAKE_SEEN": str(tmp_path / "seen.db"),
        "HOME": str(tmp_path),
    }
    for key in ("REDLARK_BACKUP_BUCKET", "REDLARK_BACKUP_PING_URL", "REDLARK_IMAGE"):
        env.pop(key, None)
    p = subprocess.run(
        ["bash", str(work / name), *args], cwd=tmp_path, env=env, input=stdin, capture_output=True, text=True
    )
    return p, log.read_text(), work


@needs_bash
def test_backup_script_logs_success_and_pings(tmp_path):
    env = "REDLARK_BACKUP_BUCKET=my-bucket\nREDLARK_BACKUP_PING_URL=https://hc-ping.com/abc\n"
    p, calls, work = _run_script(tmp_path, "backup.sh", env_file=env)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "backed up redlark-" in p.stdout
    assert "redlark backup /data/backup.db" in calls
    assert "s3://my-bucket/db/redlark-" in calls
    assert "curl -fsS -m 10 --retry 3 -o /dev/null https://hc-ping.com/abc\n" in calls
    assert list((work / "backups").glob("redlark-*.db.gz"))


@needs_bash
def test_backup_script_failure_is_visible(tmp_path):
    env = "REDLARK_BACKUP_BUCKET=my-bucket\nREDLARK_BACKUP_PING_URL=https://hc-ping.com/abc\n"
    p, calls, _ = _run_script(tmp_path, "backup.sh", env_file=env, fail="s3 cp")
    assert p.returncode != 0
    assert "backup FAILED (exit 3)" in p.stdout
    assert "https://hc-ping.com/abc/fail" in calls
    assert "backed up" not in p.stdout


@needs_bash
def test_backup_script_failure_without_a_ping_url(tmp_path):
    p, calls, _ = _run_script(tmp_path, "backup.sh", env_file="REDLARK_BACKUP_BUCKET=b\n", fail="redlark backup")
    assert p.returncode != 0
    assert "backup FAILED" in p.stdout
    assert "curl" not in calls
    assert "s3" not in calls  # stopped at the first failure


@needs_bash
def test_backup_script_needs_a_bucket(tmp_path):
    p, calls, _ = _run_script(tmp_path, "backup.sh", env_file="REDLARK_BACKUP_PING_URL=https://hc-ping.com/abc\n")
    assert p.returncode == 1
    assert "backup FAILED: set REDLARK_BACKUP_BUCKET" in p.stdout
    assert "https://hc-ping.com/abc/fail" in calls


@needs_bash
def test_restore_check_tries_the_backup_on_a_scratch_copy(live_db, tmp_path):
    db, _ = live_db
    backup = tmp_path / "redlark-2026-12-28T101500Z.db.gz"
    backup.write_bytes(gzip.compress(db.read_bytes()))
    p, calls, _ = _run_script(tmp_path, "restore.sh", ["check", str(backup)])
    assert p.returncode == 0, p.stdout + p.stderr
    assert "redlark check-backup /restore/redlark.db && uv run --no-sync redlark migrate" in calls
    assert "compose" not in calls  # the live app and its data aren't touched
    assert (tmp_path / "seen.db").read_bytes() == db.read_bytes()  # what the check saw: the gunzipped backup


@needs_bash
def test_restore_stops_when_the_check_fails(live_db, tmp_path):
    db, _ = live_db
    backup = tmp_path / "b.db.gz"
    backup.write_bytes(gzip.compress(db.read_bytes()))
    p, calls, _ = _run_script(tmp_path, "restore.sh", ["apply", str(backup)], fail="check-backup")
    assert p.returncode != 0
    assert "compose stop" not in calls


@needs_bash
def test_restore_apply_asks_first(live_db, tmp_path):
    db, _ = live_db
    backup = tmp_path / "b.db.gz"
    backup.write_bytes(gzip.compress(db.read_bytes()))
    p, calls, _ = _run_script(tmp_path, "restore.sh", ["apply", str(backup)], stdin="no\n")
    assert p.returncode == 1
    assert "Cancelled, nothing changed." in p.stdout
    assert "compose" not in calls


@needs_bash
def test_restore_apply_saves_the_current_database_then_restores(live_db, tmp_path):
    db, _ = live_db
    backup = tmp_path / "b.db.gz"
    backup.write_bytes(gzip.compress(db.read_bytes()))
    p, calls, work = _run_script(tmp_path, "restore.sh", ["apply", str(backup)], stdin="restore\n")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Redlark is up" in p.stdout
    assert list((work / "backups").glob("redlark-before-restore-*.db.gz"))
    lines = calls.splitlines()
    saved = next(i for i, x in enumerate(lines) if "redlark backup /out/redlark-before-restore-" in x)
    stopped = lines.index("docker compose stop app")
    copied = next(i for i, x in enumerate(lines) if "cp /restore/pristine.db /data/redlark.db" in x)
    started = lines.index("docker compose up -d app")
    assert saved < stopped < copied < started


@needs_bash
def test_restore_usage(tmp_path):
    p, _, _ = _run_script(tmp_path, "restore.sh", ["oops"])
    assert p.returncode == 2
    assert "Usage" in p.stderr

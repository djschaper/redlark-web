"""Sets keep their own date: the name defaults to it but can be changed without losing it."""

import shutil
from datetime import date
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings
from redlark.core.usage_report import build_report
from redlark.storage.base import SetSummary, recent_sets, set_date, sort_sets
from redlark.storage.folder import FolderStore

REASONS = "10,000 Reasons (Bless The Lord)"


@pytest.fixture
def server(tmp_path):
    app = create_app(
        Settings(
            mode="server",
            database_url=f"sqlite:///{tmp_path / 's.db'}",
            allow_signup=True,
            attachments_dir=tmp_path / "files",
        )
    )
    c = TestClient(app)
    token = c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    c.lib = c.get("/api/libraries").json()[0]["id"]
    c.song = c.post(f"/api/libraries/{c.lib}/songs", json={"title": "Be Thou My Vision", "lyrics": "[V1]\n la"}).json()[
        "id"
    ]
    return c


def _save(c, name, day=None):
    body = {"name": name, "items": [{"song_id": c.song, "key": "D"}]}
    if day is not None:
        body["date"] = day
    r = c.post(f"/api/libraries/{c.lib}/sets", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_set_keeps_its_date_under_a_custom_name(server):
    c = server
    saved = _save(c, "Christmas Eve candlelight", "2026-12-24")
    assert saved["date"] == "2026-12-24" and saved["name"] == "Christmas Eve candlelight"
    got = c.get(f"/api/libraries/{c.lib}/sets/{saved['id']}").json()
    assert got["date"] == "2026-12-24"

    # Renamed (with a suffix), it keeps its date.
    r = c.put(
        f"/api/libraries/{c.lib}/sets/{saved['id']}",
        json={"name": "2026-12-24 Late", "date": "2026-12-24", "items": [{"song_id": c.song}]},
    )
    assert r.status_code == 200 and r.json()["date"] == "2026-12-24" and r.json()["name"] == "2026-12-24 Late"


def test_older_apps_without_a_date_get_it_from_the_name(server):
    c = server
    assert _save(c, "2026-12-27 Morning")["date"] == "2026-12-27"
    assert _save(c, "Easter ideas")["date"] == ""


def test_a_bad_date_is_refused(server):
    r = server.post(
        f"/api/libraries/{server.lib}/sets",
        json={"name": "x", "date": "2026-13-01", "items": [{"song_id": server.song}]},
    )
    assert r.status_code == 422


def test_sets_list_newest_date_first_then_undated(server):
    c = server
    _save(c, "Easter ideas")
    _save(c, "2026-12-20")
    _save(c, "Christmas Eve", "2026-12-24")
    _save(c, "2026-12-27 Evening", "2026-12-27")
    sets = c.get(f"/api/libraries/{c.lib}/sets").json()
    assert [(s["name"], s["date"]) for s in sets] == [
        ("2026-12-27 Evening", "2026-12-27"),
        ("Christmas Eve", "2026-12-24"),
        ("2026-12-20", "2026-12-20"),
        ("Easter ideas", ""),
    ]
    # The desktop sync manifest keeps the fields every desktop app version knows.
    manifest = c.get(f"/api/libraries/{c.lib}/sync/manifest").json()
    assert set(manifest["sets"][0]) == {"id", "name", "last_modified"}


def test_usage_report_and_recent_dots_use_the_set_date(server):
    c = server
    _save(c, "Christmas Eve", "2026-12-24")
    data = c.get(f"/api/libraries/{c.lib}/reports/usage", params={"start": "2026-12-01", "end": "2026-12-31"}).json()
    assert [(s["date"], s["name"]) for s in data["sets"]] == [("2026-12-24", "Christmas Eve")]
    assert data["undated_sets"] == []
    song = next(s for s in c.get(f"/api/libraries/{c.lib}/songs").json() if s["id"] == c.song)
    assert song["last_set"] == "Christmas Eve"


def test_helpers():
    assert set_date("Easter", "2026-04-05") == date(2026, 4, 5)
    assert set_date("2026-04-05 AM") == date(2026, 4, 5)
    assert set_date("Easter", "nonsense") is None
    sets = [
        SetSummary("a", "Ideas"),
        SetSummary("b", "Eve", date="2026-12-24"),
        SetSummary("c", "x", date="2027-01-03"),
    ]
    assert [s.id for s in sort_sets(sets)] == ["c", "b", "a"]
    assert [s.id for s in recent_sets(sets, 2)] == ["c", "b"]


def test_folder_library_writes_the_date_into_the_set_file(tmp_path, fixtures):
    root = tmp_path / "OpenSong"
    (root / "Songs").mkdir(parents=True)
    (root / "Sets").mkdir()
    shutil.copy(fixtures / "songs" / REASONS, root / "Songs")
    old = '<set><slide_groups><slide_group name="{}" type="song" presentation="" path="/"/></slide_groups></set>'
    (root / "Sets" / "2020-01-05").write_text(old.format(REASONS))
    (root / "Sets" / "Ideas").write_text(old.format(REASONS))
    (root / "Sets" / "Broken").write_text("not xml")
    store = FolderStore(root)

    from redlark.core.model import SetItem, SongSet

    store.save_set(SongSet(name="Christmas Eve", date="2026-12-24", items=[SetItem(name=REASONS, song_id=REASONS)]))
    assert 'date="2026-12-24"' in (root / "Sets" / "Christmas Eve").read_text()
    assert store.get_set("Christmas Eve").date == "2026-12-24"
    assert store.get_set("2020-01-05").date == "2020-01-05"  # an old file: dated by its name
    assert [(s.name, s.date) for s in store.list_sets()] == [
        ("Christmas Eve", "2026-12-24"),
        ("2020-01-05", "2020-01-05"),
        ("Ideas", ""),
        ("Broken", ""),
    ]
    report = build_report(store, date(2026, 12, 1), date(2026, 12, 31))
    assert [s.name for s in report.sets] == ["Christmas Eve"]


def test_existing_sqlite_library_gets_set_dates(tmp_path):
    """A desktop .db library (or `redlark serve` on SQLite) made before sets had dates."""
    from redlark.db.session import create_all, make_engine

    url = f"sqlite:///{tmp_path / 'old.db'}"
    eng = make_engine(url)
    create_all(eng)
    with eng.begin() as conn:
        conn.execute(sa.text("ALTER TABLE sets DROP COLUMN set_date"))
        conn.execute(
            sa.text("INSERT INTO libraries (id, name, set_song_path, created_at) VALUES ('L1', 'L', '/', :t)"),
            {"t": "2026-01-01 00:00:00"},
        )
        conn.execute(
            sa.text("INSERT INTO sets (id, library_id, name, last_modified) VALUES ('S1', 'L1', '2026-12-20 AM', '')")
        )
        conn.execute(sa.text("INSERT INTO sets (id, library_id, name, last_modified) VALUES ('S2', 'L1', 'Ideas', '')"))
    create_all(eng)
    create_all(eng)  # a second start changes nothing
    with eng.connect() as conn:
        assert dict(conn.execute(sa.text("SELECT id, set_date FROM sets")).all()) == {"S1": "2026-12-20", "S2": ""}
    eng.dispose()


def test_migration_dates_existing_sets(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config

    from redlark.config import get_settings

    url = f"sqlite:///{tmp_path / 'live.db'}"
    monkeypatch.setenv("REDLARK_DATABASE_URL", url)
    get_settings.cache_clear()
    root = Path(__file__).resolve().parents[1] / "redlark" / "db"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    try:
        command.upgrade(cfg, "0003")
        eng = sa.create_engine(url)
        with eng.begin() as conn:
            conn.execute(
                sa.text("INSERT INTO libraries (id, name, set_song_path, created_at) VALUES ('L1', 'L', '/', :t)"),
                {"t": "2026-01-01 00:00:00"},
            )
            for sid, name in [("S1", "2026-12-20"), ("S2", "2026-12-27 Evening"), ("S3", "Easter ideas")]:
                conn.execute(
                    sa.text("INSERT INTO sets (id, library_id, name, last_modified) VALUES (:i, 'L1', :n, '')"),
                    {"i": sid, "n": name},
                )
        eng.dispose()
        command.upgrade(cfg, "head")
        eng = sa.create_engine(url)
        with eng.connect() as conn:
            got = dict(conn.execute(sa.text("SELECT id, set_date FROM sets")).all())
        assert got == {"S1": "2026-12-20", "S2": "2026-12-27", "S3": ""}
        eng.dispose()
        command.downgrade(cfg, "0003")
    finally:
        get_settings.cache_clear()

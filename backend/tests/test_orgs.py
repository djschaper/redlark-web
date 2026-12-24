"""Organizations, people (accounts and name-only), teams and set rosters."""

from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings


@pytest.fixture
def server(tmp_path):
    return create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))


def _signup(app, email, library_name=""):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "library_name": library_name})
    assert r.status_code == 201, r.text
    return c


def _login(app, email, password):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
    return c


def test_signup_makes_org_and_library(server):
    c = _signup(server, "derek@x.org", "Church")
    orgs = c.get("/api/orgs").json()
    assert len(orgs) == 1 and orgs[0]["role"] == "owner"
    lib = c.get("/api/libraries").json()[0]
    assert lib["name"] == "Church" and lib["org_id"] == orgs[0]["id"] and lib["org_name"] == orgs[0]["name"]
    # A second library lands in the same org; it can also be named explicitly.
    c.post("/api/libraries", json={"name": "Youth"})
    c.post("/api/libraries", json={"name": "Choir", "org_id": orgs[0]["id"]})
    libs = c.get("/api/libraries").json()
    assert {lib["name"] for lib in libs} == {"Church", "Youth", "Choir"}
    assert {lib["org_id"] for lib in libs} == {orgs[0]["id"]}
    people = c.get(f"/api/orgs/{orgs[0]['id']}/people").json()
    assert [p["email"] for p in people] == ["derek@x.org"]


def test_org_admin_reaches_every_library_members_only_theirs(server):
    owner = _signup(server, "derek@x.org", "Church")
    org = owner.get("/api/orgs").json()[0]["id"]
    church = owner.get("/api/libraries").json()[0]["id"]
    youth = owner.post("/api/libraries", json={"name": "Youth"}).json()["id"]

    # Adding someone to a library makes them an org member too.
    owner.post(
        f"/api/libraries/{church}/members", json={"email": "amy@x.org", "password": "password2", "role": "editor"}
    )
    members = {m["email"]: m["role"] for m in owner.get(f"/api/orgs/{org}/members").json()}
    assert members == {"derek@x.org": "owner", "amy@x.org": "member"}
    amy = _login(server, "amy@x.org", "password2")
    assert [lib["id"] for lib in amy.get("/api/libraries").json()] == [church]
    assert amy.get(f"/api/libraries/{youth}/songs").status_code == 404
    assert amy.post(f"/api/orgs/{org}/teams", json={"name": "Band"}).status_code == 403

    # As an org admin she owns every library in the org without a library membership.
    assert owner.post(f"/api/orgs/{org}/members", json={"email": "amy@x.org", "role": "admin"}).status_code == 201
    roles = {lib["id"]: lib["role"] for lib in amy.get("/api/libraries").json()}
    assert roles == {church: "owner", youth: "owner"}
    assert amy.post(f"/api/libraries/{youth}/songs", json={"title": "New"}).status_code == 201
    # Admins can't make or remove owners.
    assert amy.post(f"/api/orgs/{org}/members", json={"email": "derek@x.org", "role": "member"}).status_code == 403

    stranger = _signup(server, "zed@x.org")
    assert stranger.get(f"/api/orgs/{org}/teams").status_code == 404


def test_last_owner_stays(server):
    owner = _signup(server, "derek@x.org")
    org = owner.get("/api/orgs").json()[0]["id"]
    me = owner.get("/api/info").json()["user"]["id"]
    assert owner.delete(f"/api/orgs/{org}/members/{me}").status_code == 400
    assert owner.post(f"/api/orgs/{org}/members", json={"email": "derek@x.org", "role": "admin"}).status_code == 400


def _setup_band(server):
    owner = _signup(server, "derek@x.org", "Church")
    org = owner.get("/api/orgs").json()[0]["id"]
    lib = owner.get("/api/libraries").json()[0]["id"]
    owner.post(f"/api/libraries/{lib}/members", json={"email": "amy@x.org", "password": "password2", "role": "editor"})
    guest = owner.post(f"/api/orgs/{org}/people", json={"name": "Guest Drummer"})
    assert guest.status_code == 201 and guest.json()["user_id"] is None
    people = {p["name"]: p["id"] for p in owner.get(f"/api/orgs/{org}/people").json()}
    song = owner.post(f"/api/libraries/{lib}/songs", json={"title": "Song", "key": "G", "lyrics": "[V1]\n Hi"}).json()
    set_id = owner.post(
        f"/api/libraries/{lib}/sets", json={"name": "2027-01-03", "items": [{"song_id": song["id"], "key": "G"}]}
    ).json()["id"]
    return owner, org, lib, people, set_id


def test_teams_and_set_roster(server):
    owner, org, lib, people, set_id = _setup_band(server)
    assert set(people) == {"derek", "amy", "Guest Drummer"}
    team = owner.post(
        f"/api/orgs/{org}/teams", json={"name": "Sunday band", "person_ids": [people["amy"], people["Guest Drummer"]]}
    ).json()
    assert [p["name"] for p in team["people"]] == ["amy", "Guest Drummer"]
    # Someone can be on more than one team.
    owner.post(f"/api/orgs/{org}/teams", json={"name": "Youth band", "person_ids": [people["amy"]]})
    assert [t["name"] for t in owner.get(f"/api/orgs/{org}/teams").json()] == ["Sunday band", "Youth band"]

    roster_url = f"/api/libraries/{lib}/sets/{set_id}/roster"
    assert owner.get(roster_url).json() == {"team_id": None, "team_name": "", "people": []}
    # Start from the preset team...
    r = owner.put(roster_url, json={"team_id": team["id"]}).json()
    assert r["team_name"] == "Sunday band" and [p["name"] for p in r["people"]] == ["amy", "Guest Drummer"]
    # ...then change it for this week.
    r = owner.put(roster_url, json={"team_id": team["id"], "person_ids": [people["amy"], people["derek"]]}).json()
    assert [p["name"] for p in r["people"]] == ["amy", "derek"]
    # Changing the team later leaves the set alone.
    owner.put(f"/api/orgs/{org}/teams/{team['id']}", json={"name": "Sunday band", "person_ids": [people["derek"]]})
    assert [p["name"] for p in owner.get(roster_url).json()["people"]] == ["amy", "derek"]
    # Or build one from scratch.
    r = owner.put(roster_url, json={"person_ids": [people["Guest Drummer"]]}).json()
    assert r["team_id"] is None and [p["name"] for p in r["people"]] == ["Guest Drummer"]

    # Saving the set again (by name, as the set panel and desktop sync do) keeps the roster.
    song_id = owner.get(f"/api/libraries/{lib}/sets/{set_id}").json()["items"][0]["song_id"]
    owner.post(f"/api/libraries/{lib}/sets", json={"name": "2027-01-03", "items": [{"song_id": song_id, "key": "A"}]})
    assert [p["name"] for p in owner.get(roster_url).json()["people"]] == ["Guest Drummer"]


def test_roster_rules(server):
    owner, org, lib, people, set_id = _setup_band(server)
    roster_url = f"/api/libraries/{lib}/sets/{set_id}/roster"
    team = owner.post(f"/api/orgs/{org}/teams", json={"name": "Band", "person_ids": list(people.values())}).json()
    owner.put(roster_url, json={"team_id": team["id"]})

    # Deleting the team keeps the set's people.
    owner.delete(f"/api/orgs/{org}/teams/{team['id']}")
    r = owner.get(roster_url).json()
    assert r["team_id"] is None and len(r["people"]) == 3

    # Deleting a name-only person takes them off rosters; account people can't be deleted that way.
    assert owner.delete(f"/api/orgs/{org}/people/{people['amy']}").status_code == 400
    assert owner.delete(f"/api/orgs/{org}/people/{people['Guest Drummer']}").status_code == 204
    assert {p["name"] for p in owner.get(roster_url).json()["people"]} == {"derek", "amy"}

    # Removing a member from the org keeps their name on past sets, as a name-only person.
    amy_user = owner.get(f"/api/libraries/{lib}/members").json()
    amy_id = next(m["id"] for m in amy_user if m["email"] == "amy@x.org")
    assert owner.delete(f"/api/orgs/{org}/members/{amy_id}").status_code == 204
    roster = {p["name"]: p for p in owner.get(roster_url).json()["people"]}
    assert roster["amy"]["user_id"] is None
    assert "amy@x.org" not in [m["email"] for m in owner.get(f"/api/libraries/{lib}/members").json()]

    # People from another org are refused; viewers can't change rosters.
    other = _signup(server, "zed@x.org")
    other_org = other.get("/api/orgs").json()[0]["id"]
    zed = other.get(f"/api/orgs/{other_org}/people").json()[0]["id"]
    assert owner.put(roster_url, json={"person_ids": [zed]}).status_code == 400
    owner.post(f"/api/libraries/{lib}/members", json={"email": "vic@x.org", "password": "password3", "role": "viewer"})
    vic = _login(server, "vic@x.org", "password3")
    assert vic.get(roster_url).status_code == 200
    assert vic.put(roster_url, json={"person_ids": []}).status_code == 403

    # Deleting the set deletes its roster.
    owner.delete(f"/api/libraries/{lib}/sets/{set_id}")
    assert owner.get(roster_url).status_code == 404


def test_orgs_are_server_only(tmp_path, monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    c = TestClient(create_app(Settings(mode="local", data_dir=tmp_path / "data")))
    assert c.get("/api/orgs").status_code == 400


# ---------------------------------------------------------------- migration of existing data


def _alembic(url, monkeypatch):
    from alembic.config import Config

    from redlark.config import get_settings

    monkeypatch.setenv("REDLARK_DATABASE_URL", url)
    get_settings.cache_clear()
    root = Path(__file__).resolve().parents[1] / "redlark" / "db"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    return cfg


def _seed_v2_data(url):
    """What a live database looks like before this change: two libraries, an admin, an owner, a viewer."""
    from datetime import UTC, datetime

    eng = sa.create_engine(url)
    now = datetime.now(UTC)
    with eng.begin() as conn:
        for uid, email, name, admin in [
            ("u1", "derek@x.org", "Derek", True),
            ("u2", "amy@x.org", "Amy", False),
            ("u3", "vic@x.org", "Vic", False),
            ("u4", "nolib@x.org", "", False),
        ]:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, email, name, password_hash, is_admin, created_at) "
                    "VALUES (:id, :e, :n, 'x', :a, :t)"
                ),
                {"id": uid, "e": email, "n": name, "a": admin, "t": now},
            )
        for lid, name in [("L1", "Church"), ("L2", "Youth")]:
            conn.execute(
                sa.text("INSERT INTO libraries (id, name, set_song_path, created_at) VALUES (:id, :n, '/', :t)"),
                {"id": lid, "n": name, "t": now},
            )
        for uid, lid, role in [("u1", "L1", "owner"), ("u2", "L2", "owner"), ("u3", "L1", "viewer")]:
            conn.execute(
                sa.text("INSERT INTO memberships (user_id, library_id, role) VALUES (:u, :l, :r)"),
                {"u": uid, "l": lid, "r": role},
            )
        conn.execute(
            sa.text("INSERT INTO sets (id, library_id, name, last_modified) VALUES ('S1', 'L1', '2026-12-20', '')")
        )
    eng.dispose()


def test_migration_puts_existing_data_in_one_org(tmp_path, monkeypatch):
    from alembic import command

    from redlark.config import get_settings

    url = f"sqlite:///{tmp_path / 'live.db'}"
    cfg = _alembic(url, monkeypatch)
    try:
        command.upgrade(cfg, "0002")
        _seed_v2_data(url)
        command.upgrade(cfg, "head")
        eng = sa.create_engine(url)
        with eng.connect() as conn:
            orgs = conn.execute(sa.text("SELECT id, name FROM organizations")).all()
            assert len(orgs) == 1 and orgs[0].name == "Derek's organization"
            org_id = orgs[0].id
            assert set(
                conn.execute(sa.text("SELECT library_id FROM org_libraries WHERE org_id = :o"), {"o": org_id}).scalars()
            ) == {"L1", "L2"}
            roles = dict(conn.execute(sa.text("SELECT user_id, role FROM org_members")).all())
            assert roles == {"u1": "owner", "u2": "owner", "u3": "member", "u4": "member"}
            names = dict(conn.execute(sa.text("SELECT user_id, name FROM people")).all())
            assert names == {"u1": "Derek", "u2": "Amy", "u3": "Vic", "u4": "nolib@x.org"}
            # Untouched: library roles and sets.
            assert conn.execute(sa.text("SELECT count(*) FROM memberships")).scalar() == 3
            assert conn.execute(sa.text("SELECT name FROM sets")).scalar() == "2026-12-20"
        eng.dispose()

        # The app then works on it: Vic still only views Church, Derek can build teams.
        from redlark.auth import hash_password

        eng = sa.create_engine(url)
        with eng.begin() as conn:
            conn.execute(sa.text("UPDATE users SET password_hash = :h"), {"h": hash_password("password1")})
        eng.dispose()
        app = create_app(Settings(mode="server", database_url=url))
        vic = _login(app, "vic@x.org", "password1")
        assert [(lib["name"], lib["role"]) for lib in vic.get("/api/libraries").json()] == [("Church", "viewer")]
        derek = _login(app, "derek@x.org", "password1")
        people = derek.get(f"/api/orgs/{org_id}/people").json()
        r = derek.put("/api/libraries/L1/sets/S1/roster", json={"person_ids": [p["id"] for p in people]})
        assert r.status_code == 200 and len(r.json()["people"]) == 4

        command.downgrade(cfg, "0002")
        eng = sa.create_engine(url)
        assert "organizations" not in sa.inspect(eng).get_table_names()
        eng.dispose()
    finally:
        get_settings.cache_clear()


def test_migration_on_empty_database(tmp_path, monkeypatch):
    from alembic import command

    from redlark.config import get_settings

    url = f"sqlite:///{tmp_path / 'new.db'}"
    try:
        command.upgrade(_alembic(url, monkeypatch), "head")
        eng = sa.create_engine(url)
        with eng.connect() as conn:
            assert conn.execute(sa.text("SELECT count(*) FROM organizations")).scalar() == 0
        eng.dispose()
    finally:
        get_settings.cache_clear()


def test_adopting_an_old_database_still_organizes_it(tmp_path, monkeypatch):
    """A copy of an older desktop/server database (no migration history, schema 0001)."""
    from alembic import command
    from typer.testing import CliRunner

    from redlark.cli import app as cli
    from redlark.config import get_settings

    url = f"sqlite:///{tmp_path / 'old.db'}"
    cfg = _alembic(url, monkeypatch)
    try:
        command.upgrade(cfg, "0001")
        _seed_v2_data(url)
        eng = sa.create_engine(url)
        with eng.begin() as conn:
            conn.execute(sa.text("DROP TABLE alembic_version"))
        eng.dispose()
        result = CliRunner().invoke(cli, ["migrate", "--adopt-existing"])
        assert result.exit_code == 0, result.output
        eng = sa.create_engine(url)
        with eng.connect() as conn:
            assert conn.execute(sa.text("SELECT count(*) FROM org_libraries")).scalar() == 2
            assert "attachments" in sa.inspect(eng).get_table_names()
        eng.dispose()
    finally:
        get_settings.cache_clear()

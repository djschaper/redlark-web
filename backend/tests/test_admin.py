"""The admin page's API: site admins manage accounts and organizations; nobody else can."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from typer.testing import CliRunner

from redlark.app import create_app
from redlark.config import Settings
from redlark.db.models import Library, Organization, User


@pytest.fixture
def server(tmp_path):
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))
    # The first site admin comes from the command line in real use; here it's made directly.
    from redlark.admin import create_account

    with app.state.ctx.sessions() as db:
        create_account(db, "root@x.org", "password0", "Root", is_admin=True)
        db.commit()
    return app


def _login(app, email, password):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def _signup(app, email, library_name="Church"):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "library_name": library_name})
    assert r.status_code == 201, r.text
    return c


def _user_id(admin, email):
    return next(u["id"] for u in admin.get("/api/admin/users").json() if u["email"] == email)


def test_only_site_admins_reach_the_admin_api(server):
    anon = TestClient(server)
    assert anon.get("/api/admin/users").status_code == 401
    owner = _signup(server, "derek@x.org")  # owner of his own org, but not a site admin
    for method, url in (
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/orgs"),
        ("POST", "/api/admin/users"),
        ("PATCH", "/api/admin/users/x"),
        ("PUT", "/api/admin/users/x/password"),
        ("DELETE", "/api/admin/users/x"),
        ("POST", "/api/admin/orgs/x/members"),
    ):
        assert owner.request(method, url, json={}).status_code == 403, (method, url)


def test_admin_page_is_not_offered_in_local_mode(tmp_path):
    app = create_app(Settings(mode="local", data_dir=tmp_path))
    assert TestClient(app).get("/api/admin/users").status_code == 404


def test_create_account_with_its_own_organization_and_library(server):
    admin = _login(server, "root@x.org", "password0")
    r = admin.post(
        "/api/admin/users",
        json={
            "email": "Pat@Example.org",
            "name": "Pat",
            "password": "starting1",
            "org_name": "Hope Church",
            "library_name": "Hope songs",
        },
    )
    assert r.status_code == 201, r.text
    row = r.json()
    assert row["email"] == "pat@example.org" and row["libraries"] == 1 and not row["is_admin"]
    assert [(o["name"], o["role"]) for o in row["orgs"]] == [("Hope Church", "owner")]

    org = next(o for o in admin.get("/api/admin/orgs").json() if o["name"] == "Hope Church")
    assert [lib["name"] for lib in org["libraries"]] == ["Hope songs"]
    assert [m["email"] for m in org["members"]] == ["pat@example.org"]

    pat = _login(server, "pat@example.org", "starting1")
    assert [lib["name"] for lib in pat.get("/api/libraries").json()] == ["Hope songs"]
    assert [o["name"] for o in pat.get("/api/orgs").json()] == ["Hope Church"]


def test_create_account_errors_are_plain(server):
    admin = _login(server, "root@x.org", "password0")
    short = admin.post("/api/admin/users", json={"email": "a@x.org", "password": "short"})
    assert short.status_code == 400 and "8 characters" in short.json()["detail"]
    taken = admin.post("/api/admin/users", json={"email": "root@x.org", "password": "password9"})
    assert taken.status_code == 400 and "already exists" in taken.json()["detail"]


def test_add_existing_account_to_an_org_and_join_on_create(server):
    admin = _login(server, "root@x.org", "password0")
    _signup(server, "derek@x.org")
    org_id = next(
        o["id"] for o in admin.get("/api/admin/orgs").json() if any(m["email"] == "derek@x.org" for m in o["members"])
    )
    # An account made straight into an existing org.
    r = admin.post(
        "/api/admin/users", json={"email": "amy@x.org", "password": "password2", "org_id": org_id, "role": "admin"}
    )
    assert r.status_code == 201, r.text
    # And an existing account added to it.
    _signup(server, "sam@x.org", "Sam's songs")
    r = admin.post(f"/api/admin/orgs/{org_id}/members", json={"email": "sam@x.org", "role": "member"})
    assert r.status_code == 201, r.text
    roles = {m["email"]: m["role"] for m in r.json()["members"]}
    assert roles == {"derek@x.org": "owner", "amy@x.org": "admin", "sam@x.org": "member"}
    # Amy is an org admin, so she reaches the org's library.
    amy = _login(server, "amy@x.org", "password2")
    assert [lib["name"] for lib in amy.get("/api/libraries").json()] == ["Church"]
    missing = admin.post(f"/api/admin/orgs/{org_id}/members", json={"email": "nobody@x.org"})
    assert missing.status_code == 404


def test_reset_password_signs_the_account_out(server):
    admin = _login(server, "root@x.org", "password0")
    derek = _signup(server, "derek@x.org")
    uid = _user_id(admin, "derek@x.org")
    assert admin.put(f"/api/admin/users/{uid}/password", json={"password": "short"}).status_code == 400
    assert admin.put(f"/api/admin/users/{uid}/password", json={"password": "brand-new-1"}).status_code == 204
    assert derek.get("/api/libraries").status_code == 401
    _login(server, "derek@x.org", "brand-new-1")


def test_disable_and_enable_an_account(server):
    admin = _login(server, "root@x.org", "password0")
    derek = _signup(server, "derek@x.org")
    uid = _user_id(admin, "derek@x.org")
    r = admin.patch(f"/api/admin/users/{uid}", json={"disabled": True})
    assert r.status_code == 200 and r.json()["disabled"]
    assert derek.get("/api/libraries").status_code == 401
    again = TestClient(server).post("/api/auth/login", json={"email": "derek@x.org", "password": "password1"})
    assert again.status_code == 403 and "turned off" in again.json()["detail"]
    assert not admin.patch(f"/api/admin/users/{uid}", json={"disabled": False}).json()["disabled"]
    _login(server, "derek@x.org", "password1")


def test_admins_cannot_lock_themselves_or_everyone_out(server):
    admin = _login(server, "root@x.org", "password0")
    me = _user_id(admin, "root@x.org")
    assert admin.patch(f"/api/admin/users/{me}", json={"disabled": True}).status_code == 400
    assert admin.patch(f"/api/admin/users/{me}", json={"is_admin": False}).status_code == 400
    assert admin.delete(f"/api/admin/users/{me}").status_code == 400
    # A second admin can be made, and then removed again.
    _signup(server, "derek@x.org")
    uid = _user_id(admin, "derek@x.org")
    assert admin.patch(f"/api/admin/users/{uid}", json={"is_admin": True}).json()["is_admin"]
    derek = _login(server, "derek@x.org", "password1")
    assert derek.get("/api/admin/users").status_code == 200
    assert not admin.patch(f"/api/admin/users/{uid}", json={"is_admin": False}).json()["is_admin"]
    assert derek.get("/api/admin/users").status_code == 403


def test_delete_account_takes_its_own_org_and_leaves_shared_ones(server, tmp_path):
    admin = _login(server, "root@x.org", "password0")
    derek = _signup(server, "derek@x.org")
    church = derek.get("/api/libraries").json()[0]
    derek.post(f"/api/libraries/{church['id']}/songs", json={"title": "Amazing Grace", "lyrics": "[V1]\n x\n"})
    org_id = church["org_id"]
    # Amy owns her own org and is a member of Derek's.
    _signup(server, "amy@x.org", "Amy's songs")
    admin.post(f"/api/admin/orgs/{org_id}/members", json={"email": "amy@x.org"})
    team = derek.post(f"/api/orgs/{org_id}/teams", json={"name": "Band", "person_ids": []}).json()
    amy_person = next(p for p in derek.get(f"/api/orgs/{org_id}/people").json() if p["email"] == "amy@x.org")
    derek.put(f"/api/orgs/{org_id}/teams/{team['id']}", json={"name": "Band", "person_ids": [amy_person["id"]]})
    files = tmp_path / "attachments"
    amy_lib = next(
        o for o in admin.get("/api/admin/orgs").json() if o["name"] != derek.get("/api/orgs").json()[0]["name"]
    )
    (files / amy_lib["libraries"][0]["id"]).mkdir(parents=True)

    uid = _user_id(admin, "amy@x.org")
    plan = admin.get(f"/api/admin/users/{uid}/delete-plan").json()
    assert [o["name"] for o in plan["delete_orgs"]] == [amy_lib["name"]]
    assert [o["id"] for o in plan["leave_orgs"]] == [org_id]
    r = admin.delete(f"/api/admin/users/{uid}")
    assert r.status_code == 200, r.text

    emails = [u["email"] for u in admin.get("/api/admin/users").json()]
    assert "amy@x.org" not in emails
    assert [o["id"] for o in admin.get("/api/admin/orgs").json()] == [org_id]
    assert not (files / amy_lib["libraries"][0]["id"]).exists()
    # Derek's library and song are untouched; Amy stays on his team as a name-only person.
    assert [s["title"] for s in derek.get(f"/api/libraries/{church['id']}/songs").json()] == ["Amazing Grace"]
    band = derek.get(f"/api/orgs/{org_id}/teams").json()[0]
    assert [p["id"] for p in band["people"]] == [amy_person["id"]]
    with server.state.ctx.sessions() as db:
        assert db.scalar(select(User).where(User.email == "amy@x.org")) is None
        assert len(db.scalars(select(Library)).all()) == 1
        assert len(db.scalars(select(Organization)).all()) == 1


def test_delete_is_refused_for_the_only_owner_of_a_shared_org(server):
    admin = _login(server, "root@x.org", "password0")
    derek = _signup(server, "derek@x.org")
    org_id = derek.get("/api/orgs").json()[0]["id"]
    admin.post("/api/admin/users", json={"email": "amy@x.org", "password": "password2", "org_id": org_id})
    uid = _user_id(admin, "derek@x.org")
    assert admin.get(f"/api/admin/users/{uid}/delete-plan").json()["blocked_by"][0]["id"] == org_id
    r = admin.delete(f"/api/admin/users/{uid}")
    assert r.status_code == 400 and "only owner" in r.json()["detail"]
    assert "derek@x.org" in [u["email"] for u in admin.get("/api/admin/users").json()]


def test_usage_counts(server):
    admin = _login(server, "root@x.org", "password0")
    derek = _signup(server, "derek@x.org")
    lib = derek.get("/api/libraries").json()[0]["id"]
    song = derek.post(f"/api/libraries/{lib}/songs", json={"title": "A", "lyrics": "[V1]\n x\n"}).json()
    derek.post(f"/api/libraries/{lib}/sets", json={"name": "2027-01-03", "items": [{"song_id": song["id"]}]})
    org = next(o for o in admin.get("/api/admin/orgs").json() if o["members"])
    assert (org["songs"], org["sets"], org["storage_bytes"]) == (1, 1, 0)
    row = next(u for u in admin.get("/api/admin/users").json() if u["email"] == "derek@x.org")
    assert row["created_at"] and row["last_sign_in"] and row["libraries"] == 1


def test_cli_create_and_delete_user(tmp_path, monkeypatch):
    from redlark.cli import app as cli
    from redlark.config import get_settings

    db_url = f"sqlite:///{tmp_path / 'cli.db'}"
    server = create_app(Settings(mode="server", database_url=db_url))  # makes the tables
    monkeypatch.setenv("REDLARK_DATABASE_URL", db_url)
    get_settings.cache_clear()
    monkeypatch.setattr("redlark.cli.typer.confirm", lambda *a, **k: pytest.fail("asked despite --yes"))
    runner = CliRunner()
    r = runner.invoke(
        cli,
        ["create-user", "pat@x.org", "--password", "password1", "--library", "Hope songs", "--org", "Hope Church"],
    )
    assert r.exit_code == 0, r.output
    pat = _login(server, "pat@x.org", "password1")
    assert [o["name"] for o in pat.get("/api/orgs").json()] == ["Hope Church"]
    r = runner.invoke(cli, ["set-admin", "pat@x.org"])
    assert r.exit_code == 0, r.output
    assert pat.get("/api/admin/users").status_code == 200
    # The only site admin can't be deleted; once there's another, Pat can.
    assert runner.invoke(cli, ["delete-user", "pat@x.org", "--yes"]).exit_code != 0
    r = runner.invoke(cli, ["create-user", "root@x.org", "--password", "password0", "--admin"])
    assert r.exit_code == 0, r.output
    r = runner.invoke(cli, ["delete-user", "pat@x.org", "--yes"])
    assert r.exit_code == 0, r.output
    with server.state.ctx.sessions() as db:
        assert db.scalars(select(Organization)).all() == []
    get_settings.cache_clear()

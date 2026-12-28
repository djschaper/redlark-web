"""Deleting your own account (Settings > Your account > Delete my account)."""

import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from redlark import accounts
from redlark.app import create_app
from redlark.auth import create_user
from redlark.config import Settings
from redlark.db.models import Library, Organization, Person, SongRow, User

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(256)) * 40


@pytest.fixture
def server(tmp_path):
    return create_app(
        Settings(
            mode="server",
            database_url=f"sqlite:///{tmp_path / 's.db'}",
            allow_signup=True,
            attachments_dir=tmp_path / "files",
        )
    )


def _signup(app, email, name=""):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "name": name})
    assert r.status_code == 201, r.text
    return c


def _login(app, email, password="password1"):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
    return c


def _delete(c, password="password1"):
    return c.request("DELETE", "/api/auth/me", json={"password": password})


def _db(app):
    return app.state.ctx.sessions()


def _org(c):
    return c.get("/api/orgs").json()[0]


def _add(c, org_id, email, role="member"):
    r = c.post(f"/api/orgs/{org_id}/members", json={"email": email, "role": role, "password": "password1"})
    assert r.status_code == 201, r.text


def test_deletes_account_and_everything_only_they_use(server, tmp_path):
    c = _signup(server, "solo@x.org", "Solo")
    lib = c.get("/api/libraries").json()[0]["id"]
    sid = c.post(f"/api/libraries/{lib}/songs", json={"title": "Amazing Grace", "lyrics": "[V1]\n Amazing"}).json()[
        "id"
    ]
    up = c.post(
        f"/api/libraries/{lib}/songs/{sid}/attachments",
        files={"file": ("grace.mp3", io.BytesIO(MP3), "application/octet-stream")},
    )
    assert up.status_code == 201, up.text
    assert (tmp_path / "files" / lib).is_dir()

    plan = c.get("/api/auth/me/deletion").json()
    assert plan["blockers"] == []
    assert plan["delete_orgs"][0]["libraries"] == ["Solo's library"]

    assert _delete(c).status_code == 204
    assert c.get("/api/info").json()["user"] is None
    assert (
        TestClient(server).post("/api/auth/login", json={"email": "solo@x.org", "password": "password1"}).status_code
        == 401
    )
    with _db(server) as db:
        assert db.scalar(select(User).where(User.email == "solo@x.org")) is None
        assert db.get(Library, lib) is None
        assert db.scalars(select(SongRow)).all() == []
        assert db.scalars(select(Organization)).all() == []
    assert not (tmp_path / "files" / lib).exists()


def test_wrong_password_deletes_nothing(server):
    c = _signup(server, "a@x.org")
    assert _delete(c, "not-my-password").status_code == 403
    assert c.get("/api/info").json()["user"]["email"] == "a@x.org"


def test_signs_out_every_device(server):
    phone = _signup(server, "a@x.org")
    laptop = _login(server, "a@x.org")
    assert _delete(phone).status_code == 204
    assert laptop.get("/api/info").json()["user"] is None
    assert laptop.get("/api/libraries").status_code == 401


def test_member_leaves_shared_org_and_its_songs_stay(server):
    owner = _signup(server, "owner@x.org", "Owner")
    org = _org(owner)
    lib = owner.get("/api/libraries").json()[0]["id"]
    owner.post(f"/api/libraries/{lib}/songs", json={"title": "Be Thou My Vision", "lyrics": "[V1]\n Be"})
    _add(owner, org["id"], "sam@x.org")
    sam = _login(server, "sam@x.org")

    plan = sam.get("/api/auth/me/deletion").json()
    assert plan["delete_orgs"] == [] and [o["name"] for o in plan["leave_orgs"]] == [org["name"]]
    assert _delete(sam).status_code == 204

    members = [m["email"] for m in owner.get(f"/api/orgs/{org['id']}/members").json()]
    assert members == ["owner@x.org"]
    assert [s["title"] for s in owner.get(f"/api/libraries/{lib}/songs").json()] == ["Be Thou My Vision"]
    # Past rosters keep the name: the person stays, without a login.
    with _db(server) as db:
        sam_person = db.scalar(select(Person).where(Person.org_id == org["id"], Person.name != "Owner"))
        assert sam_person is not None and sam_person.user_id is None


def test_only_owner_with_others_is_blocked(server):
    owner = _signup(server, "owner@x.org", "Owner")
    org = _org(owner)
    _add(owner, org["id"], "sam@x.org", "admin")

    plan = owner.get("/api/auth/me/deletion").json()
    assert len(plan["blockers"]) == 1 and org["name"] in plan["blockers"][0]
    r = _delete(owner)
    assert r.status_code == 409
    assert "only owner" in r.json()["detail"]
    assert owner.get("/api/info").json()["user"]["email"] == "owner@x.org"
    assert len(owner.get("/api/libraries").json()) == 1


def test_owner_can_go_once_someone_else_owns_it(server):
    owner = _signup(server, "owner@x.org", "Owner")
    org = _org(owner)
    _add(owner, org["id"], "sam@x.org", "owner")
    assert _delete(owner).status_code == 204
    sam = _login(server, "sam@x.org")
    assert [lib["name"] for lib in sam.get("/api/libraries").json()] == ["Owner's library"]


def test_their_own_org_goes_while_they_leave_a_shared_one(server):
    a = _signup(server, "a@x.org", "Alex")
    b = _signup(server, "b@x.org", "Blair")
    _add(a, _org(a)["id"], "b@x.org")
    plan = b.get("/api/auth/me/deletion").json()
    assert [o["name"] for o in plan["delete_orgs"]] == ["Blair's organization"]
    assert [o["name"] for o in plan["leave_orgs"]] == ["Alex's organization"]
    assert _delete(b).status_code == 204
    assert [lib["name"] for lib in a.get("/api/libraries").json()] == ["Alex's library"]
    with _db(server) as db:
        assert [o.name for o in db.scalars(select(Organization))] == ["Alex's organization"]


def test_last_site_admin_is_blocked(server):
    with _db(server) as db:
        create_user(db, "admin@x.org", "password1", "Admin", is_admin=True)
        db.commit()
    admin = _login(server, "admin@x.org")
    r = _delete(admin)
    assert r.status_code == 409 and "site admin" in r.json()["detail"]


def test_needs_login(server):
    assert _delete(TestClient(server)).status_code == 401
    assert TestClient(server).get("/api/auth/me/deletion").status_code == 401


def test_not_in_the_desktop_app(tmp_path):
    app = create_app(Settings(mode="local", data_dir=tmp_path))
    assert _delete(TestClient(app)).status_code == 400


def test_delete_account_function_for_other_callers(server, tmp_path):
    """The shared function (for an admin removing an account) follows the same rules."""
    _signup(server, "a@x.org")
    with _db(server) as db:
        user = db.scalar(select(User).where(User.email == "a@x.org"))
        lib_ids = accounts.delete_account(db, user.id)
        db.commit()
        assert len(lib_ids) == 1
        assert db.scalars(select(User)).all() == []
    accounts.remove_library_files(tmp_path / "files", lib_ids)
    with _db(server) as db, pytest.raises(accounts.AccountError):
        accounts.delete_account(db, "no-such-user")

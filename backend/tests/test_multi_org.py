"""One account in several organizations: making another, switching (listing by organization),
being added to another church, leaving, deleting one, and keeping organizations apart."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from redlark import mail, orgs
from redlark.app import create_app
from redlark.auth import create_user
from redlark.config import Settings
from redlark.db.models import Library, Organization, OrgMember, User

EMAIL = dict(public_url="https://redlark.example", mail_from="Redlark <no-reply@redlark.example>", smtp_host="smtp")


def _app(tmp_path, **kw):
    settings = dict(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True)
    settings.update(kw)
    return create_app(Settings(**settings))


@pytest.fixture
def server(tmp_path):
    return _app(tmp_path)


@pytest.fixture
def outbox(monkeypatch):
    box: list = []
    monkeypatch.setattr(mail, "outbox", box)
    return box


def _signup(app, email, library_name="Church"):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "library_name": library_name})
    assert r.status_code == 201, r.text
    return c


def _login(app, email, password="password1"):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def _account(app, email, org_name=None, admin=False):
    """An account made directly (works with email set up, where sign-up waits for a confirmation)."""
    with app.state.ctx.sessions() as db:
        user = create_user(db, email, "password1", email.split("@")[0].title(), is_admin=admin)
        if org_name:
            org = orgs.create_org(db, org_name, user)
            orgs.create_library(db, org.id, f"{org_name} songs", user)
        db.commit()
    return _login(app, email)


def _org(c, name):
    return next(o for o in c.get("/api/orgs").json() if o["name"] == name)


def test_make_another_org_and_list_each_ones_libraries(server):
    derek = _signup(server, "derek@x.org", "Church")
    home = derek.get("/api/orgs").json()[0]
    r = derek.post("/api/orgs", json={"name": "My songs"})
    assert r.status_code == 201, r.text
    mine = r.json()
    assert mine["role"] == "owner" and mine["member"] is True and mine["library_id"]
    assert mine["member_count"] == 1

    listed = derek.get("/api/orgs").json()
    assert {o["name"] for o in listed} == {home["name"], "My songs"}
    assert all(o["member"] for o in listed)
    # Every library they can open, and each organization's on its own.
    libs = derek.get("/api/libraries").json()
    assert {(lib["name"], lib["org_id"]) for lib in libs} == {("Church", home["id"]), ("My songs", mine["id"])}
    only = derek.get("/api/libraries", params={"org_id": mine["id"]}).json()
    assert [(lib["id"], lib["role"]) for lib in only] == [(mine["library_id"], "owner")]
    # The new organization has its own people and teams; the first one is unchanged.
    assert [p["email"] for p in derek.get(f"/api/orgs/{mine['id']}/people").json()] == ["derek@x.org"]
    assert derek.get(f"/api/orgs/{home['id']}/teams").json() == []
    # A new library can be put in either.
    r = derek.post("/api/libraries", json={"name": "Piano", "org_id": mine["id"]})
    assert r.json()["org_id"] == mine["id"]


def test_new_org_needs_a_name(server):
    derek = _signup(server, "derek@x.org")
    assert derek.post("/api/orgs", json={"name": "   "}).status_code == 400
    assert len(derek.get("/api/orgs").json()) == 1


def test_orgs_stay_apart(server):
    derek = _signup(server, "derek@x.org", "Grace")
    amy = _signup(server, "amy@x.org", "Hope")
    grace = derek.get("/api/orgs").json()[0]["id"]
    hope_lib = amy.get("/api/libraries").json()[0]
    # Naming someone else's organization lists nothing and opens nothing.
    assert derek.get("/api/libraries", params={"org_id": hope_lib["org_id"]}).json() == []
    assert derek.get(f"/api/orgs/{hope_lib['org_id']}/teams").status_code == 404
    assert derek.get(f"/api/libraries/{hope_lib['id']}/songs").status_code == 404
    assert derek.post(f"/api/orgs/{hope_lib['org_id']}/leave").status_code == 400
    r = derek.request("DELETE", f"/api/orgs/{hope_lib['org_id']}", json={"name": "Amy's organization"})
    assert r.status_code == 404
    assert [o["id"] for o in derek.get("/api/orgs").json()] == [grace]


def test_added_to_another_church_keeps_both(tmp_path, outbox):
    app = _app(tmp_path, **EMAIL)
    derek = _account(app, "derek@x.org", "Grace Church")
    amy = _account(app, "amy@x.org", "Hope Church")
    hope = _org(amy, "Hope Church")["id"]

    r = amy.post(f"/api/orgs/{hope}/members", json={"email": "derek@x.org", "role": "member"})
    assert r.status_code == 201 and r.json()["invited"] is False
    assert {o["name"]: o["role"] for o in derek.get("/api/orgs").json()} == {
        "Grace Church": "owner",
        "Hope Church": "member",
    }
    assert _org(amy, "Hope Church")["member_count"] == 2
    # He already has an account, so he's told he was added (and not sent an invite to set a password).
    assert [m["To"] for m in outbox] == ["derek@x.org"]
    assert "Amy added you to Hope Church" in outbox[0]["Subject"]
    assert "reset-password" not in outbox[0].get_content()
    # A role change isn't another "you were added".
    amy.post(f"/api/orgs/{hope}/members", json={"email": "derek@x.org", "role": "admin"})
    assert len(outbox) == 1
    # As an admin there he reaches Hope's library, and his own church is as it was.
    libs = {lib["name"]: lib["role"] for lib in derek.get("/api/libraries").json()}
    assert libs == {"Grace Church songs": "owner", "Hope Church songs": "owner"}


def test_added_to_a_library_tells_an_existing_account(tmp_path, outbox):
    app = _app(tmp_path, **EMAIL)
    _account(app, "derek@x.org", "Grace Church")
    amy = _account(app, "amy@x.org", "Hope Church")
    lib = amy.get("/api/libraries").json()[0]["id"]
    r = amy.post(f"/api/libraries/{lib}/members", json={"email": "derek@x.org", "role": "viewer"})
    assert r.status_code == 201
    assert [m["To"] for m in outbox] == ["derek@x.org"]
    assert "Hope Church songs library" in outbox[0]["Subject"]
    amy.post(f"/api/libraries/{lib}/members", json={"email": "derek@x.org", "role": "editor"})
    assert len(outbox) == 1


def test_no_added_email_without_email_set_up(server, outbox):
    derek = _signup(server, "derek@x.org")
    _signup(server, "amy@x.org")
    org = derek.get("/api/orgs").json()[0]["id"]
    assert derek.post(f"/api/orgs/{org}/members", json={"email": "amy@x.org"}).status_code == 201
    assert outbox == []


def test_leave_an_org(server):
    derek = _signup(server, "derek@x.org", "Grace")
    amy = _signup(server, "amy@x.org", "Hope")
    hope_org = amy.get("/api/orgs").json()[0]["id"]
    hope_lib = amy.get("/api/libraries").json()[0]["id"]
    amy.post(f"/api/orgs/{hope_org}/members", json={"email": "derek@x.org", "role": "member"})
    amy.post(f"/api/libraries/{hope_lib}/members", json={"email": "derek@x.org", "role": "editor"})
    assert len(derek.get("/api/libraries").json()) == 2

    # Amy is Hope's only owner, so she can't leave it to Derek.
    r = amy.post(f"/api/orgs/{hope_org}/leave")
    assert r.status_code == 400 and "only owner" in r.json()["detail"]
    # Derek can leave; he loses Hope's library and keeps his own.
    assert derek.post(f"/api/orgs/{hope_org}/leave").status_code == 204
    assert [lib["name"] for lib in derek.get("/api/libraries").json()] == ["Grace"]
    assert derek.get(f"/api/libraries/{hope_lib}/songs").status_code == 404
    assert [o["id"] for o in amy.get("/api/orgs").json()] == [hope_org]
    # He stays on Hope's people list as a name only, for past set rosters.
    people = amy.get(f"/api/orgs/{hope_org}/people").json()
    assert any(p["user_id"] is None for p in people)
    # Now Amy is the only member: leaving would leave it with nobody.
    r = amy.post(f"/api/orgs/{hope_org}/leave")
    assert r.status_code == 400 and "only member" in r.json()["detail"]


def test_delete_an_org(server, tmp_path):
    derek = _signup(server, "derek@x.org", "Grace")
    made = derek.post("/api/orgs", json={"name": "Side project"}).json()
    _signup(server, "amy@x.org", "Hope")
    derek.post(f"/api/orgs/{made['id']}/members", json={"email": "amy@x.org", "role": "admin"})
    amy = _login(server, "amy@x.org")
    # Only owners, and only with the name typed again.
    assert amy.request("DELETE", f"/api/orgs/{made['id']}", json={"name": "Side project"}).status_code == 403
    r = derek.request("DELETE", f"/api/orgs/{made['id']}", json={"name": "Side"})
    assert r.status_code == 400
    r = derek.request("DELETE", f"/api/orgs/{made['id']}", json={"name": " side PROJECT "})
    assert r.status_code == 204
    assert [o["name"] for o in derek.get("/api/orgs").json()] == ["derek's organization"]
    assert [lib["name"] for lib in derek.get("/api/libraries").json()] == ["Grace"]
    # Amy keeps her account and her own organization.
    assert [o["name"] for o in amy.get("/api/orgs").json()] == ["amy's organization"]
    with server.state.ctx.sessions() as db:
        assert db.get(Library, made["library_id"]) is None
        assert db.get(Organization, made["id"]) is None
        assert not db.scalars(select(OrgMember).where(OrgMember.org_id == made["id"])).all()
        assert db.scalar(select(User).where(User.email == "amy@x.org")) is not None


def test_site_admin_opens_no_other_organization(server):
    amy = _signup(server, "amy@x.org", "Hope")
    hope_org = amy.get("/api/orgs").json()[0]["id"]
    hope_lib = amy.get("/api/libraries").json()[0]["id"]
    root = _account(server, "root@x.org", "Root's church", admin=True)
    # Only their own organization is listed, as for anyone else...
    assert [(o["name"], o["member"]) for o in root.get("/api/orgs").json()] == [("Root's church", True)]
    assert [lib["name"] for lib in root.get("/api/libraries").json()] == ["Root's church songs"]
    # ...and being a site admin opens no one else's songs, sets, teams or people.
    assert root.get("/api/libraries", params={"org_id": hope_org}).json() == []
    assert root.get(f"/api/libraries/{hope_lib}/songs").status_code == 404
    assert root.get(f"/api/libraries/{hope_lib}/members").status_code == 404
    assert root.get(f"/api/orgs/{hope_org}/teams").status_code == 404
    assert root.get(f"/api/orgs/{hope_org}/people").status_code == 404
    assert root.patch(f"/api/orgs/{hope_org}", json={"name": "Mine now"}).status_code == 404
    assert root.request("DELETE", f"/api/orgs/{hope_org}", json={"name": "amy's organization"}).status_code == 404
    # The Admin page still lists the organization, for running accounts...
    assert any(o["id"] == hope_org for o in root.get("/api/admin/orgs").json())
    # ...but can't be used to add yourself to it.
    r = root.post(f"/api/admin/orgs/{hope_org}/members", json={"email": "root@x.org", "role": "owner"})
    assert r.status_code == 403
    assert root.get(f"/api/libraries/{hope_lib}/songs").status_code == 404
    # A library made without naming an organization goes in their own.
    assert root.post("/api/libraries", json={"name": "Choir"}).json()["org_name"] == "Root's church"
    # Someone at Hope can add them, and then they're in it like any member.
    amy.post(f"/api/orgs/{hope_org}/members", json={"email": "root@x.org", "role": "member"})
    assert {o["name"]: o["role"] for o in root.get("/api/orgs").json()}["amy's organization"] == "member"


def test_owner_hands_the_organization_over(server):
    derek = _signup(server, "derek@x.org", "Grace")
    org = derek.get("/api/orgs").json()[0]["id"]
    _signup(server, "amy@x.org", "Hope")
    _signup(server, "sam@x.org", "Other")
    amy_id = derek.post(f"/api/orgs/{org}/members", json={"email": "amy@x.org", "role": "member"}).json()["id"]
    amy = _login(server, "amy@x.org")
    # Only an owner can, and only to someone already in it.
    assert amy.post(f"/api/orgs/{org}/transfer", json={"user_id": amy_id}).status_code == 403
    with server.state.ctx.sessions() as db:
        sam_id = db.scalar(select(User.id).where(User.email == "sam@x.org"))
    r = derek.post(f"/api/orgs/{org}/transfer", json={"user_id": sam_id})
    assert r.status_code == 400 and "Add them" in r.json()["detail"]

    r = derek.post(f"/api/orgs/{org}/transfer", json={"user_id": amy_id})
    assert r.status_code == 200, r.text
    roles = {m["email"]: m["role"] for m in amy.get(f"/api/orgs/{org}/members").json()}
    assert roles == {"derek@x.org": "admin", "amy@x.org": "owner"}
    # Derek can now leave, and Amy runs it with its libraries.
    assert derek.post(f"/api/orgs/{org}/leave").status_code == 204
    assert [lib["name"] for lib in amy.get("/api/libraries", params={"org_id": org}).json()] == ["Grace"]


def test_site_admin_makes_a_new_owner_when_the_owner_is_gone(server):
    derek = _signup(server, "derek@x.org", "Grace")
    org = derek.get("/api/orgs").json()[0]["id"]
    _signup(server, "amy@x.org", "Hope")
    derek.post(f"/api/orgs/{org}/members", json={"email": "amy@x.org", "role": "member"})
    root = _account(server, "root@x.org", admin=True)
    r = root.post(f"/api/admin/orgs/{org}/members", json={"email": "amy@x.org", "role": "owner"})
    assert r.status_code == 201
    amy = _login(server, "amy@x.org")
    assert {o["id"]: o["role"] for o in amy.get("/api/orgs").json()}[org] == "owner"

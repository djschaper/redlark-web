"""Changing your own account details."""

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings


@pytest.fixture
def server(tmp_path):
    return create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))


def _signup(app, email, name=""):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "name": name})
    assert r.status_code == 201, r.text
    return c


def test_change_own_name(server):
    c = _signup(server, "derek@x.org", "D")
    r = c.patch("/api/auth/me", json={"name": "  Derek   Schaper "})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["name"] == "Derek Schaper"
    assert c.get("/api/info").json()["user"]["name"] == "Derek Schaper"
    # Other people see the new name too, for example in the organization's member list.
    org = c.get("/api/orgs").json()[0]
    names = [m["name"] for m in c.get(f"/api/orgs/{org['id']}/members").json()]
    assert "Derek Schaper" in names


def test_name_cannot_be_empty(server):
    c = _signup(server, "derek@x.org", "Derek")
    assert c.patch("/api/auth/me", json={"name": "   "}).status_code == 400
    assert c.get("/api/info").json()["user"]["name"] == "Derek"


def test_only_changes_your_own_account(server):
    a = _signup(server, "a@x.org", "Alex")
    b = _signup(server, "b@x.org", "Blair")
    assert a.patch("/api/auth/me", json={"name": "Alexandra"}).status_code == 200
    assert b.get("/api/info").json()["user"]["name"] == "Blair"


def test_needs_login(server):
    assert TestClient(server).patch("/api/auth/me", json={"name": "Someone"}).status_code == 401


def test_not_in_the_desktop_app(tmp_path):
    app = create_app(Settings(mode="local", data_dir=tmp_path))
    assert TestClient(app).patch("/api/auth/me", json={"name": "Someone"}).status_code == 400

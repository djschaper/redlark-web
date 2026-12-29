"""Account page: changing your password while signed in, and signing out other devices."""

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings


@pytest.fixture
def server(tmp_path):
    return create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))


def _signup(app, email="derek@x.org", password="password1"):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": password, "name": "Derek"})
    assert r.status_code == 201, r.text
    return c


def _login(app, email="derek@x.org", password="password1"):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def _change(c, current="password1", new="new-password"):
    return c.post("/api/auth/change-password", json={"current_password": current, "new_password": new})


def test_change_password_keeps_this_device_and_signs_out_others(server):
    here = _signup(server)
    phone = _login(server)
    laptop = _login(server)
    r = _change(here)
    assert r.status_code == 200, r.text
    assert r.json()["signed_out"] == 2
    # Still signed in here; the other devices are signed out.
    assert here.get("/api/info").json()["user"]["email"] == "derek@x.org"
    assert phone.get("/api/info").json()["user"] is None
    assert laptop.get("/api/info").json()["user"] is None
    # Only the new password works now.
    assert (
        TestClient(server).post("/api/auth/login", json={"email": "derek@x.org", "password": "password1"}).status_code
        == 401
    )
    _login(server, password="new-password")


def test_wrong_current_password(server):
    c = _signup(server)
    r = _change(c, current="not-my-password")
    assert r.status_code == 403
    assert "current password" in r.json()["detail"]
    # Nothing changed, and this device is still signed in.
    _login(server)
    assert c.get("/api/info").json()["user"] is not None


def test_new_password_rules(server):
    c = _signup(server)
    assert _change(c, new="short").status_code == 400
    assert _change(c, new="password1").status_code == 400
    _login(server)


def test_wrong_tries_are_limited_like_log_in(server):
    c = _signup(server)
    for _ in range(10):
        assert _change(c, current="guess-again").status_code == 403
    # The 11th try is refused even with the right password, and log-in shares the same count.
    r = _change(c)
    assert r.status_code == 429
    assert "Retry-After" in r.headers
    assert (
        TestClient(server).post("/api/auth/login", json={"email": "derek@x.org", "password": "password1"}).status_code
        == 429
    )


def test_delete_account_password_is_limited_too(server):
    c = _signup(server)
    for _ in range(10):
        assert c.request("DELETE", "/api/auth/me", json={"password": "guess"}).status_code == 403
    assert c.request("DELETE", "/api/auth/me", json={"password": "password1"}).status_code == 429


def test_sign_out_other_devices(server):
    here = _signup(server)
    phone = _login(server)
    assert here.get("/api/auth/sessions").json() == {"others": 1}
    r = here.post("/api/auth/sessions/sign-out-others")
    assert r.status_code == 200, r.text
    assert r.json() == {"signed_out": 1}
    assert phone.get("/api/info").json()["user"] is None
    assert here.get("/api/info").json()["user"] is not None
    assert here.get("/api/auth/sessions").json() == {"others": 0}


def test_desktop_token_counts_as_a_device(server):
    here = _signup(server)
    token = (
        TestClient(server)
        .post("/api/auth/login", json={"email": "derek@x.org", "password": "password1"})
        .json()["token"]
    )
    desktop = TestClient(server, headers={"Authorization": f"Bearer {token}"})
    assert desktop.get("/api/info").json()["user"] is not None
    # Changing the password from the desktop app's connection keeps that connection.
    r = desktop.post(
        "/api/auth/change-password", json={"current_password": "password1", "new_password": "new-password"}
    )
    assert r.status_code == 200, r.text
    assert desktop.get("/api/info").json()["user"] is not None
    assert here.get("/api/info").json()["user"] is None


def test_only_your_own_sessions(server):
    a = _signup(server, "a@x.org")
    b = _signup(server, "b@x.org")
    a.post("/api/auth/sessions/sign-out-others")
    _change(a, new="another-password")
    assert b.get("/api/info").json()["user"]["email"] == "b@x.org"


def test_needs_login(server):
    c = TestClient(server)
    assert _change(c).status_code == 401
    assert c.post("/api/auth/sessions/sign-out-others").status_code == 401
    assert c.get("/api/auth/sessions").status_code == 401


def test_not_in_the_desktop_app(tmp_path):
    app = create_app(Settings(mode="local", data_dir=tmp_path))
    assert _change(TestClient(app)).status_code == 400

"""Feedback sent from the app, and the site admins' list of it."""

from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import select

from redlark.app import create_app
from redlark.config import Settings
from redlark.db.models import User


@pytest.fixture
def server(tmp_path):
    return create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))


def _signup(app, email, name=""):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "name": name})
    assert r.status_code == 201, r.text
    return c


def _make_admin(app, email):
    with app.state.ctx.sessions() as db:
        db.scalar(select(User).where(User.email == email)).is_admin = True
        db.commit()


def _send(c, message="The capo picker closes when I scroll", **extra):
    body = {"kind": "bug", "message": message, "page": "/sets", "app_version": "2.0.0a1", **extra}
    return c.post("/api/feedback", json=body, headers={"user-agent": "TestBrowser/1.0"})


def test_send_and_admin_reads_it(server):
    user = _signup(server, "sam@x.org", "Sam")
    r = _send(user)
    assert r.status_code == 201, r.text
    sent = r.json()
    assert sent["kind"] == "bug" and sent["page"] == "/sets" and sent["app_version"] == "2.0.0a1"
    assert sent["user_agent"] == "TestBrowser/1.0"
    assert sent["resolved_at"] is None

    admin = _signup(server, "derek@x.org", "Derek")
    _make_admin(server, "derek@x.org")
    data = admin.get("/api/feedback").json()
    assert data["open"] == 1
    [item] = data["items"]
    assert item["message"] == "The capo picker closes when I scroll"
    assert item["user"] == {"id": item["user"]["id"], "name": "Sam", "email": "sam@x.org"}
    assert item["created_at"].endswith("+00:00")


def test_newest_first(server):
    user = _signup(server, "sam@x.org", "Sam")
    for text in ("first", "second", "third"):
        assert _send(user, text).status_code == 201
    _make_admin(server, "sam@x.org")
    assert [i["message"] for i in user.get("/api/feedback").json()["items"]] == ["third", "second", "first"]


def test_only_admins_read_or_resolve(server):
    user = _signup(server, "sam@x.org", "Sam")
    fb_id = _send(user).json()["id"]
    assert user.get("/api/feedback").status_code == 403
    assert user.patch(f"/api/feedback/{fb_id}", json={"resolved": True}).status_code == 403
    assert TestClient(server).get("/api/feedback").status_code == 401


def test_resolve_and_reopen(server):
    admin = _signup(server, "derek@x.org", "Derek")
    _make_admin(server, "derek@x.org")
    fb_id = _send(admin, "An idea", kind="idea").json()["id"]

    r = admin.patch(f"/api/feedback/{fb_id}", json={"resolved": True})
    assert r.status_code == 200 and r.json()["resolved_at"]
    assert admin.get("/api/feedback").json() == {"items": [], "open": 0}
    assert [i["id"] for i in admin.get("/api/feedback?status=resolved").json()["items"]] == [fb_id]
    assert len(admin.get("/api/feedback?status=all").json()["items"]) == 1

    assert admin.patch(f"/api/feedback/{fb_id}", json={"resolved": False}).json()["resolved_at"] is None
    assert admin.get("/api/feedback").json()["open"] == 1
    assert admin.patch("/api/feedback/9999", json={"resolved": True}).status_code == 404


def test_needs_login_and_a_message(server):
    assert _send(TestClient(server)).status_code == 401
    user = _signup(server, "sam@x.org")
    assert _send(user, "   ").status_code == 400
    assert _send(user, "x" * 5001).status_code == 422
    assert _send(user, "hello", kind="rant").status_code == 422


def test_limit_per_hour(server, monkeypatch):
    import redlark.api.feedback as api

    monkeypatch.setattr(api, "PER_HOUR", 3)
    user = _signup(server, "sam@x.org")
    for _ in range(3):
        assert _send(user).status_code == 201
    assert _send(user).status_code == 429
    # Someone else can still send.
    assert _send(_signup(server, "amy@x.org")).status_code == 201


def test_deleting_the_account_deletes_its_feedback(server):
    user = _signup(server, "sam@x.org")
    _send(user)
    with server.state.ctx.sessions() as db:
        db.delete(db.scalar(select(User).where(User.email == "sam@x.org")))
        db.commit()
    admin = _signup(server, "derek@x.org")
    _make_admin(server, "derek@x.org")
    assert admin.get("/api/feedback?status=all").json()["items"] == []


def test_not_in_the_desktop_app(tmp_path):
    app = create_app(Settings(mode="local", data_dir=tmp_path))
    assert TestClient(app).post("/api/feedback", json={"message": "hi"}).status_code == 400


def test_migration_adds_the_table(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from redlark.config import get_settings

    url = f"sqlite:///{tmp_path / 'm.db'}"
    monkeypatch.setenv("REDLARK_DATABASE_URL", url)
    get_settings.cache_clear()
    root = Path(__file__).resolve().parents[1] / "redlark" / "db"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    try:
        # One chain of migrations: two branches that each add one would leave two heads.
        assert len(ScriptDirectory.from_config(cfg).get_heads()) == 1
        command.upgrade(cfg, "head")
        cols = {c["name"] for c in sa.inspect(sa.create_engine(url)).get_columns("feedback")}
        assert {"user_id", "kind", "message", "page", "app_version", "user_agent", "resolved_at"} <= cols
        command.downgrade(cfg, "0005")
        assert "feedback" not in sa.inspect(sa.create_engine(url)).get_table_names()
    finally:
        get_settings.cache_clear()

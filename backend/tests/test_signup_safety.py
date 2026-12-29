"""Open sign-up safety: rate limits, email confirmation, password reset by email, storage caps."""

import io
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from redlark import mail
from redlark.app import create_app
from redlark.config import Settings
from redlark.db.models import EmailToken
from redlark.ratelimit import RateLimiter, TooManyRequests

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(256)) * 40  # about 10 KB

EMAIL = dict(public_url="https://redlark.example", mail_from="Redlark <no-reply@redlark.example>", smtp_host="smtp")


@pytest.fixture
def outbox(monkeypatch):
    box: list = []
    monkeypatch.setattr(mail, "outbox", box)
    return box


def _app(tmp_path, **kw):
    settings = dict(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True)
    settings.update(kw)
    return create_app(Settings(**settings))


def _link_token(msg) -> str:
    return re.search(r"token=([\w-]+)", msg.get_content()).group(1)


def _signup(c, email="new@x.org", password="password1"):
    return c.post("/api/auth/signup", json={"email": email, "password": password, "name": "New"})


# ---------------------------------------------------------------- without email (as before)


def test_without_email_signup_signs_in_right_away(tmp_path, outbox):
    c = TestClient(_app(tmp_path))
    assert c.get("/api/info").json()["email_enabled"] is False
    r = _signup(c)
    assert r.status_code == 201 and r.json()["user"]["email"] == "new@x.org"
    assert c.get("/api/info").json()["user"] is not None
    assert outbox == []
    assert c.post("/api/auth/forgot-password", json={"email": "new@x.org"}).status_code == 400


def test_email_needs_public_url_and_sender():
    assert not Settings(mode="server", smtp_host="smtp", mail_from="a@b.c").email_enabled
    assert not Settings(mode="server", smtp_host="smtp", public_url="https://x").email_enabled
    assert not Settings(mode="local", **EMAIL).email_enabled
    assert Settings(mode="server", **EMAIL).email_enabled
    assert Settings(mode="server", public_url="https://x", mail_from="a@b.c", mail_backend="console").email_enabled


# ---------------------------------------------------------------- confirming a new account


def test_signup_waits_for_email_confirmation(tmp_path, outbox):
    c = TestClient(_app(tmp_path, **EMAIL))
    r = _signup(c)
    assert r.status_code == 202 and r.json() == {"verify": True, "email": "new@x.org"}
    assert c.get("/api/info").json()["user"] is None
    assert len(outbox) == 1 and outbox[0]["To"] == "new@x.org"
    assert "https://redlark.example/verify-email?token=" in outbox[0].get_content()

    # Can't sign in until confirmed (403, so the page can offer to send the email again).
    login = c.post("/api/auth/login", json={"email": "new@x.org", "password": "password1"})
    assert login.status_code == 403
    # A wrong password still says only that.
    assert c.post("/api/auth/login", json={"email": "new@x.org", "password": "nope-nope"}).status_code == 401

    token = _link_token(outbox[0])
    r = c.post("/api/auth/verify-email", json={"token": token})
    assert r.status_code == 200 and r.json()["user"]["email"] == "new@x.org"
    assert c.get("/api/info").json()["user"]["email"] == "new@x.org"
    assert c.get("/api/libraries").json()  # the new library is there
    # The link works once.
    assert TestClient(c.app).post("/api/auth/verify-email", json={"token": token}).status_code == 400
    assert c.post("/api/auth/login", json={"email": "new@x.org", "password": "password1"}).status_code == 200


def test_resend_confirmation_replaces_the_old_link(tmp_path, outbox):
    c = TestClient(_app(tmp_path, **EMAIL))
    _signup(c)
    assert c.post("/api/auth/resend-verification", json={"email": "New@X.org"}).status_code == 202
    assert len(outbox) == 2
    old, new = _link_token(outbox[0]), _link_token(outbox[1])
    assert c.post("/api/auth/verify-email", json={"token": old}).status_code == 400
    assert c.post("/api/auth/verify-email", json={"token": new}).status_code == 200
    # Confirmed accounts and unknown emails get the same answer and no email.
    assert c.post("/api/auth/resend-verification", json={"email": "new@x.org"}).status_code == 202
    assert c.post("/api/auth/resend-verification", json={"email": "nobody@x.org"}).status_code == 202
    assert len(outbox) == 2


def test_signup_with_a_taken_email_gives_nothing_away(tmp_path, outbox):
    c = TestClient(_app(tmp_path, **EMAIL))
    _signup(c)
    r = _signup(TestClient(c.app), password="another-password")
    assert r.status_code == 202 and r.json() == {"verify": True, "email": "new@x.org"}
    assert len(outbox) == 2 and outbox[1]["Subject"] == "You already have a Redlark account"
    assert "/login?forgot=1" in outbox[1].get_content()


def test_expired_link_is_refused(tmp_path, outbox):
    app = _app(tmp_path, **EMAIL)
    c = TestClient(app)
    _signup(c)
    with app.state.ctx.sessions() as db:
        db.execute(sa.update(EmailToken).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
        db.commit()
    assert c.post("/api/auth/verify-email", json={"token": _link_token(outbox[0])}).status_code == 400


def test_owners_invite_new_people_by_email_without_choosing_their_password(tmp_path, outbox):
    app = _app(tmp_path, **EMAIL)
    owner = TestClient(app)
    _signup(owner, "owner@x.org")
    owner.post("/api/auth/verify-email", json={"token": _link_token(outbox[0])})
    outbox.clear()
    lib = owner.get("/api/libraries").json()[0]["id"]
    # A password the owner sends is ignored: they can't sign in as the person they added.
    r = owner.post(
        f"/api/libraries/{lib}/members", json={"email": "m@x.org", "password": "password2", "role": "viewer"}
    )
    assert r.status_code == 201, r.text
    assert r.json()["invited"] is True
    assert TestClient(app).post("/api/auth/login", json={"email": "m@x.org", "password": "password2"}).status_code == 401
    assert len(outbox) == 1 and outbox[0]["To"] == "m@x.org"
    assert "/reset-password?token=" in outbox[0].get_content() and "invite=1" in outbox[0].get_content()

    # The person picks their own password from the emailed link, and is in the library.
    m = TestClient(app)
    r = m.post("/api/auth/reset-password", json={"token": _link_token(outbox[0]), "password": "my-own-pass"})
    assert r.status_code == 200, r.text
    assert [x["id"] for x in m.get("/api/libraries").json()] == [lib]
    assert TestClient(app).post("/api/auth/login", json={"email": "m@x.org", "password": "my-own-pass"}).status_code == 200


def test_without_email_owners_still_give_a_starting_password(tmp_path, outbox):
    app = _app(tmp_path)
    owner = TestClient(app)
    _signup(owner, "owner@x.org")
    lib = owner.get("/api/libraries").json()[0]["id"]
    r = owner.post(f"/api/libraries/{lib}/members", json={"email": "m@x.org", "role": "viewer"})
    assert r.status_code == 400 and "starting password" in r.json()["detail"]
    r = owner.post(
        f"/api/libraries/{lib}/members", json={"email": "m@x.org", "password": "password2", "role": "viewer"}
    )
    assert r.status_code == 201 and r.json()["invited"] is False
    assert TestClient(app).post("/api/auth/login", json={"email": "m@x.org", "password": "password2"}).status_code == 200


# ---------------------------------------------------------------- forgot password


def test_reset_password_by_email(tmp_path, outbox):
    app = _app(tmp_path)  # sign up before email is set up: confirmed right away
    old = TestClient(app)
    _signup(old)
    app.state.ctx.settings = Settings(**{**app.state.ctx.settings.model_dump(), **EMAIL})
    assert old.get("/api/info").json()["email_enabled"] is True

    c = TestClient(app)
    assert c.post("/api/auth/forgot-password", json={"email": "NEW@x.org "}).status_code == 202
    assert c.post("/api/auth/forgot-password", json={"email": "nobody@x.org"}).status_code == 202
    assert len(outbox) == 1 and outbox[0]["Subject"] == "Reset your Redlark password"
    token = _link_token(outbox[0])
    assert "https://redlark.example/reset-password?token=" in outbox[0].get_content()

    assert c.post("/api/auth/reset-password", json={"token": token, "password": "short"}).status_code == 400
    r = c.post("/api/auth/reset-password", json={"token": token, "password": "a new password"})
    assert r.status_code == 200 and r.json()["user"]["email"] == "new@x.org"
    assert c.get("/api/info").json()["user"]["email"] == "new@x.org"
    # Single use; other devices are signed out; the old password stops working.
    assert c.post("/api/auth/reset-password", json={"token": token, "password": "third password"}).status_code == 400
    assert old.get("/api/info").json()["user"] is None
    fresh = TestClient(app)
    assert fresh.post("/api/auth/login", json={"email": "new@x.org", "password": "password1"}).status_code == 401
    assert fresh.post("/api/auth/login", json={"email": "new@x.org", "password": "a new password"}).status_code == 200


def test_only_the_newest_reset_link_works(tmp_path, outbox):
    c = TestClient(_app(tmp_path))
    _signup(c)
    c.app.state.ctx.settings = Settings(**{**c.app.state.ctx.settings.model_dump(), **EMAIL})
    c.post("/api/auth/forgot-password", json={"email": "new@x.org"})
    c.post("/api/auth/forgot-password", json={"email": "new@x.org"})
    first, second = _link_token(outbox[0]), _link_token(outbox[1])
    assert c.post("/api/auth/reset-password", json={"token": first, "password": "a new password"}).status_code == 400
    assert c.post("/api/auth/reset-password", json={"token": second, "password": "a new password"}).status_code == 200


def test_reset_confirms_an_unconfirmed_account(tmp_path, outbox):
    c = TestClient(_app(tmp_path, **EMAIL))
    _signup(c)
    c.post("/api/auth/forgot-password", json={"email": "new@x.org"})
    token = _link_token(outbox[1])
    assert c.post("/api/auth/reset-password", json={"token": token, "password": "a new password"}).status_code == 200
    fresh = TestClient(c.app)
    assert fresh.post("/api/auth/login", json={"email": "new@x.org", "password": "a new password"}).status_code == 200


def test_tokens_are_stored_hashed(tmp_path, outbox):
    app = _app(tmp_path, **EMAIL)
    _signup(TestClient(app))
    token = _link_token(outbox[0])
    with app.state.ctx.sessions() as db:
        stored = db.scalars(sa.select(EmailToken.token_hash)).all()
    assert stored and token not in stored


# ---------------------------------------------------------------- rate limits


def test_limiter_counts_a_sliding_window():
    now = [0.0]
    lim = RateLimiter(clock=lambda: now[0])
    for _ in range(3):
        lim.hit("k", 3, 60)
    with pytest.raises(TooManyRequests) as exc:
        lim.hit("k", 3, 60)
    assert exc.value.status_code == 429 and exc.value.headers["Retry-After"] == "60"
    now[0] = 61
    lim.hit("k", 3, 60)
    assert RateLimiter(enabled=False).hit("k", 0, 60) is None


def test_failed_logins_are_limited_per_email(tmp_path):
    c = TestClient(_app(tmp_path))
    _signup(c)
    for _ in range(10):
        assert c.post("/api/auth/login", json={"email": "new@x.org", "password": "wrong-pass"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "new@x.org", "password": "password1"})
    assert r.status_code == 429 and "Retry-After" in r.headers and "Too many tries" in r.json()["detail"]
    # Another account from the same address isn't held up by that.
    _signup(TestClient(c.app), "other@x.org")
    assert c.post("/api/auth/login", json={"email": "other@x.org", "password": "password1"}).status_code == 200


def test_successful_logins_are_not_limited(tmp_path):
    c = TestClient(_app(tmp_path))
    _signup(c)
    for _ in range(15):
        assert c.post("/api/auth/login", json={"email": "new@x.org", "password": "password1"}).status_code == 200


def test_signups_are_limited_per_address(tmp_path):
    c = TestClient(_app(tmp_path, signup_limit_per_hour=3))
    for i in range(3):
        assert _signup(c, f"u{i}@x.org").status_code == 201
    assert _signup(c, "u3@x.org").status_code == 429


def test_limits_use_the_forwarded_address(tmp_path):
    # uvicorn's --proxy-headers puts Caddy's X-Forwarded-For into request.client; TestClient sets it directly.
    app = _app(tmp_path, signup_limit_per_hour=1)
    a = TestClient(app, client=("203.0.113.1", 5000))
    b = TestClient(app, client=("203.0.113.2", 5000))
    assert _signup(a, "a@x.org").status_code == 201
    assert _signup(a, "a2@x.org").status_code == 429
    assert _signup(b, "b@x.org").status_code == 201


def test_password_reset_emails_are_limited(tmp_path, outbox):
    c = TestClient(_app(tmp_path))
    _signup(c)
    c.app.state.ctx.settings = Settings(**{**c.app.state.ctx.settings.model_dump(), **EMAIL})
    codes = [c.post("/api/auth/forgot-password", json={"email": "new@x.org"}).status_code for _ in range(6)]
    assert codes == [202] * 5 + [429]
    assert len(outbox) == 5


def test_rate_limits_can_be_turned_off(tmp_path):
    c = TestClient(_app(tmp_path, rate_limits=False, signup_limit_per_hour=1))
    assert _signup(c, "a@x.org").status_code == 201
    assert _signup(c, "b@x.org").status_code == 201


# ---------------------------------------------------------------- storage cap per organization


def _uploader(tmp_path, **kw):
    app = _app(tmp_path, attachments_dir=tmp_path / "files", **kw)
    c = TestClient(app)
    _signup(c, "a@x.org")
    lib = c.get("/api/libraries").json()[0]["id"]
    sid = c.post(f"/api/libraries/{lib}/songs", json={"title": "Song", "lyrics": "[V1]\n la"}).json()["id"]
    return app, c, lib, sid


def _upload(c, lib, sid, name):
    files = {"file": (name, io.BytesIO(MP3), "application/octet-stream")}
    return c.post(f"/api/libraries/{lib}/songs/{sid}/attachments", files=files)


def test_org_storage_cap(tmp_path):
    app, c, lib, sid = _uploader(tmp_path)
    org = c.get("/api/orgs").json()[0]
    assert org["storage_used_bytes"] == 0 and org["storage_limit_bytes"] == 2048 * 1024 * 1024
    assert _upload(c, lib, sid, "a.mp3").status_code == 201
    used = c.get("/api/orgs").json()[0]["storage_used_bytes"]
    assert used == len(MP3)

    # 0 means no cap for this organization.
    from redlark.db.models import Organization

    with app.state.ctx.sessions() as db:
        db.execute(sa.update(Organization).values(storage_limit_mb=0))
        db.commit()
    assert c.get("/api/orgs").json()[0]["storage_limit_bytes"] is None  # 0 = no cap
    assert _upload(c, lib, sid, "b.mp3").status_code == 201


def test_org_storage_cap_blocks_uploads_over_it(tmp_path, monkeypatch):
    app, c, lib, sid = _uploader(tmp_path)
    # A cap of exactly one file's size, in bytes, by shrinking a MB for this test.
    monkeypatch.setattr("redlark.context.storage_limit_bytes", lambda org, default_mb: len(MP3))
    assert _upload(c, lib, sid, "a.mp3").status_code == 201
    r = _upload(c, lib, sid, "b.mp3")
    assert r.status_code == 507 and "Your organization has used" in r.json()["detail"]
    # Deleting a file makes room again.
    files = c.get(f"/api/libraries/{lib}/songs/{sid}/attachments").json()
    assert len(files) == 1
    c.delete(f"/api/libraries/{lib}/attachments/{files[0]['id']}")
    assert _upload(c, lib, sid, "b.mp3").status_code == 201


def test_cap_counts_every_library_in_the_org(tmp_path, monkeypatch):
    app, c, lib, sid = _uploader(tmp_path)
    monkeypatch.setattr("redlark.context.storage_limit_bytes", lambda org, default_mb: len(MP3) * 2 - 1)
    org_id = c.get("/api/orgs").json()[0]["id"]
    lib2_id = c.post("/api/libraries", json={"name": "Youth", "org_id": org_id}).json()["id"]
    sid2 = c.post(f"/api/libraries/{lib2_id}/songs", json={"title": "Two", "lyrics": "[V1]\n la"}).json()["id"]
    assert _upload(c, lib, sid, "a.mp3").status_code == 201
    assert _upload(c, lib2_id, sid2, "b.mp3").status_code == 507


def test_set_org_storage_command(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from redlark.cli import app as cli
    from redlark.config import get_settings

    app, c, lib, sid = _uploader(tmp_path)
    monkeypatch.setenv("REDLARK_DATABASE_URL", f"sqlite:///{tmp_path / 's.db'}")
    get_settings.cache_clear()
    try:
        org = c.get("/api/orgs").json()[0]
        out = CliRunner().invoke(cli, ["set-org-storage", org["name"], "5000"])
        assert out.exit_code == 0, out.output
        assert c.get("/api/orgs").json()[0]["storage_limit_bytes"] == 5000 * 1024 * 1024
        assert CliRunner().invoke(cli, ["set-org-storage", org["id"], "default"]).exit_code == 0
        assert c.get("/api/orgs").json()[0]["storage_limit_bytes"] == 2048 * 1024 * 1024
        assert CliRunner().invoke(cli, ["set-org-storage", "nope", "1"]).exit_code != 0
    finally:
        get_settings.cache_clear()


# ---------------------------------------------------------------- migration


def test_migration_marks_existing_accounts_confirmed(tmp_path, monkeypatch):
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
        command.upgrade(cfg, "0007")
        eng = sa.create_engine(url)
        with eng.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, email, name, password_hash, is_admin, created_at) "
                    "VALUES ('u1', 'd@x.org', 'D', 'x', 0, :t)"
                ),
                {"t": datetime.now(UTC)},
            )
        command.upgrade(cfg, "head")
        with eng.connect() as conn:
            assert conn.execute(sa.text("SELECT email_verified_at FROM users")).scalar() is not None
            assert "email_tokens" in sa.inspect(conn).get_table_names()
        eng.dispose()
        command.downgrade(cfg, "0007")
        command.upgrade(cfg, "head")
    finally:
        get_settings.cache_clear()


def test_smtp_sending_uses_starttls_and_login(monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            calls.append(("quit",))

        def starttls(self, context):
            calls.append(("starttls",))

        def login(self, user, password):
            calls.append(("login", user, password))

        def send_message(self, msg):
            calls.append(("send", msg["To"], msg["Subject"]))

    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    s = Settings(mode="server", smtp_username="AKIA", smtp_password="secret", **EMAIL)
    mail.send(s, "pat@x.org", "Hello", "Body")
    assert calls == [
        ("connect", "smtp", 587),
        ("starttls",),
        ("login", "AKIA", "secret"),
        ("send", "pat@x.org", "Hello"),
        ("quit",),
    ]


def test_smtp_failure_is_logged_not_raised(monkeypatch, caplog):
    def broken(*a, **kw):
        raise OSError("connection refused")

    monkeypatch.setattr(mail.smtplib, "SMTP", broken)
    mail.send(Settings(mode="server", **EMAIL), "pat@x.org", "Hello", "Body")
    assert "Couldn't send email" in caplog.text

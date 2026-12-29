"""Fixes from the December 2026 security review."""

import csv
import hashlib
import io
import json
import logging
import zipfile

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from redlark import mail
from redlark.app import create_app
from redlark.config import Settings
from redlark.core.model import Song
from redlark.render.payload import youtube_url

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


def _signup(c, email="a@x.org", password="password1"):
    return c.post("/api/auth/signup", json={"email": email, "password": password, "name": "A"})


# ---------------------------------------------------------------- sign-up email addresses


@pytest.mark.parametrize("email", ["a@x.org, b@y.org", "a@x.org,b@y.org", "A <a@x.org>", "a@x.org b@y.org", "nope"])
def test_signup_takes_one_plain_address(tmp_path, outbox, email):
    c = TestClient(_app(tmp_path, **EMAIL))
    r = _signup(c, email)
    assert r.status_code == 400 and "email address" in r.json()["detail"]
    assert outbox == []


def test_long_fields_are_refused(tmp_path):
    c = TestClient(_app(tmp_path))
    r = c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1", "name": "n" * 5000})
    assert r.status_code == 422
    assert c.post("/api/auth/login", json={"email": "a@x.org", "password": "p" * 5000}).status_code == 422


def test_mail_never_goes_to_more_than_one_address():
    s = Settings(mode="server", **EMAIL)
    with pytest.raises(ValueError):
        mail.build(s, "a@x.org, b@y.org", "Hi", "Body")
    assert mail.build(s, "o'brien@x.org", "Hi", "Body")["To"] == "o'brien@x.org"


# ---------------------------------------------------------------- sign-in limits


def test_wrong_passwords_from_one_network_dont_lock_out_another(tmp_path):
    app = _app(tmp_path)
    _signup(TestClient(app))
    guesser = TestClient(app, client=("203.0.113.9", 50000))
    for _ in range(10):
        assert guesser.post("/api/auth/login", json={"email": "a@x.org", "password": "wrong-pass"}).status_code == 401
    assert guesser.post("/api/auth/login", json={"email": "a@x.org", "password": "password1"}).status_code == 429
    phone = TestClient(app, client=("198.51.100.4", 50000))
    assert phone.post("/api/auth/login", json={"email": "a@x.org", "password": "password1"}).status_code == 200


def test_a_right_password_doesnt_count_as_a_try(tmp_path):
    c = TestClient(_app(tmp_path))
    _signup(c)
    for _ in range(15):
        assert c.post("/api/auth/login", json={"email": "a@x.org", "password": "password1"}).status_code == 200


# ---------------------------------------------------------------- sessions


def test_sessions_are_stored_by_hash(tmp_path):
    app = _app(tmp_path)
    c = TestClient(app)
    token = _signup(c).json()["token"]
    with app.state.ctx.sessions() as db:
        stored = db.execute(sa.text("SELECT token FROM user_sessions")).scalars().all()
    assert stored == [hashlib.sha256(token.encode()).hexdigest()]
    # The cookie still works, and so does the token as a bearer (desktop app).
    assert c.get("/api/info").json()["user"]["email"] == "a@x.org"
    bearer = TestClient(app).get("/api/info", headers={"Authorization": f"Bearer {token}"})
    assert bearer.json()["user"]["email"] == "a@x.org"
    # The stored hash itself doesn't sign anyone in.
    assert TestClient(app).get("/api/info", headers={"Authorization": f"Bearer {stored[0]}"}).json()["user"] is None


def test_migration_hashes_existing_sessions(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config

    from redlark.config import get_settings

    url = f"sqlite:///{tmp_path / 'live.db'}"
    monkeypatch.setenv("REDLARK_DATABASE_URL", url)
    get_settings.cache_clear()
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "redlark" / "db"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    try:
        command.upgrade(cfg, "0010")
        eng = sa.create_engine(url)
        with eng.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, email, name, password_hash, is_admin, created_at) "
                    "VALUES ('u1', 'a@x.org', 'A', 'x', 0, '2026-12-01')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO user_sessions (token, user_id, created_at, expires_at) "
                    "VALUES ('plain-token-43-characters-long-abcdefghijk', 'u1', '2026-12-01', '2027-12-01')"
                )
            )
        command.upgrade(cfg, "head")
        with eng.connect() as conn:
            stored = conn.execute(sa.text("SELECT token FROM user_sessions")).scalars().all()
        eng.dispose()
    finally:
        get_settings.cache_clear()
    assert stored == [hashlib.sha256(b"plain-token-43-characters-long-abcdefghijk").hexdigest()]


# ---------------------------------------------------------------- links in songs


def test_youtube_link_must_be_a_web_address():
    assert youtube_url(Song(title="A", link_youtube="https://youtu.be/x")) == "https://youtu.be/x"
    for bad in ("javascript:alert(1)", "data:text/html,x", 'https://x.org/" onclick="x'):
        url = youtube_url(Song(title="Amazing Grace", link_youtube=bad))
        assert url.startswith("https://www.youtube.com/results?search_query=")


# ---------------------------------------------------------------- imports


def _server_lib(tmp_path):
    app = _app(tmp_path)
    owner = TestClient(app)
    _signup(owner)
    lib = owner.get("/api/libraries").json()[0]["id"]
    return app, owner, lib


def test_viewers_cant_import(tmp_path):
    app, owner, lib = _server_lib(tmp_path)
    owner.post(f"/api/libraries/{lib}/members", json={"email": "v@x.org", "password": "password2", "role": "viewer"})
    viewer = TestClient(app)
    viewer.post("/api/auth/login", json={"email": "v@x.org", "password": "password2"})
    files = {"files": ("a.cho", b"{title: A}\n[G]Hello")}
    r = viewer.post(f"/api/libraries/{lib}/import", files=files, data={"commit": "false"})
    assert r.status_code == 403
    assert owner.post(f"/api/libraries/{lib}/import", files=files, data={"commit": "false"}).status_code == 200


def test_zip_with_too_many_files_is_refused(tmp_path, monkeypatch):
    from redlark import exchange

    monkeypatch.setattr(exchange, "ZIP_MAX_FILES", 3)
    _, owner, lib = _server_lib(tmp_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(5):
            zf.writestr(f"s{i}.cho", f"{{title: S{i}}}\n[G]Hi")
    r = owner.post(
        f"/api/libraries/{lib}/import", files={"files": ("songs.zip", buf.getvalue())}, data={"commit": "false"}
    )
    assert r.status_code == 413 and "smaller parts" in r.json()["detail"]


def test_parse_song_needs_sign_in(tmp_path):
    app, owner, _ = _server_lib(tmp_path)
    files = {"file": ("a.cho", b"{title: A}\n[G]Hello")}
    assert TestClient(app).post("/api/parse-song", files=files).status_code == 401
    assert owner.post("/api/parse-song", files=files).json()["title"] == "A"


# ---------------------------------------------------------------- headers and other sites


def test_security_headers(tmp_path):
    c = TestClient(_app(tmp_path, cookie_secure=True))
    r = c.get("/api/info")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "SAMEORIGIN"
    assert "frame-ancestors 'self'" in r.headers["content-security-policy"]
    assert r.headers["referrer-policy"] == "same-origin"
    assert r.headers["strict-transport-security"].startswith("max-age=")
    assert "strict-transport-security" not in TestClient(_app(tmp_path)).get("/api/info").headers


def test_writes_from_other_sites_are_refused(tmp_path):
    c = TestClient(_app(tmp_path))
    body = {"email": "a@x.org", "password": "password1", "name": "A"}
    r = c.post("/api/auth/signup", json=body, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert c.post("/api/auth/signup", json=body, headers={"Origin": "http://testserver"}).status_code == 201
    # Reading is fine from anywhere (the browser keeps the answer from another site's page).
    assert c.get("/api/info", headers={"Origin": "https://evil.example"}).status_code == 200


def test_desktop_server_answers_only_at_its_own_address(tmp_path):
    app = create_app(Settings(mode="local", data_dir=tmp_path))
    assert TestClient(app).get("/api/info").status_code == 200
    assert TestClient(app, base_url="http://127.0.0.1:8123").get("/api/info").status_code == 200
    assert TestClient(app, base_url="http://evil.example:8123").get("/api/info").status_code == 400
    extra = create_app(Settings(mode="local", data_dir=tmp_path, local_allowed_hosts="music-pc"))
    assert TestClient(extra, base_url="http://music-pc:8000").get("/api/info").status_code == 200


def test_emailed_link_tokens_stay_out_of_the_access_log():
    from redlark.security import _TokenFilter

    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4", "GET", "/reset-password?token=abc123&invite=1", "1.1", 200), None,
    )
    _TokenFilter().filter(record)
    assert "abc123" not in record.getMessage() and "token=hidden&invite=1" in record.getMessage()


# ---------------------------------------------------------------- exports


def test_csv_cells_cant_be_formulas():
    from redlark.core.usage_report import _cell

    assert _cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert _cell("+1") == "'+1" and _cell("@SUM(A1)") == "'@SUM(A1)"
    assert _cell("Amazing Grace") == "Amazing Grace" and _cell("") == ""
    rows = list(csv.reader(io.StringIO(_cell("-2+3"))))
    assert rows == [["'-2+3"]]


def test_html_export_data_has_no_raw_angle_brackets(monkeypatch):
    from redlark.render import html_export

    monkeypatch.setattr(html_export, "viewer_template", lambda: f"<title>Redlark</title>{html_export.DATA_MARKER}")
    tricky = "<!--<script> & </script>"
    doc = html_export.build_document([{"title": tricky, "lyrics": tricky}], title="Set")
    blob = doc.split('<script id="redlark-data" type="application/json">', 1)[1].rsplit("</script>", 1)[0]
    assert "<" not in blob and ">" not in blob
    assert json.loads(blob)["songs"][0]["title"] == tricky

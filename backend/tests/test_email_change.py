"""Account page: changing your sign-in email, confirmed by a link sent to the new address."""

import re
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from redlark import mail
from redlark.app import create_app
from redlark.config import Settings
from redlark.db.models import EmailToken
from redlark.db.session import create_all, make_engine

EMAIL = dict(public_url="https://redlark.example", mail_from="Redlark <no-reply@redlark.example>", smtp_host="smtp")
PASSWORD = "password1"


@pytest.fixture
def outbox(monkeypatch):
    box: list = []
    monkeypatch.setattr(mail, "outbox", box)
    return box


@pytest.fixture
def db_url(tmp_path):
    return f"sqlite:///{tmp_path / 's.db'}"


@pytest.fixture
def server(db_url):
    return create_app(Settings(mode="server", database_url=db_url, allow_signup=True, **EMAIL))


def _token(msg) -> str:
    return re.search(r"token=([\w-]+)", msg.get_content()).group(1)


def _account(app, outbox, email="derek@x.org", name="Derek") -> TestClient:
    """A confirmed, signed-in account."""
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": PASSWORD, "name": name})
    assert r.status_code == 202, r.text
    r = c.post("/api/auth/verify-email", json={"token": _token(outbox.pop())})
    assert r.status_code == 200, r.text
    return c


def _ask(c, new_email="new@x.org", password=PASSWORD):
    return c.post("/api/auth/email-change", json={"current_password": password, "new_email": new_email})


def _login(app, email, password=PASSWORD):
    return TestClient(app).post("/api/auth/login", json={"email": email, "password": password})


def test_change_waits_for_the_link_then_switches(server, outbox):
    c = _account(server, outbox)
    phone = TestClient(server)
    assert phone.post("/api/auth/login", json={"email": "derek@x.org", "password": PASSWORD}).status_code == 200

    r = _ask(c, "  New@X.org ")
    assert r.status_code == 202, r.text
    assert r.json()["pending"]["email"] == "new@x.org"
    # A link to the new address, and a notice to the current one.
    to = {m["To"]: m for m in outbox}
    assert set(to) == {"new@x.org", "derek@x.org"}
    assert "confirm-email?token=" in to["new@x.org"].get_content()
    assert "derek@x.org" in to["new@x.org"].get_content()
    assert "token=" not in to["derek@x.org"].get_content()
    assert "new@x.org" in to["derek@x.org"].get_content()

    # Nothing changes until the link is opened.
    assert c.get("/api/info").json()["user"]["email"] == "derek@x.org"
    assert c.get("/api/auth/email-change").json()["pending"]["email"] == "new@x.org"
    assert _login(server, "derek@x.org").status_code == 200
    assert _login(server, "new@x.org").status_code == 401

    outbox.clear()
    link = TestClient(server)  # opened on another browser, not signed in
    r = link.post("/api/auth/confirm-email-change", json={"token": _token(to["new@x.org"])})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "new@x.org"
    assert r.json()["old_email"] == "derek@x.org"
    # The link signs that browser in; the devices already signed in stay signed in, with the new email.
    assert link.get("/api/info").json()["user"]["email"] == "new@x.org"
    assert c.get("/api/info").json()["user"]["email"] == "new@x.org"
    assert phone.get("/api/info").json()["user"]["email"] == "new@x.org"
    assert c.get("/api/auth/email-change").json()["pending"] is None
    # The old address hears that it changed.
    assert [m["To"] for m in outbox] == ["derek@x.org"]
    assert "new@x.org" in outbox[0].get_content()

    assert _login(server, "new@x.org").status_code == 200
    assert _login(server, "derek@x.org").status_code == 401
    # Password reset now goes to the new address.
    outbox.clear()
    TestClient(server).post("/api/auth/forgot-password", json={"email": "new@x.org"})
    assert [m["To"] for m in outbox] == ["new@x.org"]


def test_link_works_once(server, outbox):
    c = _account(server, outbox)
    _ask(c)
    token = _token(next(m for m in outbox if m["To"] == "new@x.org"))
    assert c.post("/api/auth/confirm-email-change", json={"token": token}).status_code == 200
    r = c.post("/api/auth/confirm-email-change", json={"token": token})
    assert r.status_code == 400
    assert "expired or was already used" in r.json()["detail"]


def test_wrong_password_sends_nothing(server, outbox):
    c = _account(server, outbox)
    r = _ask(c, password="not-my-password")
    assert r.status_code == 403
    assert "current password" in r.json()["detail"]
    assert outbox == []
    assert c.get("/api/auth/email-change").json()["pending"] is None


def test_wrong_passwords_are_limited_like_log_in(server, outbox):
    c = _account(server, outbox)
    for _ in range(10):
        assert _ask(c, password="guess-again").status_code == 403
    assert _ask(c).status_code == 429
    assert outbox == []


def test_address_already_in_use(server, outbox):
    c = _account(server, outbox)
    _account(server, outbox, email="taken@x.org", name="Sam")
    r = _ask(c, "Taken@x.org")
    assert r.status_code == 409
    assert "already has a Redlark account" in r.json()["detail"]
    assert outbox == []
    # Without the right password it says nothing about the address.
    assert _ask(c, "taken@x.org", password="wrong-password").status_code == 403


def test_address_taken_before_the_link_is_opened(server, outbox):
    c = _account(server, outbox)
    _ask(c, "later@x.org")
    token = _token(next(m for m in outbox if m["To"] == "later@x.org"))
    outbox.clear()
    _account(server, outbox, email="later@x.org", name="Sam")
    r = TestClient(server).post("/api/auth/confirm-email-change", json={"token": token})
    assert r.status_code == 409
    assert "didn't change" in r.json()["detail"]
    assert c.get("/api/info").json()["user"]["email"] == "derek@x.org"


@pytest.mark.parametrize(
    ("new_email", "message"),
    [("not-an-email", "doesn't look like"), ("a b@x.org", "doesn't look like"), ("Derek@X.org", "already your")],
)
def test_bad_addresses(server, outbox, new_email, message):
    c = _account(server, outbox)
    r = _ask(c, new_email)
    assert r.status_code == 400
    assert message in r.json()["detail"]
    assert outbox == []


def test_asking_again_replaces_the_first_link(server, outbox):
    c = _account(server, outbox)
    _ask(c, "first@x.org")
    first = _token(next(m for m in outbox if m["To"] == "first@x.org"))
    _ask(c, "second@x.org")
    second = _token(next(m for m in outbox if m["To"] == "second@x.org"))
    assert c.get("/api/auth/email-change").json()["pending"]["email"] == "second@x.org"
    assert c.post("/api/auth/confirm-email-change", json={"token": first}).status_code == 400
    assert c.post("/api/auth/confirm-email-change", json={"token": second}).json()["user"]["email"] == "second@x.org"


def test_cancel(server, outbox):
    c = _account(server, outbox)
    _ask(c)
    token = _token(next(m for m in outbox if m["To"] == "new@x.org"))
    assert c.delete("/api/auth/email-change").status_code == 204
    assert c.get("/api/auth/email-change").json()["pending"] is None
    assert c.post("/api/auth/confirm-email-change", json={"token": token}).status_code == 400
    assert c.get("/api/info").json()["user"]["email"] == "derek@x.org"


def test_new_password_cancels_a_waiting_change(server, outbox):
    """If someone else asked for the change, the notice says to change the password, which stops it."""
    c = _account(server, outbox)
    _ask(c)
    token = _token(next(m for m in outbox if m["To"] == "new@x.org"))
    r = c.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "another-one"})
    assert r.status_code == 200
    assert c.post("/api/auth/confirm-email-change", json={"token": token}).status_code == 400
    assert c.get("/api/info").json()["user"]["email"] == "derek@x.org"


def test_expired_link(server, outbox, db_url):
    c = _account(server, outbox)
    _ask(c)
    token = _token(next(m for m in outbox if m["To"] == "new@x.org"))
    engine = make_engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            sa.update(EmailToken)
            .where(EmailToken.purpose == "email_change")
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    engine.dispose()
    assert c.get("/api/auth/email-change").json()["pending"] is None
    assert c.post("/api/auth/confirm-email-change", json={"token": token}).status_code == 400


def test_links_for_other_purposes_dont_change_the_email(server, outbox):
    c = _account(server, outbox)
    outbox.clear()
    c.post("/api/auth/forgot-password", json={"email": "derek@x.org"})
    reset = _token(outbox.pop())
    assert c.post("/api/auth/confirm-email-change", json={"token": reset}).status_code == 400


def test_needs_email_set_up(db_url, outbox):
    app = create_app(Settings(mode="server", database_url=db_url, allow_signup=True))
    c = TestClient(app)
    c.post("/api/auth/signup", json={"email": "derek@x.org", "password": PASSWORD, "name": "Derek"})
    r = _ask(c)
    assert r.status_code == 400
    assert "Email isn't set up" in r.json()["detail"]
    assert c.get("/api/auth/email-change").json()["pending"] is None


def test_signed_out_cant_ask(server):
    c = TestClient(server)
    assert _ask(c).status_code == 401
    assert c.get("/api/auth/email-change").status_code == 401


def test_set_email_command(db_url, outbox, monkeypatch, server):
    from redlark.cli import app as cli

    _account(server, outbox)
    _account(server, outbox, email="taken@x.org", name="Sam")
    monkeypatch.setenv("REDLARK_DATABASE_URL", db_url)
    runner = CliRunner()
    r = runner.invoke(cli, ["set-email", "derek@x.org", "taken@x.org"])
    assert r.exit_code != 0
    r = runner.invoke(cli, ["set-email", "Derek@x.org", "Back@x.org"])
    assert r.exit_code == 0, r.output
    assert _login(server, "back@x.org").status_code == 200


def test_older_sqlite_database_gets_the_column(tmp_path):
    """A database made by an older create_all, without email_tokens.new_email, gets it added."""
    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    create_all(engine)
    with engine.begin() as conn:
        conn.execute(sa.text("ALTER TABLE email_tokens DROP COLUMN new_email"))
    assert "new_email" not in {c["name"] for c in sa.inspect(engine).get_columns("email_tokens")}
    create_all(engine)
    assert "new_email" in {c["name"] for c in sa.inspect(engine).get_columns("email_tokens")}
    engine.dispose()

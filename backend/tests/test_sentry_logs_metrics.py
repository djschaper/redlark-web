"""What reaches Sentry besides crashes: logged errors, warnings as Sentry logs, and usage counts.

These use the real Sentry client with a transport that keeps what would have been sent.
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from redlark import mail, monitoring
from redlark.app import create_app
from redlark.config import Settings

DSN = "https://key@o1.ingest.sentry.io/1"


@pytest.fixture
def sentry(monkeypatch):
    """Turn Sentry on for one test; yields the list of (item type, payload) it would have sent."""
    import sentry_sdk

    sent: list[tuple[str, dict]] = []

    class Capture(sentry_sdk.Transport):
        def capture_envelope(self, envelope):
            for item in envelope.items:
                sent.append((item.type, json.loads(item.payload.get_bytes())))

    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: real_init(transport=Capture, **kw))
    assert monitoring.init_error_reporting(Settings(sentry_dsn=DSN))

    def flushed():
        sentry_sdk.flush()
        return sent

    try:
        yield flushed
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.get_global_scope().set_client(None)


def _of(sent, kind):
    return [payload for t, payload in sent if t == kind]


def _logs(sent):
    return [item for batch in _of(sent, "log") for item in batch["items"]]


def _metrics(sent):
    return [item for batch in _of(sent, "trace_metric") for item in batch["items"]]


def test_a_failed_email_reaches_sentry_without_the_address(sentry):
    # Nothing listens on port 1, so sending fails the way a wrong SMTP password does: caught and logged.
    settings = Settings(
        mail_from="Redlark <no-reply@redlark.ca>", smtp_host="127.0.0.1", smtp_port=1, smtp_security="none"
    )
    mail.send(settings, "derek@example.org", "Reset your Redlark password", "the link")
    sent = sentry()
    events = _of(sent, "event")
    assert len(events) == 1
    text = json.dumps(events[0])
    assert "Couldn't send email to [email] (Reset your Redlark password)" in text
    assert "derek@example.org" not in text
    assert [m["name"] for m in _metrics(sent)] == ["email.failed"]


def test_warnings_become_sentry_logs_and_info_stays_local(sentry):
    log = logging.getLogger("redlark.test")
    log.info("routine detail")
    log.warning("Slow PDF for %s: open https://redlark.ca/reset-password?token=abc123 later", "pat@example.org")
    logging.getLogger("uvicorn.access").warning('203.0.113.9 - "GET /api/songs HTTP/1.1" 200')
    sent = sentry()
    logs = _logs(sent)
    assert [entry["level"] for entry in logs] == ["warn"]
    text = json.dumps(logs)
    assert "Slow PDF for [email]" in text
    assert "pat@example.org" not in text
    assert "abc123" not in text and "token=[Filtered]" in text
    assert "routine detail" not in text
    assert "203.0.113.9" not in json.dumps(sent)
    assert not _of(sent, "event")  # a warning is a log, not an alert


def test_an_email_written_to_the_log_never_goes_to_sentry(sentry):
    settings = Settings(mail_backend="console", mail_from="Redlark <no-reply@redlark.ca>")
    mail.send(settings, "pat@example.org", "Reset your Redlark password", "https://redlark.ca/r?token=secret")
    sent = sentry()
    assert "secret" not in json.dumps(sent)
    assert not _logs(sent)


def test_counts_go_to_sentry_metrics(sentry):
    monitoring.count("auth.login", result="ok")
    monitoring.count("export", format="pdf")
    metrics = _metrics(sentry())
    assert [(m["name"], m["type"], m["value"]) for m in metrics] == [
        ("auth.login", "counter", 1.0),
        ("export", "counter", 1.0),
    ]
    assert metrics[0]["attributes"]["result"]["value"] == "ok"
    assert metrics[1]["attributes"]["format"]["value"] == "pdf"


def test_counts_do_nothing_without_sentry(monkeypatch):
    called = []
    monkeypatch.setattr("sentry_sdk.metrics.count", lambda *a, **kw: called.append(a))
    monitoring.count("auth.login", result="ok")
    assert called == []


def test_the_app_counts_sign_ins_saves_and_exports(tmp_path, monkeypatch):
    counted = []
    for where in ("redlark.api.account", "redlark.api.library"):
        monkeypatch.setattr(f"{where}.count", lambda name, value=1, **kw: counted.append((name, kw)))
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}"))
    from redlark.auth import create_user
    from redlark.orgs import create_library, create_org

    with app.state.ctx.sessions() as db:
        user = create_user(db, "derek@x.org", "password1", "Derek", verified=True)
        lib = create_library(db, create_org(db, "Church", user).id, "Sunday", user)
        db.commit()
        lib_id = lib.id
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": "derek@x.org", "password": "wrong-one"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "derek@x.org", "password": "password1"}).status_code == 200
    song = c.post(f"/api/libraries/{lib_id}/songs", json={"title": "Song", "lyrics": "[V1]\n Words"})
    assert song.status_code == 201, song.text
    song_id = song.json()["id"]
    assert c.get(f"/api/libraries/{lib_id}/songs/{song_id}/export", params={"format": "text"}).status_code == 200
    assert counted == [
        ("auth.login", {"result": "wrong_password"}),
        ("auth.login", {"result": "ok"}),
        ("song.saved", {"action": "new"}),
        ("export", {"format": "text"}),
    ]


def test_scrub_text():
    assert monitoring.scrub_text("to Derek.J+x@mail.example.co.uk now") == "to [email] now"
    assert monitoring.scrub_text("/verify-email?token=AbC-123&next=/") == "/verify-email?token=[Filtered]&next=/"
    assert monitoring.scrub_text("nothing personal") == "nothing personal"

"""The health check for uptime monitors, and error reports from the server and from browsers."""

import logging
from collections import namedtuple

import pytest
from fastapi.testclient import TestClient

from redlark import monitoring
from redlark.app import create_app
from redlark.config import Settings


@pytest.fixture
def server(tmp_path):
    return create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}"))


def test_health_ok(server):
    c = TestClient(server)
    for path in ("/health", "/api/health"):
        r = c.get(path)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "ok"
        assert body["database"] == "ok"
        assert body["disk"] == "ok"
        assert body["version"]
        assert r.headers["cache-control"] == "no-store"


def test_health_answers_head_requests(server):
    # Some uptime monitors check with HEAD to save bandwidth.
    assert TestClient(server).head("/health").status_code == 200


def test_health_needs_no_login(server):
    assert TestClient(server).get("/health").status_code == 200


def test_health_fails_when_the_database_does(server, caplog):
    def broken():
        raise RuntimeError("database is locked")

    server.state.ctx.sessions = broken
    with caplog.at_level(logging.ERROR, logger="redlark"):
        r = TestClient(server).get("/health")
    assert r.status_code == 503
    assert r.json()["status"] == "error"
    assert r.json()["database"] == "error"
    assert "locked" not in r.text  # details stay in the server's log, not on a public page
    assert "database query failed" in caplog.text


def test_health_fails_when_the_disk_is_nearly_full(server, monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(monitoring.shutil, "disk_usage", lambda _: usage(40 << 30, (40 << 30) - (50 << 20), 50 << 20))
    r = TestClient(server).get("/health")
    assert r.status_code == 503
    assert r.json()["disk"] == "low"


def test_health_in_the_desktop_app(tmp_path):
    app = create_app(Settings(mode="local", data_dir=tmp_path))
    r = TestClient(app).get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_error_reporting_is_off_without_a_dsn(monkeypatch):
    called = []
    monkeypatch.setattr("sentry_sdk.init", lambda **kw: called.append(kw))
    assert monitoring.init_error_reporting(Settings()) is False
    assert called == []


def test_error_reporting_with_a_dsn_keeps_personal_data_out(monkeypatch):
    called = []
    monkeypatch.setattr("sentry_sdk.init", lambda **kw: called.append(kw))
    settings = Settings(sentry_dsn="https://key@o1.ingest.sentry.io/1", sentry_environment="staging")
    assert monitoring.init_error_reporting(settings) is True
    kw = called[0]
    assert kw["dsn"] == settings.sentry_dsn
    assert kw["environment"] == "staging"
    assert kw["traces_sample_rate"] == 0.0
    assert kw["data_collection"]["http_bodies"] == []
    assert kw["data_collection"]["user_info"] is False
    assert kw["data_collection"]["stack_frame_variables"] is False
    assert kw["before_send"] is monitoring.scrub_event


def test_sentry_accepts_these_options():
    # The real SDK, so an upgrade that renames an option fails here rather than on the server.
    import sentry_sdk

    events = []

    class Capture(sentry_sdk.Transport):
        def capture_envelope(self, envelope):
            events.append(envelope)

    settings = Settings(sentry_dsn="https://key@o1.ingest.sentry.io/1")
    real_init = sentry_sdk.init
    try:
        sentry_sdk.init = lambda **kw: real_init(transport=Capture, **kw)
        monitoring.init_error_reporting(settings)
        monitoring.report_message("Browser: boom", context={"url": "/x"})
        sentry_sdk.flush()
    finally:
        sentry_sdk.init = real_init
        sentry_sdk.get_client().close()
        sentry_sdk.get_global_scope().set_client(None)  # back to sending nothing
    assert events, "the message should have been captured"
    assert not sentry_sdk.get_client().is_active()


def test_scrub_event_drops_bodies_cookies_and_user():
    event = {
        "request": {
            "data": {"password": "hunter22"},
            "cookies": {"redlark_session": "abc"},
            "headers": {"Cookie": "x", "Authorization": "Bearer y", "X-Forwarded-For": "1.2.3.4", "Accept": "*/*"},
            "query_string": "token=abc&email=pat@example.org",
        },
        "logentry": {"message": "Couldn't send email to %s", "params": ["pat@example.org"]},
        "user": {"ip_address": "1.2.3.4"},
    }
    out = monitoring.scrub_event(event)
    assert "data" not in out["request"]
    assert "cookies" not in out["request"]
    assert out["request"]["headers"] == {"Accept": "*/*"}
    assert out["request"]["query_string"] == "token=[Filtered]&email=[email]"
    assert out["logentry"]["params"] == ["[email]"]
    assert "user" not in out


def test_browser_errors_are_logged_and_passed_on(server, monkeypatch, caplog):
    sent = []
    monkeypatch.setattr(monitoring, "report_message", lambda msg, **kw: sent.append((msg, kw)))
    with caplog.at_level(logging.INFO, logger="redlark"):
        r = TestClient(server).post(
            "/api/client-errors",
            json={
                "message": "TypeError: x is undefined",
                "stack": "at a (index.js:1:2)",
                "url": "/sets",
                "source": "vue",
            },
            headers={"User-Agent": "TestBrowser/1.0"},
        )
    assert r.status_code == 204
    assert "TypeError: x is undefined" in caplog.text
    assert sent[0][0] == "Browser: TypeError: x is undefined"
    ctx = sent[0][1]["context"]
    assert ctx["url"] == "/sets"
    assert ctx["source"] == "vue"
    assert ctx["user_agent"] == "TestBrowser/1.0"


def test_browser_errors_are_cut_short(server, monkeypatch):
    sent = []
    monkeypatch.setattr(monitoring, "report_message", lambda msg, **kw: sent.append((msg, kw)))
    r = TestClient(server).post("/api/client-errors", json={"message": "m" * 3000, "stack": "s" * 9000})
    assert r.status_code == 204
    assert len(sent[0][0]) == len("Browser: ") + 500
    assert len(sent[0][1]["context"]["stack"]) == 4000


def test_browser_errors_turn_away_junk(server):
    c = TestClient(server)
    assert c.post("/api/client-errors", content=b"not json").status_code == 400
    big = {"message": "x", "stack": "y" * (monitoring.MAX_CLIENT_ERROR_BYTES + 1)}
    assert c.post("/api/client-errors", json=big).status_code == 413


def test_browser_errors_are_rate_limited(server, monkeypatch):
    monkeypatch.setattr(monitoring, "report_message", lambda *a, **kw: None)
    c = TestClient(server)
    codes = [c.post("/api/client-errors", json={"message": f"e{i}"}).status_code for i in range(15)]
    assert codes[:10] == [204] * 10
    assert set(codes[10:]) == {429}


def test_limiter_lets_reports_through_again_after_a_minute():
    lim = monitoring._Limiter(per_ip=2, total=3, window=60)
    now = [1000.0]
    monitoring_time = monitoring.time.monotonic
    try:
        monitoring.time.monotonic = lambda: now[0]
        assert lim.allow("a") and lim.allow("a")
        assert not lim.allow("a")  # per address
        assert lim.allow("b")
        assert not lim.allow("c")  # everyone together
        now[0] += 61
        assert lim.allow("a") and lim.allow("c")
    finally:
        monitoring.time.monotonic = monitoring_time


def test_report_message_does_nothing_without_sentry(monkeypatch):
    captured = []
    monkeypatch.setattr("sentry_sdk.capture_message", lambda *a, **kw: captured.append(a))
    monkeypatch.setattr("sentry_sdk.get_client", lambda: type("C", (), {"is_active": lambda self: False})())
    monitoring.report_message("Browser: x")
    assert captured == []


def test_server_errors_reach_sentry_without_the_request_body(tmp_path):
    import json

    import sentry_sdk

    envelopes = []

    class Capture(sentry_sdk.Transport):
        def capture_envelope(self, envelope):
            envelopes.append(envelope)

    real_init = sentry_sdk.init
    try:
        sentry_sdk.init = lambda **kw: real_init(transport=Capture, **kw)
        app = create_app(
            Settings(
                mode="server",
                database_url=f"sqlite:///{tmp_path / 's.db'}",
                sentry_dsn="https://key@o1.ingest.sentry.io/1",
            )
        )

        @app.post("/api/boom")
        def boom(body: dict):
            raise RuntimeError("something broke")

        c = TestClient(app, raise_server_exceptions=False)
        secret = "-".join(["not", "in", "this", "file"])  # so the source lines in the report can't hold it
        assert c.post("/api/boom", json={"password": secret, "lyrics": secret}).status_code == 500
        sentry_sdk.flush()
    finally:
        sentry_sdk.init = real_init
        sentry_sdk.get_client().close()
        sentry_sdk.get_global_scope().set_client(None)
    events = [json.loads(item.payload.get_bytes()) for env in envelopes for item in env.items if item.type == "event"]
    assert events, "the server error should have been sent"
    text = json.dumps(events)
    assert "something broke" in text
    assert secret not in text

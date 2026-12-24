from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings


def test_service_worker_and_manifest_are_served_for_the_installed_app(tmp_path, monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>Redlark</title>")
    (static / "sw.js").write_text("// worker")
    (static / "manifest.webmanifest").write_text('{"name": "Redlark"}')
    c = TestClient(create_app(Settings(mode="local", data_dir=tmp_path / "data", static_dir=static)))

    sw = c.get("/sw.js")
    assert sw.status_code == 200
    assert sw.headers["content-type"].startswith("text/javascript")
    assert sw.headers["cache-control"] == "no-cache"

    manifest = c.get("/manifest.webmanifest")
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert manifest.json()["name"] == "Redlark"

    # Any other page is the app itself, which the service worker keeps for offline use.
    page = c.get("/sets")
    assert page.status_code == 200
    assert "Redlark" in page.text

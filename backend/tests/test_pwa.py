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


def test_offline_bundle_has_every_song_and_set(tmp_path):
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))
    c = TestClient(app)
    c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1", "library_name": "Church"})
    lib = c.get("/api/libraries").json()[0]["id"]
    ids = [
        c.post(
            f"/api/libraries/{lib}/songs", json={"title": f"Song {n}", "key": "G", "lyrics": "[V1]\n.G\n Hi"}
        ).json()["id"]
        for n in range(3)
    ]
    for name in ["2026-12-06", "2026-12-27", "2027-01-03 Communion", "2026-12-20"]:
        c.post(f"/api/libraries/{lib}/sets", json={"name": name, "items": [{"song_id": ids[0], "key": "G"}]})

    everything = c.get(f"/api/libraries/{lib}/offline").json()
    assert len(everything["songs"]) == 3 and len(everything["sets"]) == 4

    r = c.get(f"/api/libraries/{lib}/offline", params={"sets": 3})
    assert r.status_code == 200
    data = r.json()
    assert sorted(s["id"] for s in data["songs"]) == sorted(ids)
    assert "sections" in data["songs"][0] and data["songs"][0]["attachments"] == []
    assert [s["name"] for s in data["sets"]] == ["2027-01-03 Communion", "2026-12-27", "2026-12-20"]
    assert data["sets"][0]["items"][0]["song_id"] == ids[0]

    # Checking again with nothing changed: no download.
    again = c.get(f"/api/libraries/{lib}/offline", params={"sets": 3}, headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    c.post(f"/api/libraries/{lib}/songs", json={"title": "New song"})
    changed = c.get(f"/api/libraries/{lib}/offline", params={"sets": 3}, headers={"If-None-Match": r.headers["etag"]})
    assert changed.status_code == 200 and len(changed.json()["songs"]) == 4

    assert TestClient(app).get(f"/api/libraries/{lib}/offline").status_code == 401

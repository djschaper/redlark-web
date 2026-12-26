"""Sets made with "All libraries": kept in the org's own hidden home, pointing at songs where they are."""

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings


@pytest.fixture
def server(tmp_path):
    return create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))


def _signup(app, email, library_name):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "library_name": library_name})
    assert r.status_code == 201, r.text
    return c


def _login(app, email, password):
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
    return c


def _song(c, lib, title, **fields):
    r = c.post(f"/api/libraries/{lib}/songs", json={"title": title, "lyrics": "[V1]\n.G\n La la\n", **fields})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _setup(server):
    c = _signup(server, "derek@x.org", "Worship")
    worship = c.get("/api/libraries").json()[0]["id"]
    org = c.get("/api/orgs").json()[0]["id"]
    archive = c.post("/api/libraries", json={"name": "Archive"}).json()["id"]
    new = _song(c, worship, "New Song", key="G", ccli="111")
    old = _song(c, archive, "Old Hymn", key="D", ccli="222")
    shared = c.post(f"/api/orgs/{org}/shared-sets").json()["library_id"]
    return c, org, worship, archive, new, old, shared


def test_shared_home_is_hidden_and_made_once(server):
    c, org, worship, archive, _new, _old, shared = _setup(server)
    assert c.post(f"/api/orgs/{org}/shared-sets").json()["library_id"] == shared
    libs = c.get("/api/libraries").json()
    assert {lib["id"] for lib in libs} == {worship, archive}
    assert {lib["shared_sets_id"] for lib in libs} == {shared}
    assert c.get(f"/api/libraries/{shared}/songs").json() == []


def test_set_with_songs_from_both_libraries(server):
    c, _org, worship, archive, new, old, shared = _setup(server)
    items = [{"song_id": new, "key": "A"}, {"song_id": old, "key": "D"}]

    # Printing it before it's saved.
    r = c.post(f"/api/libraries/{shared}/export", json={"format": "text", "items": items, "combine": True})
    assert r.status_code == 200, r.text
    assert "New Song" in r.text and "Old Hymn" in r.text

    r = c.post(f"/api/libraries/{shared}/sets", json={"name": "2026-12-20", "date": "2026-12-20", "items": items})
    assert r.status_code == 201, r.text
    saved = r.json()
    assert [(i["song_id"], i["name"], i["key"]) for i in saved["items"]] == [
        (new, "New Song", "A"),
        (old, "Old Hymn", "D"),
    ]
    assert [s["id"] for s in c.get(f"/api/libraries/{shared}/sets").json()] == [saved["id"]]
    # It's not in either library's own set list, and nothing was copied.
    assert c.get(f"/api/libraries/{worship}/sets").json() == []
    assert [s["title"] for s in c.get(f"/api/libraries/{worship}/songs").json()] == ["New Song"]
    assert [s["title"] for s in c.get(f"/api/libraries/{archive}/songs").json()] == ["Old Hymn"]

    r = c.post(f"/api/libraries/{shared}/export", json={"format": "text", "set_id": saved["id"]})
    assert r.status_code == 200 and "Old Hymn" in r.text

    # Each library's "last set" dot and usage report count it, for that library's own songs.
    songs = {s["title"]: s for s in c.get(f"/api/libraries/{archive}/songs").json()}
    assert songs["Old Hymn"]["last_set"] == "2026-12-20"
    report = c.get(
        f"/api/libraries/{archive}/reports/usage", params={"start": "2026-12-01", "end": "2026-12-31"}
    ).json()
    assert [(s["title"], s["uses"]) for s in report["songs"]] == [("Old Hymn", 1)]
    assert [s["songs"] for s in report["sets"]] == [["Old Hymn"]]


def test_shared_sets_follow_library_access(server):
    c, org, worship, archive, new, old, shared = _setup(server)
    # Amy can edit Archive and only view Worship.
    for lib, role in ((archive, "editor"), (worship, "viewer")):
        r = c.post(f"/api/libraries/{lib}/members", json={"email": "amy@x.org", "password": "password2", "role": role})
        assert r.status_code in (200, 201), r.text
    amy = _login(server, "amy@x.org", "password2")
    assert amy.post(f"/api/orgs/{org}/shared-sets").json()["library_id"] == shared
    r = amy.post(f"/api/libraries/{shared}/sets", json={"name": "2027-01-03", "items": [{"song_id": old, "key": "D"}]})
    assert r.status_code == 201, r.text
    # Her edit rights on the shared sets don't reach Worship's songs.
    assert amy.put(f"/api/libraries/{shared}/songs/{new}", json={"title": "Changed"}).status_code == 403
    assert amy.post(f"/api/libraries/{shared}/songs", json={"title": "Stray"}).status_code == 403
    assert amy.delete(f"/api/libraries/{shared}/songs/{new}").status_code == 404
    assert c.get(f"/api/libraries/{worship}/songs/{new}").json()["title"] == "New Song"

    # Someone outside the organization can't reach it at all.
    zed = _signup(server, "zed@x.org", "Zed's")
    zlib = zed.get("/api/libraries").json()[0]["id"]
    zsong = _song(zed, zlib, "Private")
    assert zed.post(f"/api/orgs/{org}/shared-sets").status_code == 404
    assert zed.get(f"/api/libraries/{shared}/sets").status_code == 404
    # And songs from libraries you can't open can't go in the set.
    r = c.post(f"/api/libraries/{shared}/sets", json={"name": "2027-01-10", "items": [{"song_id": zsong, "key": "C"}]})
    assert r.status_code == 400

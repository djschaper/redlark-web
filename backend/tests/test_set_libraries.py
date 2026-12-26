"""A set built with "All libraries": songs from other libraries print from there and are copied in on save."""

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings


@pytest.fixture
def server(tmp_path):
    return create_app(
        Settings(
            mode="server",
            database_url=f"sqlite:///{tmp_path / 's.db'}",
            allow_signup=True,
            attachments_dir=tmp_path / "attachments",
        )
    )


def _signup(app, email, library_name):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "library_name": library_name})
    assert r.status_code == 201, r.text
    return c


def _song(c, lib, **fields):
    r = c.post(f"/api/libraries/{lib}/songs", json={"lyrics": "[V1]\n.G\n La la\n", **fields})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_set_takes_songs_from_another_library(server):
    c = _signup(server, "derek@x.org", "Worship")
    worship = c.get("/api/libraries").json()[0]["id"]
    archive = c.post("/api/libraries", json={"name": "Archive"}).json()["id"]
    here = _song(c, worship, title="Here", key="G")
    old = _song(c, archive, title="Old Hymn", author="Anon", key="D", tags=["Hymn"])
    shared_w = _song(c, worship, title="Shared", author="X", key="E")
    shared_a = _song(c, archive, title="Shared", author="x", key="E")
    other = _song(c, archive, title="Here", author="Someone else", key="A")

    items = [
        {"song_id": here, "key": "G"},
        {"song_id": old, "key": "D", "library_id": archive},
        {"song_id": shared_a, "key": "E", "library_id": archive},
        {"song_id": old, "key": "E", "library_id": archive},
        {"song_id": other, "key": "A", "library_id": archive},
    ]

    # Printing the unsaved set reads the other library's songs where they are.
    r = c.post(f"/api/libraries/{worship}/export", json={"format": "text", "items": items, "combine": True})
    assert r.status_code == 200, r.text
    assert "Old Hymn" in r.text and "Here" in r.text

    r = c.post(f"/api/libraries/{worship}/sets", json={"name": "2027-01-10", "items": items})
    assert r.status_code == 201, r.text
    body = r.json()
    ids = [i["song_id"] for i in body["items"]]
    assert ids[0] == here
    assert ids[1] not in (old, None) and ids[3] == ids[1]  # one copy, used twice
    assert ids[2] == shared_w  # the library already had it (same title and artist)
    assert ids[4] not in (here, other, None)  # same title, another artist: a song of its own
    assert [(b["title"], b["copied"]) for b in body["brought_in"]] == [
        ("Old Hymn", True),
        ("Shared", False),
        ("Here", True),
    ]
    assert all(b["library_id"] == archive for b in body["brought_in"])

    copy = c.get(f"/api/libraries/{worship}/songs/{ids[1]}").json()
    assert copy["title"] == "Old Hymn" and copy["author"] == "Anon" and copy["tags"] == ["Hymn"]
    # The saved set only holds Worship's own songs.
    saved = c.get(f"/api/libraries/{worship}/sets/{body['id']}").json()
    assert [i["song_id"] for i in saved["items"]] == ids

    # Saving again finds the copy instead of making another, and Archive is left as it was.
    again = c.post(f"/api/libraries/{worship}/sets", json={"name": "2027-01-10", "items": items}).json()
    assert [i["song_id"] for i in again["items"]] == ids
    assert not any(b["copied"] for b in again["brought_in"])
    titles = [s["title"] for s in c.get(f"/api/libraries/{worship}/songs").json()]
    assert sorted(titles) == ["Here", "Here", "Old Hymn", "Shared"]
    assert len(c.get(f"/api/libraries/{archive}/songs").json()) == 3


def test_copied_song_brings_its_files(server):
    c = _signup(server, "derek@x.org", "Worship")
    worship = c.get("/api/libraries").json()[0]["id"]
    archive = c.post("/api/libraries", json={"name": "Archive"}).json()["id"]
    old = _song(c, archive, title="Old Hymn", key="D")
    pdf = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    r = c.post(
        f"/api/libraries/{archive}/songs/{old}/attachments",
        files={"file": ("Old Hymn.pdf", pdf, "application/pdf")},
    )
    assert r.status_code in (200, 201), r.text

    body = c.post(
        f"/api/libraries/{worship}/sets",
        json={"name": "2027-01-10", "items": [{"song_id": old, "key": "D", "library_id": archive}]},
    ).json()
    copy = c.get(f"/api/libraries/{worship}/songs/{body['items'][0]['song_id']}").json()
    assert [a["filename"] for a in copy["attachments"]] == ["Old Hymn.pdf"]


def test_songs_only_from_libraries_you_can_open(server):
    c = _signup(server, "derek@x.org", "Worship")
    worship = c.get("/api/libraries").json()[0]["id"]
    zed = _signup(server, "zed@x.org", "Zed's")
    zlib = zed.get("/api/libraries").json()[0]["id"]
    zsong = _song(zed, zlib, title="Private", key="C")
    item = {"song_id": zsong, "key": "C", "library_id": zlib}

    r = c.post(f"/api/libraries/{worship}/sets", json={"name": "2027-01-10", "items": [item]})
    assert r.status_code == 404
    r = c.post(f"/api/libraries/{worship}/export", json={"format": "text", "items": [item]})
    assert r.status_code == 404
    assert c.get(f"/api/libraries/{worship}/sets").json() == []

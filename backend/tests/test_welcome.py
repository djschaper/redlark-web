"""A new organization's first library starts with a sample song, which is an ordinary song."""

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings
from redlark.welcome import WELCOME_SONG_TITLE, WELCOME_SONG_UUID

pytestmark = pytest.mark.welcome_song


def _client(tmp_path):
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1", "library_name": "Church"})
    assert r.status_code == 201
    return c


def test_signup_library_has_the_sample_song(tmp_path):
    c = _client(tmp_path)
    lib = c.get("/api/libraries").json()[0]["id"]
    songs = c.get(f"/api/libraries/{lib}/songs").json()
    assert [(s["title"], s["uuid"]) for s in songs] == [(WELCOME_SONG_TITLE, WELCOME_SONG_UUID)]
    song = c.get(f"/api/libraries/{lib}/songs/{songs[0]['id']}").json()
    assert song["copyright"] == "Public domain" and song["author"] == "John Newton"
    assert "Amazing grace" in song["lyrics"] and "Delete it whenever you like" in song["notes"]

    # It can go in a set and be deleted like any other song.
    r = c.post(f"/api/libraries/{lib}/sets", json={"name": "2027-01-03", "items": [{"song_id": songs[0]["id"]}]})
    assert r.status_code == 201
    assert c.delete(f"/api/libraries/{lib}/songs/{songs[0]['id']}").status_code == 204
    assert c.get(f"/api/libraries/{lib}/songs").json() == []


def test_more_libraries_start_empty(tmp_path):
    c = _client(tmp_path)
    org_id = c.get("/api/libraries").json()[0].get("org_id") or ""
    lib = c.post("/api/libraries", json={"name": "Youth", "org_id": org_id}).json()
    assert c.get(f"/api/libraries/{lib['id']}/songs").json() == []

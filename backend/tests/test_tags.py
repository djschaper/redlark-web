import shutil
import time

from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings
from redlark.core.model import Song
from redlark.core.opensong import now_iso, parse_song_xml, song_to_xml
from redlark.core.tags import clean_tags, format_tags, match_existing, parse_tags, tag_counts
from redlark.storage.folder import FolderStore
from redlark.sync import RemoteStore, apply_sync, plan_sync

REASONS = "10,000 Reasons (Bless The Lord)"


def test_parse_and_format():
    assert parse_tags("Christmas; Advent;;  Joy  to   all ; christmas") == ["Christmas", "Advent", "Joy to all"]
    assert parse_tags("") == []
    assert format_tags(["Easter", " communion ", "EASTER", ""]) == "Easter; communion"
    assert clean_tags(["a;b"]) == ["a b"]  # the separator can't sneak into a tag
    assert len(clean_tags(["x" * 100])[0]) == 40


def test_counts_and_existing_spelling():
    rows = tag_counts([["Christmas", "Joy"], ["christmas"], ["Christmas"], ["Easter"]])
    assert rows == [
        {"name": "Christmas", "count": 3},
        {"name": "Easter", "count": 1},
        {"name": "Joy", "count": 1},
    ]
    assert match_existing(["christmas", "New one", "EASTER"], ["Christmas", "Easter"]) == [
        "Christmas",
        "New one",
        "Easter",
    ]


def test_song_tags_round_trip_through_opensong_xml(reasons_xml):
    song = parse_song_xml(reasons_xml)
    assert song.tags == []
    song.tags = ["Worship", "Communion"]
    xml = song_to_xml(song)
    assert "<theme>Worship; Communion</theme>" in xml
    assert parse_song_xml(xml).tags == ["Worship", "Communion"]
    # Not a dataclass field: what sync sends is unchanged.
    assert "tags" not in song.to_dict() and song.to_dict()["extra"]["theme"] == "Worship; Communion"


def test_setting_no_tags_adds_no_theme_field():
    song = Song(title="X")
    song.tags = []
    assert "theme" not in song.extra


def _folder(tmp_path, fixtures):
    root = tmp_path / "OpenSong"
    (root / "Songs").mkdir(parents=True)
    (root / "Sets").mkdir()
    shutil.copy(fixtures / "songs" / REASONS, root / "Songs")
    return root


def test_folder_library_tags_api(tmp_path, fixtures, monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    root = _folder(tmp_path, fixtures)
    c = TestClient(create_app(Settings(mode="local", data_dir=tmp_path / "data")))
    lib = c.post("/api/libraries", json={"name": "OS", "kind": "folder", "path": str(root)}).json()["id"]
    base = f"/api/libraries/{lib}"

    assert c.get(f"{base}/tags").json() == []
    song = c.get(f"{base}/songs/{REASONS}").json()
    assert song["tags"] == []
    body = {k: song[k] for k in ("title", "author", "key", "lyrics")}

    # Saving without `tags` leaves them alone; with them, they land in the OpenSong file.
    c.put(f"{base}/songs/{REASONS}", json=body | {"tags": ["Christmas", " communion"]})
    assert "<theme>Christmas; communion</theme>" in (root / "Songs" / REASONS).read_text()
    c.put(f"{base}/songs/{REASONS}", json=body | {"tempo": "70"})
    assert c.get(f"{base}/songs/{REASONS}").json()["tags"] == ["Christmas", "communion"]

    # A new song reuses the library's spelling.
    r = c.post(f"{base}/songs", json={"title": "Silent Night", "tags": ["CHRISTMAS", "Carol"]})
    assert r.status_code == 201 and r.json()["tags"] == ["Christmas", "Carol"]

    assert c.get(f"{base}/tags").json() == [
        {"name": "Christmas", "count": 2},
        {"name": "Carol", "count": 1},
        {"name": "communion", "count": 1},
    ]
    listed = {s["title"]: s["tags"] for s in c.get(f"{base}/songs").json()}
    assert listed == {REASONS: ["Christmas", "communion"], "Silent Night": ["Christmas", "Carol"]}

    # Clearing tags empties the field.
    c.put(f"{base}/songs/{REASONS}", json=body | {"tags": []})
    assert c.get(f"{base}/songs/{REASONS}").json()["tags"] == []


def _server(tmp_path):
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))
    c = TestClient(app)
    token = c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    lib = c.get("/api/libraries").json()[0]["id"]
    return c, lib


def test_server_tags_and_sync_both_ways(tmp_path, fixtures):
    root = _folder(tmp_path, fixtures)
    local = FolderStore(root)
    s = local.get_song(REASONS)
    s.tags = ["Easter"]
    local.save_song(s, REASONS)

    client, lib = _server(tmp_path)
    base = f"/api/libraries/{lib}"
    remote = RemoteStore("http://testserver", "", lib, client=client)
    apply_sync(local, remote, plan_sync(local, remote), {})
    sid = client.get(f"{base}/songs").json()[0]["id"]
    assert client.get(f"{base}/songs").json()[0]["tags"] == ["Easter"]
    assert client.get(f"{base}/tags").json() == [{"name": "Easter", "count": 1}]
    # The sync manifest stays as older desktop apps expect it.
    assert "tags" not in client.get(f"{base}/sync/manifest").json()["songs"][0]

    last_sync = now_iso()
    time.sleep(0.01)
    song = client.get(f"{base}/songs/{sid}").json()
    body = {k: song[k] for k in ("title", "author", "key", "lyrics")}
    client.put(f"{base}/songs/{sid}", json=body | {"tags": ["easter", "Communion"]})
    plan = plan_sync(local, remote, last_sync)
    assert plan.summary()["pull"] == 1
    apply_sync(local, remote, plan, {})
    assert local.get_song(REASONS).tags == ["Easter", "Communion"]
    assert "<theme>Easter; Communion</theme>" in (root / "Songs" / REASONS).read_text()


def test_viewer_cannot_change_tags(tmp_path):
    client, lib = _server(tmp_path)
    base = f"/api/libraries/{lib}"
    client.post(f"{base}/songs", json={"title": "Test", "tags": ["Advent"]})
    client.post(f"{base}/members", json={"email": "b@x.org", "password": "password2", "role": "viewer"})
    viewer = TestClient(client.app)
    viewer.post("/api/auth/login", json={"email": "b@x.org", "password": "password2"})
    assert viewer.get(f"{base}/tags").json() == [{"name": "Advent", "count": 1}]
    sid = viewer.get(f"{base}/songs").json()[0]["id"]
    assert viewer.put(f"{base}/songs/{sid}", json={"title": "Test", "tags": []}).status_code == 403

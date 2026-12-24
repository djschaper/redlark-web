import io
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings
from redlark.storage.attachments import AttachmentError, clean_filename, detect, unique_name
from redlark.storage.folder import FolderStore
from redlark.sync import RemoteStore, apply_sync, plan_sync

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(256)) * 40
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
M4A = b"\x00\x00\x00\x20ftypM4A \x00\x00\x02\x00" + b"\x00" * 64
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 64
OGG = b"OggS\x00\x02" + b"\x00" * 64
SONG = "10,000 Reasons (Bless The Lord)"


def _server(tmp_path, **settings):
    app = create_app(
        Settings(
            mode="server",
            database_url=f"sqlite:///{tmp_path / 's.db'}",
            allow_signup=True,
            attachments_dir=tmp_path / "files",
            **settings,
        )
    )
    c = TestClient(app)
    token = c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    lib = c.get("/api/libraries").json()[0]["id"]
    sid = c.post(f"/api/libraries/{lib}/songs", json={"title": "Amazing Grace", "lyrics": "[V1]\n Amazing"}).json()[
        "id"
    ]
    return c, lib, sid


def _upload(c, lib, sid, name, data, label=""):
    return c.post(
        f"/api/libraries/{lib}/songs/{sid}/attachments",
        files={"file": (name, io.BytesIO(data), "application/octet-stream")},
        data={"label": label},
    )


@pytest.fixture
def opensong(tmp_path, fixtures):
    root = tmp_path / "OpenSong"
    (root / "Songs").mkdir(parents=True)
    (root / "Sets").mkdir()
    shutil.copy(fixtures / "songs" / SONG, root / "Songs")
    return root


# ---------------------------------------------------------------- file helpers


def test_detect_by_content_not_name():
    assert detect(MP3).kind == "audio" and detect(MP3).content_type == "audio/mpeg"
    assert detect(b"\xff\xfb\x90\x00").content_type == "audio/mpeg"
    assert detect(M4A).content_type == "audio/mp4"
    assert detect(WAV).content_type == "audio/wav"
    assert detect(OGG).content_type == "audio/ogg"
    assert detect(PDF).kind == "pdf"
    assert detect(b"<html>") is None
    assert detect(b"PK\x03\x04") is None


def test_clean_filename_for_windows():
    pdf, mp3 = detect(PDF), detect(MP3)
    assert clean_filename('Lead: "sheet" <v2>?.pdf', pdf) == "Lead sheet v2.pdf"
    assert clean_filename("C:\\Users\\me\\Take 1.MP3", mp3) == "Take 1.mp3"
    assert clean_filename("notes.txt", pdf) == "notes.txt.pdf"
    assert clean_filename("Rehearsal Dec 14", mp3) == "Rehearsal Dec 14.mp3"
    assert clean_filename("ends with dots...", mp3) == "ends with dots.mp3"
    assert clean_filename("CON.mp3", mp3) == "CON_.mp3"
    assert clean_filename("../../.mp3", mp3) == "mp3.mp3"
    assert clean_filename("..", pdf) == "Attachment.pdf"
    assert unique_name("a.mp3", {"A.mp3", "a (2).mp3"}) == "a (3).mp3"


# ---------------------------------------------------------------- hosted (SQL) library


def test_upload_list_stream_and_delete(tmp_path):
    c, lib, sid = _server(tmp_path)
    r = _upload(c, lib, sid, "take 1.mp3", MP3, "Rehearsal Dec 14")
    assert r.status_code == 201, r.text
    audio = r.json()
    assert audio["kind"] == "audio" and audio["label"] == "Rehearsal Dec 14" and audio["size_bytes"] == len(MP3)
    pdf = _upload(c, lib, sid, "lead sheet", PDF).json()
    assert pdf["filename"] == "lead sheet.pdf" and pdf["sort_order"] == 1
    dup = _upload(c, lib, sid, "Take 1.mp3", MP3).json()
    assert dup["filename"] == "Take 1 (2).mp3"

    song = c.get(f"/api/libraries/{lib}/songs/{sid}").json()
    assert [a["filename"] for a in song["attachments"]] == ["take 1.mp3", "lead sheet.pdf", "Take 1 (2).mp3"]

    url = f"/api/libraries/{lib}/attachments/{audio['id']}/content"
    full = c.get(url)
    assert full.content == MP3 and full.headers["content-type"] == "audio/mpeg"
    assert full.headers["x-content-type-options"] == "nosniff"
    assert full.headers["content-disposition"].startswith("inline")
    part = c.get(url, headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == MP3[10:20]

    r = c.patch(f"/api/libraries/{lib}/attachments/{pdf['id']}", json={"label": "Lead sheet"})
    assert r.json()["label"] == "Lead sheet"
    r = c.put(f"/api/libraries/{lib}/songs/{sid}/attachments/order", json={"ids": [pdf["id"], audio["id"], dup["id"]]})
    assert [a["id"] for a in r.json()] == [pdf["id"], audio["id"], dup["id"]]

    stored = tmp_path / "files" / lib / audio["id"]
    assert stored.read_bytes() == MP3
    assert c.delete(f"/api/libraries/{lib}/attachments/{audio['id']}").status_code == 204
    assert not stored.exists()
    assert c.get(url).status_code == 404
    assert len(c.get(f"/api/libraries/{lib}/songs/{sid}/attachments").json()) == 2


def test_rejects_wrong_type_and_too_big(tmp_path):
    c, lib, sid = _server(tmp_path, attachment_max_mb=1)
    r = _upload(c, lib, sid, "song.mp3", b"<html>not audio</html>")
    assert r.status_code == 415
    r = _upload(c, lib, sid, "big.mp3", b"ID3" + b"\x00" * (1024 * 1024 + 10))
    assert r.status_code == 413
    assert c.get(f"/api/libraries/{lib}/songs/{sid}/attachments").json() == []
    assert [p.name for p in (tmp_path / "files" / lib).iterdir()] == []  # no half files left


def test_total_quota(tmp_path):
    c, lib, sid = _server(tmp_path, attachments_max_total_mb=0)
    assert _upload(c, lib, sid, "a.pdf", PDF).status_code == 507


def test_viewer_can_listen_but_not_upload(tmp_path):
    c, lib, sid = _server(tmp_path)
    att = _upload(c, lib, sid, "a.mp3", MP3).json()
    c.post(f"/api/libraries/{lib}/members", json={"email": "v@x.org", "role": "viewer", "password": "password2"})
    v = TestClient(c.app)
    token = v.post("/api/auth/login", json={"email": "v@x.org", "password": "password2"}).json()["token"]
    v.headers["Authorization"] = f"Bearer {token}"
    assert v.get(f"/api/libraries/{lib}/attachments/{att['id']}/content").content == MP3
    assert _upload(v, lib, sid, "b.mp3", MP3).status_code == 403
    assert v.delete(f"/api/libraries/{lib}/attachments/{att['id']}").status_code == 403


def test_deleting_song_removes_its_files(tmp_path):
    c, lib, sid = _server(tmp_path)
    att = _upload(c, lib, sid, "a.mp3", MP3).json()
    assert c.delete(f"/api/libraries/{lib}/songs/{sid}").status_code == 204
    assert not (tmp_path / "files" / lib / att["id"]).exists()


def test_other_library_cannot_read(tmp_path):
    c, lib, sid = _server(tmp_path)
    att = _upload(c, lib, sid, "a.mp3", MP3).json()
    other = c.post("/api/libraries", json={"name": "Other"}).json()["id"]
    assert c.get(f"/api/libraries/{other}/attachments/{att['id']}/content").status_code == 404


# ---------------------------------------------------------------- OpenSong folder library


def test_folder_store_layout(opensong):
    store = FolderStore(opensong)
    a = store.add_attachment(SONG, io.BytesIO(MP3), "Take 1.mp3", label="Rehearsal")
    b = store.add_attachment(SONG, io.BytesIO(PDF), "Lead sheet.pdf")
    assert (opensong / "Attachments" / SONG / "Take 1.mp3").read_bytes() == MP3
    assert (opensong / "Attachments" / "README.txt").exists()
    assert not list((opensong / "Songs").glob("*.mp3"))
    index = json.loads((opensong / ".redlark" / "attachments.json").read_text())
    assert index["songs"][SONG]["files"]["Take 1.mp3"]["label"] == "Rehearsal"
    assert [x.filename for x in store.list_attachments(SONG)] == ["Take 1.mp3", "Lead sheet.pdf"]
    assert store.get_attachment(a.id).sha256 == a.sha256
    assert store.attachment_path(b.id).read_bytes() == PDF
    # Song list is untouched (attachments are not song files).
    assert [s.id for s in store.list_songs()] == [SONG]

    store.update_attachment(b.id, sort_order=-1)
    assert [x.filename for x in store.list_attachments(SONG)] == ["Lead sheet.pdf", "Take 1.mp3"]
    store.delete_attachment(b.id)
    assert not (opensong / "Attachments" / SONG / "Lead sheet.pdf").exists()


def test_folder_store_picks_up_files_added_by_hand(opensong):
    folder = opensong / "Attachments" / SONG
    folder.mkdir(parents=True)
    (folder / "From Drive.pdf").write_bytes(PDF)
    (folder / "notes.txt").write_text("not an attachment")
    atts = FolderStore(opensong).list_attachments(SONG)
    assert [a.filename for a in atts] == ["From Drive.pdf"] and atts[0].kind == "pdf"


def test_folder_store_follows_song_rename_and_delete(opensong):
    store = FolderStore(opensong)
    store.add_attachment(SONG, io.BytesIO(MP3), "a.mp3")
    song = store.get_song(SONG)
    song.title = "Ten Thousand Reasons"
    new_id = store.save_song(song, SONG)
    assert new_id == "Ten Thousand Reasons"
    assert [a.filename for a in store.list_attachments(new_id)] == ["a.mp3"]
    store.delete_song(new_id)
    assert not (opensong / "Attachments" / new_id).exists()
    trashed = list((opensong / ".redlark" / "trash").iterdir())
    assert len(trashed) == 1 and (trashed[0] / "a.mp3").read_bytes() == MP3


def test_folder_store_rejects_bad_ids(opensong):
    store = FolderStore(opensong)
    from redlark.storage.base import NotFound

    for bad in ("not-base64!!", "Li4vLi4vZXRjL3Bhc3N3ZA", "c29uZy8uLi8uLi9ldGM"):
        with pytest.raises(NotFound):
            store.attachment_path(bad)
    with pytest.raises(AttachmentError):
        store.add_attachment(SONG, io.BytesIO(b"plain text"), "x.mp3")


def test_local_api_with_folder_library(tmp_path, opensong, monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    c = TestClient(create_app(Settings(mode="local", data_dir=tmp_path / "data")))
    lib = c.post("/api/libraries", json={"name": "OS", "kind": "folder", "path": str(opensong)}).json()["id"]
    att = _upload(c, lib, SONG, "take.ogg", OGG).json()
    assert att["kind"] == "audio"
    assert c.get(f"/api/libraries/{lib}/attachments/{att['id']}/content").content == OGG
    assert c.get(f"/api/libraries/{lib}/songs/{SONG}").json()["attachments"][0]["filename"] == "take.ogg"


# ---------------------------------------------------------------- sync


def test_sync_attachments_both_ways(tmp_path, opensong):
    local = FolderStore(opensong)
    local.add_attachment(SONG, io.BytesIO(MP3), "Take 1.mp3", label="Rehearsal")
    c, lib, _ = _server(tmp_path)
    remote = RemoteStore("http://testserver", "", lib, client=c)

    plan = plan_sync(local, remote)
    files = [e for e in plan.entries if e.kind == "attachment"]
    assert [(e.title, e.action) for e in files] == [(f"{SONG}: Take 1.mp3", "push")]
    apply_sync(local, remote, plan, {})
    rsid = c.get(f"/api/libraries/{lib}/songs").json()
    rsid = next(s["id"] for s in rsid if s["title"] == SONG)
    online = c.get(f"/api/libraries/{lib}/songs/{rsid}/attachments").json()
    assert [(a["filename"], a["label"]) for a in online] == [("Take 1.mp3", "Rehearsal")]

    # Nothing left to do.
    again = plan_sync(local, remote)
    assert [e.action for e in again.entries if e.kind == "attachment"] == ["same"]

    # Added online -> pulled into the folder, written whole.
    _upload(c, lib, rsid, "Lead sheet.pdf", PDF, "Lead")
    plan = plan_sync(local, remote)
    pulls = [e for e in plan.entries if e.kind == "attachment" and e.action == "pull"]
    assert len(pulls) == 1
    apply_sync(local, remote, plan, {})
    assert (opensong / "Attachments" / SONG / "Lead sheet.pdf").read_bytes() == PDF
    assert not [p for p in (opensong / "Attachments" / SONG).iterdir() if p.name.startswith(".")]
    assert {a.label for a in local.list_attachments(SONG)} == {"Rehearsal", "Lead"}
    assert all(e.action == "same" for e in plan_sync(local, remote).entries if e.kind == "attachment")


def test_sync_attachment_conflict(tmp_path, opensong):
    local = FolderStore(opensong)
    local.add_attachment(SONG, io.BytesIO(MP3), "Take 1.mp3")
    c, lib, _ = _server(tmp_path)
    remote = RemoteStore("http://testserver", "", lib, client=c)
    apply_sync(local, remote, plan_sync(local, remote), {})
    from redlark.core.opensong import now_iso

    last_sync = now_iso()
    import time

    time.sleep(0.01)
    a = local.list_attachments(SONG)[0]
    local.update_attachment(a.id, label="Mine")
    rsid = next(s["id"] for s in c.get(f"/api/libraries/{lib}/songs").json() if s["title"] == SONG)
    ra = c.get(f"/api/libraries/{lib}/songs/{rsid}/attachments").json()[0]
    c.patch(f"/api/libraries/{lib}/attachments/{ra['id']}", json={"label": "Theirs"})
    plan = plan_sync(local, remote, last_sync)
    conflict = next(e for e in plan.entries if e.kind == "attachment")
    assert conflict.action == "conflict"
    apply_sync(local, remote, plan, {conflict.key: "remote"})
    assert local.list_attachments(SONG)[0].label == "Theirs"


def test_old_server_without_attachments(tmp_path, opensong):
    """A desktop app syncing with a server that has no attachments yet still syncs songs."""
    local = FolderStore(opensong)
    local.add_attachment(SONG, io.BytesIO(MP3), "Take 1.mp3")

    class OldRemote(RemoteStore):
        def manifest(self):
            songs, sets = super().manifest()
            self.attachments = []
            return songs, sets

    c, lib, _ = _server(tmp_path)
    plan = plan_sync(local, OldRemote("http://testserver", "", lib, client=c))
    assert plan.to_json()["summary"]["push"] >= 1
    assert "song_uuid" not in plan.to_json()["entries"][0]

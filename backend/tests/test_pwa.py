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


def test_folder_bundle_lays_a_library_out_as_opensong_files(tmp_path):
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))
    c = TestClient(app)
    c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1", "library_name": "Church"})
    lib = c.get("/api/libraries").json()[0]["id"]
    grace = c.post(
        f"/api/libraries/{lib}/songs", json={"title": "Amazing Grace", "key": "G", "lyrics": "[V1]\n.G\n Hi"}
    )
    grace_id = grace.json()["id"]
    # Two songs whose file names would be the same, and one with characters files can't have.
    c.post(f"/api/libraries/{lib}/songs", json={"title": "Amazing Grace.", "key": "A"})
    c.post(f"/api/libraries/{lib}/songs", json={"title": "Why? Because: 1.5"})
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    c.post(
        f"/api/libraries/{lib}/songs/{grace_id}/attachments",
        files={"file": ("lead sheet.pdf", pdf, "application/pdf")},
    )
    c.post(f"/api/libraries/{lib}/sets", json={"name": "2027-01-03", "items": [{"song_id": grace_id, "key": "G"}]})

    r = c.get(f"/api/libraries/{lib}/folder")
    assert r.status_code == 200
    data = r.json()
    files = {s["file"] for s in data["songs"]}
    assert files in ({"Songs/Amazing Grace", "Songs/Amazing Grace (2)", "Songs/Why Because 15"},)
    song = next(s for s in data["songs"] if s["id"] == grace_id)
    assert song["text"].lstrip().startswith("<?xml") and "<title>Amazing Grace</title>" in song["text"]
    assert data["sets"] == [{"id": data["sets"][0]["id"], "file": "Sets/2027-01-03", "text": data["sets"][0]["text"]}]
    assert "<set " in data["sets"][0]["text"]
    if data["attachments"]:  # the PDF is kept where attachments are allowed
        a = data["attachments"][0]
        assert a["song_id"] == grace_id and a["kind"] == "pdf"
        assert a["file"] == f"Attachments/{song['file'].removeprefix('Songs/')}/lead sheet.pdf"

    again = c.get(f"/api/libraries/{lib}/folder", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    assert TestClient(app).get(f"/api/libraries/{lib}/folder").status_code == 401


def test_folder_changes_are_saved_as_if_made_in_the_app(tmp_path):
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))
    c = TestClient(app)
    c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1", "library_name": "Church"})
    lib = c.get("/api/libraries").json()[0]["id"]
    grace = c.post(
        f"/api/libraries/{lib}/songs", json={"title": "Amazing Grace", "key": "G", "lyrics": "[V1]\n.G\n Hi"}
    )
    grace_id = grace.json()["id"]
    gone = c.post(f"/api/libraries/{lib}/songs", json={"title": "Old song"}).json()["id"]
    set_id = c.post(
        f"/api/libraries/{lib}/sets", json={"name": "2027-01-03", "items": [{"song_id": grace_id, "key": "G"}]}
    ).json()["id"]
    bundle = c.get(f"/api/libraries/{lib}/folder").json()
    grace_file = next(s for s in bundle["songs"] if s["id"] == grace_id)
    set_file = bundle["sets"][0]

    edited = grace_file["text"].replace("<key>G</key>", "<key>A</key>")
    new_cho = "{title: Be Thou My Vision}\n[D]Be Thou my [G]vision\n"
    new_set = set_file["text"].replace(
        "<slide_groups>", '<slide_groups>\n    <slide_group name="Be Thou My Vision" type="song"/>'
    )
    r = c.post(
        f"/api/libraries/{lib}/folder/changes",
        json={
            "songs": [
                {"file": grace_file["file"], "text": edited, "id": grace_id},
                {"file": "Songs/be thou.cho", "text": new_cho},
                # Same title as a song already here: kept as a second song.
                {"file": "Songs/Amazing Grace copy", "text": grace_file["text"]},
                {"file": "Songs/Broken", "text": "<song><title>Broken"},
            ],
            "sets": [{"file": set_file["file"], "text": new_set, "id": set_id}],
            "delete_songs": [gone],
        },
    )
    assert r.status_code == 200
    out = r.json()
    assert out["deleted"] == 1
    assert [e["file"] for e in out["errors"]] == ["Songs/Broken"]
    assert [(s["file"], s["kind"]) for s in out["saved"]] == [
        (grace_file["file"], "song"),
        ("Songs/be thou.cho", "song"),
        ("Songs/Amazing Grace copy", "song"),
        (set_file["file"], "set"),
    ]
    assert out["saved"][0]["id"] == grace_id and out["saved"][3]["id"] == set_id

    assert c.get(f"/api/libraries/{lib}/songs/{grace_id}").json()["key"] == "A"
    titles = sorted(s["title"] for s in c.get(f"/api/libraries/{lib}/songs").json())
    assert titles == ["Amazing Grace", "Amazing Grace", "Be Thou My Vision"]
    items = c.get(f"/api/libraries/{lib}/sets/{set_id}").json()["items"]
    vision = out["saved"][1]["id"]
    assert [i["song_id"] for i in items] == [vision, grace_id]

    # Only people who can change the library can send folder changes.
    viewer = TestClient(app)
    c.post(f"/api/libraries/{lib}/members", json={"email": "v@x.org", "role": "viewer", "password": "password1"})
    viewer.post("/api/auth/login", json={"email": "v@x.org", "password": "password1"})
    assert viewer.post(f"/api/libraries/{lib}/folder/changes", json={"delete_songs": [grace_id]}).status_code == 403

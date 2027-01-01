"""Copying a library into another organization: what goes with it, who may do it, name clashes,
the storage cap, and the copy being independent of the original."""

import io
import os

from fastapi.testclient import TestClient

from redlark import orgs
from redlark.app import create_app
from redlark.config import Settings

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def _app(tmp_path, **kw):
    settings = dict(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True)
    settings.update(kw)
    return create_app(Settings(**settings))


def _signup(app, email, library_name="Church"):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "library_name": library_name})
    assert r.status_code == 201, r.text
    return c


def _setup(app):
    """Derek owns Grace (library "Worship" with two songs, a set, a PDF and a roster) and a second
    organization, Hillside."""
    c = _signup(app, "derek@x.org", "Worship")
    grace = c.get("/api/orgs").json()[0]
    lib = c.get("/api/libraries").json()[0]["id"]
    a = c.post(
        f"/api/libraries/{lib}/songs", json={"title": "Amazing Grace", "key": "G", "lyrics": "[V1]\n.G\n Amazing"}
    ).json()
    b = c.post(
        f"/api/libraries/{lib}/songs",
        json={"title": "Be Thou My Vision", "key": "D", "tags": ["hymn", "slow"]},
    ).json()
    items = [{"song_id": a["id"], "key": "A"}, {"song_id": b["id"]}]
    set_id = c.post(f"/api/libraries/{lib}/sets", json={"name": "2027-01-03", "items": items}).json()["id"]
    up = c.post(
        f"/api/libraries/{lib}/songs/{a['id']}/attachments",
        data={"label": "Lead sheet"},
        files={"file": ("lead.pdf", io.BytesIO(PDF), "application/octet-stream")},
    )
    assert up.status_code == 201, up.text
    person = c.post(f"/api/orgs/{grace['id']}/people", json={"name": "Sam"}).json()
    c.put(f"/api/libraries/{lib}/sets/{set_id}/roster", json={"team_id": None, "person_ids": [person["id"]]})
    hill = c.post("/api/orgs", json={"name": "Hillside"}).json()
    return c, grace, hill, lib, a, b


def test_copy_takes_songs_sets_and_files(tmp_path):
    app = _app(tmp_path)
    c, grace, hill, lib, a, _b = _setup(app)
    r = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["org_id"] == hill["id"] and out["org_name"] == "Hillside"
    assert out["name"] == "Worship"
    assert (out["songs"], out["sets"], out["files"], out["missing_files"]) == (2, 1, 1, 0)
    new = out["id"]
    assert new != lib

    libs = c.get("/api/libraries", params={"org_id": hill["id"]}).json()
    assert {(x["name"], x["role"]) for x in libs} == {("Hillside", "owner"), ("Worship", "owner")}

    songs = c.get(f"/api/libraries/{new}/songs").json()
    assert [s["title"] for s in songs] == ["Amazing Grace", "Be Thou My Vision"]
    copied_a = next(s for s in songs if s["title"] == "Amazing Grace")
    assert copied_a["id"] != a["id"]
    full = c.get(f"/api/libraries/{new}/songs/{copied_a['id']}").json()
    assert full["key"] == "G" and "Amazing" in full["lyrics"]
    tags = {t["name"] for t in c.get(f"/api/libraries/{new}/tags").json()}
    assert {"hymn", "slow"} <= tags

    sets = c.get(f"/api/libraries/{new}/sets").json()
    assert [s["name"] for s in sets] == ["2027-01-03"]
    got = c.get(f"/api/libraries/{new}/sets/{sets[0]['id']}").json()
    assert [(i["name"], i["key"]) for i in got["items"]] == [("Amazing Grace", "A"), ("Be Thou My Vision", "")]
    new_ids = {s["id"] for s in songs}
    assert all(i["song_id"] in new_ids for i in got["items"])
    # The roster names Grace's people, so it stays behind.
    roster = c.get(f"/api/libraries/{new}/sets/{sets[0]['id']}/roster").json()
    assert roster["people"] == []

    atts = c.get(f"/api/libraries/{new}/songs/{copied_a['id']}/attachments").json()
    assert [(x["filename"], x["label"]) for x in atts] == [("lead.pdf", "Lead sheet")]
    body = c.get(f"/api/libraries/{new}/attachments/{atts[0]['id']}/content")
    assert body.status_code == 200 and body.content == PDF

    # Hillside's storage counts the copied file.
    hill_now = next(o for o in c.get("/api/orgs").json() if o["id"] == hill["id"])
    assert hill_now["storage_used_bytes"] == len(PDF)


def test_copy_is_independent_of_the_original(tmp_path):
    app = _app(tmp_path)
    c, _grace, hill, lib, a, _b = _setup(app)
    new = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]}).json()["id"]
    copied = next(s for s in c.get(f"/api/libraries/{new}/songs").json() if s["title"] == "Amazing Grace")
    att = c.get(f"/api/libraries/{new}/songs/{copied['id']}/attachments").json()[0]

    # Deleting the original's file and song leaves the copy's.
    orig_att = c.get(f"/api/libraries/{lib}/songs/{a['id']}/attachments").json()[0]
    assert c.delete(f"/api/libraries/{lib}/attachments/{orig_att['id']}").status_code == 204
    assert c.delete(f"/api/libraries/{lib}/songs/{a['id']}").status_code == 204
    assert c.get(f"/api/libraries/{new}/attachments/{att['id']}/content").content == PDF

    # Editing the copy leaves the original.
    c.put(f"/api/libraries/{new}/songs/{copied['id']}", json={"title": "Amazing Grace (Hillside)"})
    assert [s["title"] for s in c.get(f"/api/libraries/{lib}/songs").json()] == ["Be Thou My Vision"]


def test_name_clash_adds_copy_and_a_name_can_be_given(tmp_path):
    app = _app(tmp_path)
    c, grace, hill, lib, _a, _b = _setup(app)
    first = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]}).json()
    second = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]}).json()
    third = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"], "name": "worship"}).json()
    named = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"], "name": "  Archive  "}).json()
    assert [first["name"], second["name"], third["name"], named["name"]] == [
        "Worship",
        "Worship (copy)",
        "worship (copy 2)",
        "Archive",
    ]
    # Into the same organization works too, as a duplicate.
    same = c.post(f"/api/libraries/{lib}/copy", json={"org_id": grace["id"]})
    assert same.status_code == 201 and same.json()["name"] == "Worship (copy)"


def test_needs_library_owner_and_target_admin(tmp_path):
    app = _app(tmp_path)
    derek, grace, hill, lib, _a, _b = _setup(app)
    pat = _signup(app, "pat@x.org", "Pat's songs")
    pat_org = pat.get("/api/orgs").json()[0]

    # Pat isn't in Grace: the library is unknown to them.
    r = pat.post(f"/api/libraries/{lib}/copy", json={"org_id": pat_org["id"]})
    assert r.status_code == 404

    # An editor of the library can't copy it out, even into their own organization.
    derek.post(f"/api/orgs/{grace['id']}/members", json={"email": "pat@x.org", "role": "member"})
    derek.post(f"/api/libraries/{lib}/members", json={"email": "pat@x.org", "role": "editor"})
    r = pat.post(f"/api/libraries/{lib}/copy", json={"org_id": pat_org["id"]})
    assert r.status_code == 403

    # As library owner, still not into an organization they're only a member of, or not in at all.
    derek.post(f"/api/libraries/{lib}/members", json={"email": "pat@x.org", "role": "owner"})
    derek.post(f"/api/orgs/{hill['id']}/members", json={"email": "pat@x.org", "role": "member"})
    assert pat.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]}).status_code == 403
    outsider = _signup(app, "lee@x.org", "Lee")
    lee_org = outsider.get("/api/orgs").json()[0]
    assert pat.post(f"/api/libraries/{lib}/copy", json={"org_id": lee_org["id"]}).status_code == 404
    # Into their own organization, as its owner, it works.
    r = pat.post(f"/api/libraries/{lib}/copy", json={"org_id": pat_org["id"]})
    assert r.status_code == 201, r.text


def test_site_admin_gets_no_way_in(tmp_path):
    """Being a site admin doesn't let someone copy a library out of an organization they're not in."""
    app = _app(tmp_path)
    _derek, _grace, _hill, lib, _a, _b = _setup(app)
    sky = _signup(app, "sky@x.org", "Sky")
    with app.state.ctx.sessions() as db:
        from sqlalchemy import select

        from redlark.db.models import User

        db.scalar(select(User).where(User.email == "sky@x.org")).is_admin = True
        db.commit()
    sky_org = sky.get("/api/orgs").json()[0]
    assert sky.post(f"/api/libraries/{lib}/copy", json={"org_id": sky_org["id"]}).status_code == 404


def test_storage_cap_checked_before_copying(tmp_path, monkeypatch):
    app = _app(tmp_path)
    c, _grace, hill, lib, _a, _b = _setup(app)
    with app.state.ctx.sessions() as db:
        from redlark.db.models import Organization

        db.get(Organization, hill["id"]).storage_limit_mb = 1
        db.commit()
    before = len(c.get("/api/libraries", params={"org_id": hill["id"]}).json())
    # Hillside's 1 MB is already full: the copy's file doesn't fit, so nothing is copied.
    monkeypatch.setattr(orgs, "storage_used_bytes", lambda db, org_id: 1024 * 1024)
    r = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]})
    assert r.status_code == 507, r.text
    assert "Hillside" in r.json()["detail"]
    monkeypatch.undo()
    assert len(c.get("/api/libraries", params={"org_id": hill["id"]}).json()) == before


def test_files_take_no_extra_disk_space_when_the_disk_allows(tmp_path):
    app = _app(tmp_path)
    c, _grace, hill, lib, a, _b = _setup(app)
    new = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]}).json()["id"]
    root = app.state.ctx.settings.server_attachments_dir()
    orig = next((root / lib).iterdir())
    copy = next((root / new).iterdir())
    assert orig.read_bytes() == copy.read_bytes()
    assert os.stat(orig).st_ino == os.stat(copy).st_ino  # hard-linked on this filesystem


def test_missing_file_on_disk_is_left_out_and_counted(tmp_path):
    app = _app(tmp_path)
    c, _grace, hill, lib, _a, _b = _setup(app)
    root = app.state.ctx.settings.server_attachments_dir()
    for f in (root / lib).iterdir():
        f.unlink()
    out = c.post(f"/api/libraries/{lib}/copy", json={"org_id": hill["id"]}).json()
    assert (out["files"], out["missing_files"]) == (0, 1)


def test_shared_sets_library_cant_be_copied(tmp_path):
    app = _app(tmp_path)
    c, grace, hill, _lib, _a, _b = _setup(app)
    shared = c.post(f"/api/orgs/{grace['id']}/shared-sets").json()["library_id"]
    r = c.post(f"/api/libraries/{shared}/copy", json={"org_id": hill["id"]})
    assert r.status_code == 400

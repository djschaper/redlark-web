"""Deleting a library in the hosted app: who may, the typed name, what goes with it (songs, sets,
files) and what stays (copies in other organizations, "All libraries" sets by name)."""

import io

from fastapi.testclient import TestClient
from sqlalchemy import select

from redlark import orgs
from redlark.app import create_app
from redlark.auth import create_user
from redlark.config import Settings
from redlark.db.models import AttachmentRow, Library, SetRow, SongRow

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def _app(tmp_path):
    return create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))


def _signup(app, email, library_name="Church"):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "password": "password1", "library_name": library_name})
    assert r.status_code == 201, r.text
    return c


def _login(app, email, password="password1"):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def _delete(c, lib, name=None):
    return c.request("DELETE", f"/api/libraries/{lib}", json=None if name is None else {"name": name})


def _setup(app):
    """Derek's organization with two libraries: Worship (a song with a PDF and a set) and Archive."""
    c = _signup(app, "derek@x.org", "Worship")
    org = c.get("/api/orgs").json()[0]["id"]
    worship = c.get("/api/libraries").json()[0]["id"]
    archive = c.post("/api/libraries", json={"name": "Archive"}).json()["id"]
    song = c.post(f"/api/libraries/{archive}/songs", json={"title": "Old Hymn", "key": "D"}).json()["id"]
    up = c.post(
        f"/api/libraries/{archive}/songs/{song}/attachments",
        data={"label": "Lead sheet"},
        files={"file": ("lead.pdf", io.BytesIO(PDF), "application/octet-stream")},
    )
    assert up.status_code == 201, up.text
    c.post(f"/api/libraries/{archive}/sets", json={"name": "2027-01-03", "items": [{"song_id": song}]})
    return c, org, worship, archive, song


def test_owner_deletes_a_library_with_its_name_typed(tmp_path):
    app = _app(tmp_path)
    c, _org, worship, archive, _song = _setup(app)
    files = app.state.ctx.settings.server_attachments_dir() / archive
    assert files.is_dir() and any(files.iterdir())

    assert _delete(c, archive).status_code == 400
    assert _delete(c, archive, "Arch").status_code == 400
    assert c.get(f"/api/libraries/{archive}/songs").status_code == 200

    assert _delete(c, archive, "  archive ").status_code == 204
    assert [lib["id"] for lib in c.get("/api/libraries").json()] == [worship]
    assert c.get(f"/api/libraries/{archive}/songs").status_code == 404
    assert not files.exists()
    with app.state.ctx.sessions() as db:
        assert db.get(Library, archive) is None
        assert not db.scalars(select(SongRow).where(SongRow.library_id == archive)).all()
        assert not db.scalars(select(SetRow).where(SetRow.library_id == archive)).all()
        assert not db.scalars(select(AttachmentRow).where(AttachmentRow.library_id == archive)).all()
    # The organization's storage no longer counts the file.
    assert c.get("/api/orgs").json()[0]["storage_used_bytes"] == 0
    # Once gone, it's not found.
    assert _delete(c, archive, "Archive").status_code == 404


def test_only_owners_and_org_admins_may_delete(tmp_path):
    app = _app(tmp_path)
    derek, org, _worship, archive, _song = _setup(app)
    for email, role in (("vic@x.org", "viewer"), ("eve@x.org", "editor")):
        r = derek.post(f"/api/libraries/{archive}/members", json={"email": email, "role": role, "password": "password1"})
        assert r.status_code == 201, r.text
        assert _delete(_login(app, email), archive, "Archive").status_code == 403

    # Someone with no access, and a site admin of another organization, don't see it at all.
    stranger = _signup(app, "pat@x.org", "Pat's songs")
    assert _delete(stranger, archive, "Archive").status_code == 404
    with app.state.ctx.sessions() as db:
        root = create_user(db, "root@x.org", "password1", "Root", is_admin=True)
        orgs.create_library(db, orgs.create_org(db, "Root's church", root).id, "Root's songs", root)
        db.commit()
    assert _delete(_login(app, "root@x.org"), archive, "Archive").status_code == 404

    # An organization admin can, without being on the library's own member list.
    r = derek.post(f"/api/orgs/{org}/members", json={"email": "ada@x.org", "role": "admin", "password": "password1"})
    assert r.status_code in (200, 201), r.text
    assert _delete(_login(app, "ada@x.org"), archive, "Archive").status_code == 204
    assert derek.get(f"/api/libraries/{archive}/songs").status_code == 404


def test_all_libraries_sets_keep_the_song_by_name(tmp_path):
    app = _app(tmp_path)
    c, org, worship, archive, old = _setup(app)
    new = c.post(f"/api/libraries/{worship}/songs", json={"title": "New Song"}).json()["id"]
    shared = c.post(f"/api/orgs/{org}/shared-sets").json()["library_id"]
    items = [{"song_id": new}, {"song_id": old}]
    set_id = c.post(f"/api/libraries/{shared}/sets", json={"name": "2027-01-10", "items": items}).json()["id"]

    # The hidden home of those sets can't be deleted this way.
    assert _delete(c, shared, "All libraries").status_code == 400

    assert _delete(c, archive, "Archive").status_code == 204
    got = c.get(f"/api/libraries/{shared}/sets/{set_id}").json()
    assert [(i["name"], i["song_id"]) for i in got["items"]] == [("New Song", new), ("Old Hymn", None)]


def test_a_copy_in_another_organization_keeps_its_files(tmp_path):
    app = _app(tmp_path)
    c, _org, _worship, archive, _song = _setup(app)
    hill = c.post("/api/orgs", json={"name": "Hillside"}).json()
    copy = c.post(f"/api/libraries/{archive}/copy", json={"org_id": hill["id"]}).json()["id"]

    assert _delete(c, archive, "Archive").status_code == 204
    song = c.get(f"/api/libraries/{copy}/songs").json()[0]
    att = c.get(f"/api/libraries/{copy}/songs/{song['id']}/attachments").json()[0]
    body = c.get(f"/api/libraries/{copy}/attachments/{att['id']}/content")
    assert body.status_code == 200 and body.content == PDF
    assert len(c.get(f"/api/libraries/{copy}/sets").json()) == 1


def test_desktop_app_only_forgets_a_library(tmp_path):
    folder = tmp_path / "OpenSong"
    (folder / "Songs").mkdir(parents=True)
    (folder / "Sets").mkdir()
    (folder / "Songs" / "Keep me").write_text("<song><title>Keep me</title><lyrics></lyrics></song>")
    app = create_app(Settings(mode="local", data_dir=tmp_path / "data"))
    c = TestClient(app)
    lib = c.post("/api/libraries", json={"name": "OpenSong", "kind": "folder", "path": str(folder)}).json()["id"]
    assert c.delete(f"/api/libraries/{lib}").status_code == 204
    assert lib not in {x["id"] for x in c.get("/api/libraries").json()}
    assert (folder / "Songs" / "Keep me").exists()

import io
import json
import shutil
import zipfile

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings


@pytest.fixture
def opensong_dir(tmp_path, fixtures):
    root = tmp_path / "OpenSong"
    (root / "Songs").mkdir(parents=True)
    (root / "Sets").mkdir()
    shutil.copy(fixtures / "songs" / "10,000 Reasons (Bless The Lord)", root / "Songs")
    (root / "Sets" / "2020-01-05").write_text(
        '<set><slide_groups><slide_group name="10,000 Reasons (Bless The Lord)" type="song" '
        'presentation="" path="/" key="E"/></slide_groups></set>'
    )
    return root


@pytest.fixture
def local_client(tmp_path, opensong_dir, monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    app = create_app(Settings(mode="local", data_dir=tmp_path / "data"))
    c = TestClient(app)
    lib = c.post("/api/libraries", json={"name": "OS", "kind": "folder", "path": str(opensong_dir)}).json()
    c.lib = lib["id"]
    return c


def test_local_songs_and_sets(local_client, opensong_dir):
    c, lib = local_client, local_client.lib
    songs = c.get(f"/api/libraries/{lib}/songs").json()
    assert songs[0]["title"] == "10,000 Reasons (Bless The Lord)"
    assert songs[0]["last_set"] == "2020-01-05" and songs[0]["recency"] == 1.0
    sid = songs[0]["id"]
    song = c.get(f"/api/libraries/{lib}/songs/{sid}").json()
    assert song["key"] == "D" and song["sections"][0]["label"] == "Chorus 1"
    assert song["lyrics_sections"][0]["lines"][0]["segments"][0]["lyric"] == "Bless the Lord O my soul O my soul"

    r = c.post(f"/api/libraries/{lib}/sets", json={"name": "2026-11-08", "items": [{"song_id": sid, "key": "G"}]})
    assert r.status_code == 201
    xml = (opensong_dir / "Sets" / "2026-11-08").read_text()
    assert 'name="10,000 Reasons (Bless The Lord)"' in xml and 'key="G"' in xml
    sets = c.get(f"/api/libraries/{lib}/sets").json()
    assert [s["name"] for s in sets] == ["2026-11-08", "2020-01-05"]
    got = c.get(f"/api/libraries/{lib}/sets/2026-11-08").json()
    assert got["items"] == [{"song_id": sid, "name": "10,000 Reasons (Bless The Lord)", "key": "G", "type": "song"}]


def test_edit_song_keeps_untouched_lyrics(local_client):
    c, lib = local_client, local_client.lib
    sid = c.get(f"/api/libraries/{lib}/songs").json()[0]["id"]
    song = c.get(f"/api/libraries/{lib}/songs/{sid}").json()
    fields = (
        "title",
        "author",
        "copyright",
        "ccli",
        "key",
        "tempo",
        "time_sig",
        "capo",
        "link_youtube",
        "notes",
        "lyrics",
    )
    body = {k: song[k] for k in fields}
    body["tempo"] = "75"
    r = c.put(f"/api/libraries/{lib}/songs/{sid}", json=body)
    assert r.status_code == 200 and r.json()["tempo"] == "75"
    assert r.json()["lyrics"] == song["lyrics"]


def test_export_opensong_and_chordpro(local_client):
    c, lib = local_client, local_client.lib
    sid = c.get(f"/api/libraries/{lib}/songs").json()[0]["id"]
    r = c.get(f"/api/libraries/{lib}/songs/{sid}/export", params={"format": "chordpro", "key": "G"})
    assert r.status_code == 200 and "{key: G}" in r.text and "[C]Lord" in r.text
    r = c.post(f"/api/libraries/{lib}/export", json={"format": "opensong", "all": True})
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "Songs/10,000 Reasons (Bless The Lord)" in names and "Sets/2020-01-05" in names

    r = c.get(f"/api/libraries/{lib}/songs/{sid}/export", params={"format": "text"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert "filename*=UTF-8''10%2C000%20Reasons%20%28Bless%20The%20Lord%29.txt" in r.headers["content-disposition"]
    assert "Bless the Lord O my soul" in r.text
    r = c.post(f"/api/libraries/{lib}/export", json={"format": "text", "set_id": "2020-01-05"})
    assert r.headers["content-type"].startswith("text/plain") and "Chorus 1" in r.text


def _viewer_data(html: str) -> dict:
    blob = html.split('<script id="redlark-data" type="application/json">', 1)[1].split("</script>", 1)[0]
    return json.loads(blob)


def test_export_html_carries_chord_color(local_client, monkeypatch):
    from redlark.render import html_export

    # The real viewer is the built frontend; a bare page with the data slot is enough here.
    monkeypatch.setattr(html_export, "viewer_template", lambda: f"<title>Redlark</title>{html_export.DATA_MARKER}")
    c, lib = local_client, local_client.lib
    sid = c.get(f"/api/libraries/{lib}/songs").json()[0]["id"]

    r = c.get(f"/api/libraries/{lib}/songs/{sid}/export", params={"format": "html"})
    assert _viewer_data(r.text)["highlight_chords"] is False
    r = c.get(f"/api/libraries/{lib}/songs/{sid}/export", params={"format": "html", "highlight_chords": "true"})
    assert _viewer_data(r.text)["highlight_chords"] is True

    body = {"format": "html", "set_id": "2020-01-05", "print_layout": True, "highlight_chords": True}
    data = _viewer_data(c.post(f"/api/libraries/{lib}/export", json=body).text)
    assert data["highlight_chords"] is True and data["print"] is True
    body = {"format": "html", "items": [{"song_id": sid, "key": "G"}], "combine": True}
    assert _viewer_data(c.post(f"/api/libraries/{lib}/export", json=body).text)["highlight_chords"] is False

    # Settings > Colors and Chord color: chords in the chosen colors, light and dark.
    params = {"format": "html", "highlight_chords": "true", "chord_color": "#B8323F", "chord_color_dark": "#d68489"}
    data = _viewer_data(c.get(f"/api/libraries/{lib}/songs/{sid}/export", params=params).text)
    assert (data["chord_color"], data["chord_color_dark"]) == ("#b8323f", "#d68489")
    body = {"format": "html", "set_id": "2020-01-05", "highlight_chords": True, "chord_color": "#c0392b"}
    data = _viewer_data(c.post(f"/api/libraries/{lib}/export", json=body).text)
    assert (data["chord_color"], data["chord_color_dark"]) == ("#c0392b", "#c0392b")
    plain = {"format": "html", "set_id": "2020-01-05"}
    assert "chord_color" not in _viewer_data(c.post(f"/api/libraries/{lib}/export", json=plain).text)
    # Only colors get through, nothing that could change the page.
    bad = {"format": "html", "set_id": "2020-01-05", "chord_color": "red;}</style>"}
    assert c.post(f"/api/libraries/{lib}/export", json=bad).status_code == 422
    params = {"format": "html", "chord_color": "url(x)"}
    assert c.get(f"/api/libraries/{lib}/songs/{sid}/export", params=params).status_code == 422


def test_import_chordpro(local_client, fixtures, opensong_dir):
    c, lib = local_client, local_client.lib
    files = {"files": ("Simple.cho", (fixtures / "songs" / "Simple.cho").read_bytes())}
    prev = c.post(f"/api/libraries/{lib}/import", files=files, data={"commit": "false"}).json()
    assert prev["items"][0]["title"] == "Simple Song" and prev["items"][0]["existing_id"] is None
    res = c.post(f"/api/libraries/{lib}/import", files=files, data={"commit": "true"}).json()
    assert res["songs"] == 1
    assert (opensong_dir / "Songs" / "Simple Song").exists()


def test_server_auth_and_roles(tmp_path):
    app = create_app(Settings(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True))
    owner = TestClient(app)
    assert owner.get("/api/libraries").status_code == 401
    r = owner.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1", "library_name": "Church"})
    assert r.status_code == 201
    lib = owner.get("/api/libraries").json()[0]
    assert lib["name"] == "Church" and lib["role"] == "owner"
    r = owner.post(
        f"/api/libraries/{lib['id']}/songs", json={"title": "Test", "key": "G", "lyrics": "[V1]\n.G\n Hello"}
    )
    assert r.status_code == 201
    owner.post(
        f"/api/libraries/{lib['id']}/members", json={"email": "b@x.org", "password": "password2", "role": "viewer"}
    )

    viewer = TestClient(app)
    assert viewer.post("/api/auth/login", json={"email": "b@x.org", "password": "password2"}).status_code == 200
    assert len(viewer.get(f"/api/libraries/{lib['id']}/songs").json()) == 1
    assert viewer.post(f"/api/libraries/{lib['id']}/songs", json={"title": "Nope"}).status_code == 403
    stranger = TestClient(app)
    stranger.post("/api/auth/signup", json={"email": "c@x.org", "password": "password3"})
    assert stranger.get(f"/api/libraries/{lib['id']}/songs").status_code == 404


def test_set_password_signs_out_and_enforces_length(tmp_path):
    from redlark.auth import set_password
    from redlark.db.session import make_engine, make_sessionmaker

    url = f"sqlite:///{tmp_path / 's.db'}"
    app = create_app(Settings(mode="server", database_url=url, allow_signup=True))
    c = TestClient(app)
    assert c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1"}).status_code == 201
    assert c.get("/api/libraries").status_code == 200

    sessions = make_sessionmaker(make_engine(url))
    with sessions() as db:
        with pytest.raises(ValueError):
            set_password(db, "a@x.org", "short")
        set_password(db, "A@x.org", "a much longer password")
        db.commit()

    assert c.get("/api/libraries").status_code == 401  # old session ended
    fresh = TestClient(app)
    assert fresh.post("/api/auth/login", json={"email": "a@x.org", "password": "password1"}).status_code == 401
    assert (
        fresh.post("/api/auth/login", json={"email": "a@x.org", "password": "a much longer password"}).status_code
        == 200
    )


def test_migrate_adopts_database_made_without_migrations(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from redlark.cli import app as cli
    from redlark.config import get_settings
    from redlark.db.session import create_all, make_engine

    url = f"sqlite:///{tmp_path / 'served.db'}"
    create_all(make_engine(url))  # what `redlark serve` does on SQLite
    monkeypatch.setenv("REDLARK_DATABASE_URL", url)
    get_settings.cache_clear()
    try:
        runner = CliRunner()
        assert runner.invoke(cli, ["migrate"]).exit_code == 1
        assert runner.invoke(cli, ["migrate", "--adopt-existing"]).exit_code == 0
        assert runner.invoke(cli, ["migrate"]).exit_code == 0
    finally:
        get_settings.cache_clear()

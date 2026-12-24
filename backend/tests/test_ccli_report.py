import csv
import io
import shutil
from datetime import date

import pytest
from fastapi.testclient import TestClient

from redlark.app import create_app
from redlark.config import Settings
from redlark.core.ccli_report import CSV_COLUMNS, build_report, report_csv, report_html
from redlark.storage.folder import FolderStore

REASONS = "10,000 Reasons (Bless The Lord)"


def _server(tmp_path):
    app = create_app(
        Settings(
            mode="server",
            database_url=f"sqlite:///{tmp_path / 's.db'}",
            allow_signup=True,
            attachments_dir=tmp_path / "files",
        )
    )
    c = TestClient(app)
    token = c.post("/api/auth/signup", json={"email": "a@x.org", "password": "password1"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    lib = c.get("/api/libraries").json()[0]["id"]
    return c, lib


def _song(c, lib, title, ccli="", author=""):
    body = {"title": title, "ccli": ccli, "author": author, "copyright": f"(c) {title}", "lyrics": "[V1]\n la"}
    return c.post(f"/api/libraries/{lib}/songs", json=body).json()["id"]


def _set(c, lib, name, *song_ids):
    r = c.post(f"/api/libraries/{lib}/sets", json={"name": name, "items": [{"song_id": s} for s in song_ids]})
    assert r.status_code == 201
    return r.json()["id"]


@pytest.fixture
def server(tmp_path):
    c, lib = _server(tmp_path)
    grace = _song(c, lib, "Amazing Grace (My Chains Are Gone)", "4768151", "Chris Tomlin")
    hymn = _song(c, lib, "Be Thou My Vision")  # public domain, no number
    way = _song(c, lib, "Way Maker", "7115744", "Osinachi Kalu Okoro Egbu")
    _set(c, lib, "2026-06-30 Before", grace)
    _set(c, lib, "2026-07-05 Morning", grace, hymn, grace)  # a song twice in one set counts once
    _set(c, lib, "2026-07-05 Evening", way)
    _set(c, lib, "2026-08-02", way, grace)
    _set(c, lib, "2027-01-03 After", hymn)
    _set(c, lib, "Christmas Eve ideas", hymn)
    return c, lib


def test_report_counts_songs_per_set_within_the_range(server):
    c, lib = server
    r = c.get(f"/api/libraries/{lib}/reports/ccli", params={"start": "2026-07-01", "end": "2026-12-31"})
    assert r.status_code == 200
    data = r.json()
    assert (data["start"], data["end"]) == ("2026-07-01", "2026-12-31")
    rows = [(s["ccli"], s["title"], s["uses"], s["dates"]) for s in data["songs"]]
    assert rows == [
        ("4768151", "Amazing Grace (My Chains Are Gone)", 2, ["2026-07-05", "2026-08-02"]),
        ("7115744", "Way Maker", 2, ["2026-07-05", "2026-08-02"]),
        ("", "Be Thou My Vision", 1, ["2026-07-05"]),  # songs without a number come last
    ]
    assert data["songs"][0]["author"] == "Chris Tomlin" and data["songs"][0]["in_library"] is True
    assert data["missing_numbers"] == 1
    assert [(s["date"], s["name"]) for s in data["sets"]] == [
        ("2026-07-05", "2026-07-05 Evening"),
        ("2026-07-05", "2026-07-05 Morning"),
        ("2026-08-02", "2026-08-02"),
    ]
    morning = data["sets"][1]
    assert morning["songs"] == [
        "Amazing Grace (My Chains Are Gone)",
        "Be Thou My Vision",
        "Amazing Grace (My Chains Are Gone)",
    ]
    assert data["undated_sets"] == ["Christmas Eve ideas"]


def test_range_is_inclusive_and_checked(server):
    c, lib = server
    url = f"/api/libraries/{lib}/reports/ccli"
    data = c.get(url, params={"start": "2026-08-02", "end": "2026-08-02"}).json()
    assert [s["name"] for s in data["sets"]] == ["2026-08-02"]
    assert c.get(url, params={"start": "2026-09-01", "end": "2026-08-01"}).status_code == 400
    assert c.get(url, params={"start": "not a date", "end": "2026-08-01"}).status_code == 422
    empty = c.get(url, params={"start": "2025-01-01", "end": "2025-12-31"}).json()
    assert empty["songs"] == [] and empty["sets"] == []


def test_csv_download(server):
    c, lib = server
    r = c.get(
        f"/api/libraries/{lib}/reports/ccli", params={"start": "2026-07-01", "end": "2026-12-31", "format": "csv"}
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "filename*=UTF-8''CCLI%20report%202026-07-01%20to%202026-12-31.csv" in r.headers["content-disposition"]
    text = r.content.decode("utf-8")
    assert text.startswith("\ufeff")
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    assert rows[0] == CSV_COLUMNS
    assert rows[1] == [
        "4768151",
        "Amazing Grace (My Chains Are Gone)",
        "Chris Tomlin",
        "(c) Amazing Grace (My Chains Are Gone)",
        "2",
        "2",
        "2026-07-05; 2026-08-02",
    ]
    assert rows[3][0] == "" and rows[3][1] == "Be Thou My Vision"


def test_printable_html(server):
    c, lib = server
    r = c.get(
        f"/api/libraries/{lib}/reports/ccli",
        params={"start": "2026-07-01", "end": "2026-12-31", "format": "html", "name": "Grace <Church>"},
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    page = r.text
    assert "CCLI song report: Jul 1, 2026 to Dec 31, 2026" in page
    assert "Grace &lt;Church&gt;: 3 songs in 3 sets" in page
    assert "Songs without a CCLI number (1)" in page and "Sets without a date (1)" in page
    assert "Christmas Eve ideas" in page and "__REDLARK_READY__" in page


def test_viewers_can_run_the_report_but_strangers_cannot(server, tmp_path):
    c, lib = server
    c.post(f"/api/libraries/{lib}/members", json={"email": "v@x.org", "role": "viewer", "password": "password1"})
    viewer = TestClient(c.app)
    token = viewer.post("/api/auth/login", json={"email": "v@x.org", "password": "password1"}).json()["token"]
    viewer.headers["Authorization"] = f"Bearer {token}"
    params = {"start": "2026-07-01", "end": "2026-12-31"}
    assert viewer.get(f"/api/libraries/{lib}/reports/ccli", params=params).status_code == 200
    anon = TestClient(c.app)
    assert anon.get(f"/api/libraries/{lib}/reports/ccli", params=params).status_code == 401


def test_folder_library_and_songs_missing_from_it(tmp_path, fixtures):
    root = tmp_path / "OpenSong"
    (root / "Songs").mkdir(parents=True)
    (root / "Sets").mkdir()
    shutil.copy(fixtures / "songs" / REASONS, root / "Songs")
    (root / "Sets" / "2026-11-08").write_text(
        f'<set><slide_groups><slide_group name="{REASONS}" type="song" path="/"/>'
        '<slide_group name="Welcome" type="custom"/>'
        '<slide_group name="Deleted Song" type="song" path="/"/></slide_groups></set>'
    )
    store = FolderStore(root)
    report = build_report(store, date(2026, 11, 1), date(2026, 11, 30))
    assert [(s.title, s.ccli, s.in_library) for s in report.songs] == [
        (REASONS, "6016351", True),
        ("Deleted Song", "", False),
    ]
    assert report.sets[0].songs == [REASONS, "Deleted Song"]  # the custom slide isn't a song
    assert "Deleted Song <span class='muted'>(not in library)</span>" in report_html(report)
    assert report_csv(report).count("\r\n") == 3

"""Take screenshots of Redlark's main screens for pull request review.

Starts the hosted app (server mode, a throwaway SQLite database) with sample songs, a set,
people and teams, then captures each screen with Playwright's Chromium. The frontend must be
built first (``npm run build`` in frontend/).

    uv run playwright install chromium
    uv run python scripts/screenshots.py OUT_DIR [--changed FILE] [--pr-body FILE] [--seed-only]

``--changed FILE`` takes a list of changed paths (one per line, from the repository root) and
captures only the screens that show one of them, so a pull request gets pictures of what it
changed and not the whole app. Without it, every screen is captured.
``--pr-body FILE`` takes the pull request's description. A line in it such as
``Screens: header, fit`` captures just those screens (names in SCREENS below), for a change to a
shared file that would otherwise picture screens that look the same as before. ``Screens: none``
captures nothing, for a change that doesn't alter any screen.
``--seed-only`` starts the app and loads the sample data without a browser (to check the data).
Writes OUT_DIR/*.png and OUT_DIR/index.md (one line per picture: file name and caption).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

EMAIL = "alex@example.org"
# A site admin, made with `redlark create-user --admin` the way a real server gets its first one.
ADMIN_EMAIL = "sky@example.org"
PASSWORD = "sample-password"
NARROW_PHONE_WIDTH = 360
SET_NAME = "2027-01-03"

AMAZING_GRACE = (
    "[V1]\n.G         C        G\n Amazing grace, how sweet the sound\n.G                  D\n That saved a wretch like me\n.G          C       G\n I once was lost, but now am found\n.G          D       G\n Was blind, but now I see\n"
    "[V2]\n.G         C        G\n 'Twas grace that taught my heart to fear\n.G                  D\n And grace my fears relieved\n.G          C       G\n How precious did that grace appear\n.G          D       G\n The hour I first believed\n"
    "[V3]\n.G         C        G\n Through many dangers, toils and snares\n.G                  D\n I have already come\n.G          C       G\n 'Tis grace hath brought me safe thus far\n.G          D       G\n And grace will lead me home\n"
    "[V4]\n.G         C        G\n When we've been there ten thousand years\n.G                  D\n Bright shining as the sun\n.G          C       G\n We've no less days to sing God's praise\n.G          D       G\n Than when we'd first begun\n"
)

# Public-domain hymns, so the pictures carry no licensed lyrics.
SONGS = [
    # Four verses, so the song preview pictures show a song too long for one screen at standard size.
    ("Amazing Grace", "John Newton", "G", AMAZING_GRACE),
    ("Be Thou My Vision", "Irish traditional", "D", "[V1]\n.D        G    D\n Be Thou my vision, O Lord of my heart\n"),
    ("Holy, Holy, Holy", "Reginald Heber", "E", "[V1]\n.E    C#m   A    E\n Holy, holy, holy! Lord God Almighty\n"),
    (
        "It Is Well with My Soul",
        "Horatio Spafford",
        "C",
        "[V1]\n.C            F       C\n When peace like a river attendeth my way\n",
    ),
    (
        "Come Thou Fount",
        "Robert Robinson",
        "D",
        "[V1]\n.D                 G       D\n Come, Thou Fount of every blessing\n",
    ),
]

# Tempo, time, capo and copyright on the song the song preview pictures open, so they show where
# those go: the toolbar in the app, the sheet's header and footer when printed or exported.
SAMPLE_DETAILS = {
    # Capo 5 on a song in G: the preview shows D, G and A shapes in the capo chord color.
    "Amazing Grace": {"tempo": "80", "time_sig": "3/4", "capo": "5", "copyright": "Public domain"},
}

MEMBERS = [
    ("sam@example.org", "Sam Lee", "editor"),
    ("jordan@example.org", "Jordan Park", "editor"),
    ("riley@example.org", "Riley Chen", "viewer"),
]
GUESTS = ["Guest drummer", "Morgan (sound)"]
SAMPLE_FEEDBACK = [
    ("sam@example.org", "bug", "The capo picker closed when I scrolled the song on my phone."),
    ("jordan@example.org", "question", "Can a viewer see sets from other libraries in our church?"),
]
# Made-up CCLI numbers for the song usage report picture; the last two songs are left without one.
SAMPLE_CCLI = ["1000001", "1000002", "1000003"]
REPORT_RANGE = ("2026-12-01", "2027-01-31")
# Tags on the sample songs, by title, for the search pictures.
SAMPLE_TAGS = {
    "Amazing Grace": ["Hymn", "Grace"],
    "Be Thou My Vision": ["Hymn", "Morning"],
    "Holy, Holy, Holy": ["Hymn", "Worship"],
    "Come Thou Fount": ["Hymn"],
}
# Songs in the second library ("Youth ministry"), so searching all libraries finds songs in both.
YOUTH_SONGS = [
    ("Amazing Grace", "John Newton", "G", AMAZING_GRACE, ["Hymn", "Acoustic"]),
    ("This Little Light of Mine", "Traditional", "G", "[V1]\n.G\n This little light of mine\n", ["Upbeat", "Kids"]),
    (
        "Joyful, Joyful, We Adore Thee",
        "Henry van Dyke",
        "G",
        "[V1]\n.G    C    G\n Joyful, joyful, we adore Thee\n",
        ["Hymn", "Upbeat"],
    ),
]


# Which files each screen shows, so a pull request only gets pictures of the screens it changes.
# A path ending in "/" covers everything under it. A change to a file in EVERY_SCREEN shows all.
EVERY_SCREEN = (
    "frontend/src/styles/",
    "frontend/src/App.vue",
    "frontend/src/main.ts",
    "frontend/src/components/NavHeader.vue",
    "frontend/src/components/Icon.vue",
    "frontend/index.html",
    "frontend/package-lock.json",
)
SET_VIEW = (
    "frontend/src/views/HomeView.vue",
    "frontend/src/components/SetPanel.vue",
    "frontend/src/components/TeamPanel.vue",
    "frontend/src/components/SongList.vue",
    "frontend/src/components/LibrarySelect.vue",
    "frontend/src/stores/set.ts",
    "frontend/src/lib/setName.ts",
)
SONG_VIEW = (
    "frontend/src/components/PreviewPanel.vue",
    "frontend/src/components/SongSheet.vue",
    "frontend/src/components/SongToolbar.vue",
    "frontend/src/lib/swipe.ts",
    "frontend/src/lib/fit.ts",
    "frontend/src/lib/capo.ts",
    "frontend/src/stores/preview.ts",
)
# Colors and Chord color (Settings): another theme in light and dark, custom colors, a printed page.
COLORS = (
    "frontend/src/lib/colors.ts",
    "frontend/src/lib/chordColor.ts",
    "frontend/src/components/SongSheet.vue",
    "frontend/standalone/",
    "backend/redlark/render/html_export.py",
)
SETTINGS_PAGE = ("frontend/src/views/SettingsView.vue",)
# Log in, sign up, "Forgot password?" and the pages opened from emailed links (shown with email on).
LOGIN_PAGE = ("frontend/src/views/LoginView.vue",)
TEAMS_PAGE = ("frontend/src/views/OrgView.vue",)
LIBRARY_PAGE = ("frontend/src/views/LibraryView.vue", "frontend/src/components/LibrarySelect.vue")
SEARCH = (
    "frontend/src/components/SongList.vue",
    "frontend/src/components/LibrarySelect.vue",
    "frontend/src/lib/search.ts",
    "frontend/src/lib/tags.ts",
)
# Libraries page, with This device (where files are kept) and Import / Export at the bottom; also
# pictures a big import, to show its list scrolling, and This device with a storage folder picked.
LIBRARIES_PAGE = (
    "frontend/src/views/LibrariesView.vue",
    "frontend/src/components/ImportExport.vue",
    "frontend/src/components/LibrarySelect.vue",
    "frontend/src/components/StorageFolder.vue",
)
# Copying a library into another organization, from the Libraries page.
LIBRARY_COPY = (
    "frontend/src/components/LibraryCopy.vue",
    "backend/redlark/library_copy.py",
)
# Deleting a library from the Libraries page, with its name typed again.
LIBRARY_DELETE = ("frontend/src/components/LibraryDelete.vue",)
# A set with songs from more than one library ("All libraries"), before and after saving it.
MIXED_SET = (
    "frontend/src/stores/set.ts",
    "frontend/src/components/SetPanel.vue",
    "frontend/src/components/SongList.vue",
    "frontend/src/lib/unsavedSet.ts",
    "backend/redlark/api/library.py",
)
REPORTS_PAGE = (
    "frontend/src/components/LibrarySelect.vue",
    "frontend/src/views/ReportsView.vue",
    "frontend/src/components/UsageReport.vue",
    "frontend/src/lib/reports.ts",
    "backend/redlark/core/usage_report.py",
    "backend/redlark/api/reports.py",
)
# The Admin page (site admins only): accounts and organizations, and the new account form.
ADMIN_PAGE = ("frontend/src/views/AdminView.vue", "backend/redlark/api/admin.py", "backend/redlark/admin.py")
# The set being built but not saved, kept on the device through a refresh.
UNSAVED_SET = ("frontend/src/lib/unsavedSet.ts", "frontend/src/stores/set.ts")
# The saved set last open, opened again after a refresh.
LAST_SET = ("frontend/src/lib/lastSet.ts", "frontend/src/stores/set.ts", "frontend/src/stores/app.ts")


HEADER = ("frontend/src/components/NavHeader.vue",)
# The A to Z bar down the side of the song list, on a long list.
ALPHABET = (
    "frontend/src/components/AlphabetBar.vue",
    "frontend/src/lib/alphabet.ts",
    "frontend/src/components/SongList.vue",
)
# The right end of each song row in the song list: the recent-set dot, and the + on hover.
ROW_END = ("frontend/src/components/SongList.vue",)
# The bar above a set's song (position in the set and the title), with short and long titles.
SET_NAV = ("frontend/src/components/PreviewPanel.vue",)
# Titles long enough to fill that bar on a phone, given to the set's songs in those pictures only.
LONG_SET_TITLES = {
    "Holy, Holy, Holy": "Come Behold The Wondrous Mystery",
    "It Is Well with My Soul": "O Come All Ye Faithful (Adeste Fideles) with the Gloria Chorus",
}
# Full screen's list of the set's songs, opened by its button and by a swipe in from the left edge.
SET_DRAWER = ("frontend/src/components/SetDrawer.vue", "frontend/src/lib/edgeSwipe.ts")
# Bluetooth page turners: Settings > Page turner (a pedal's key learned and tried), and on a phone a
# song from the set turned a page at a time with Page Down, then on to the next song and back.
PAGE_TURNER = ("frontend/src/lib/pageTurner.ts", "frontend/src/components/PageTurnerSetting.vue")
# What's new: the dot on the menu for changes not seen yet, and the page (from CHANGELOG.md).
WHATS_NEW = ("CHANGELOG.md", "frontend/src/views/WhatsNewView.vue", "frontend/src/lib/whatsNew.ts")
# Send feedback from the menu, and the site admins' Feedback inbox.
FEEDBACK = (
    "frontend/src/components/FeedbackDialog.vue",
    "frontend/src/views/FeedbackView.vue",
    "frontend/src/lib/feedback.ts",
    "backend/redlark/api/feedback.py",
)

# The Privacy policy and Terms of use pages, as someone sees them before signing in, and the line
# about them under Create an account.
LEGAL_PAGES = ("frontend/src/views/LegalView.vue", "frontend/src/lib/legal.ts", "frontend/src/views/LoginView.vue")
# The Account page (from the top bar's menu): name, email (and changing it, with the page the emailed
# link opens), password, devices and Delete my account, for an owner it's blocked for and for someone
# it isn't.
ACCOUNT = ("frontend/src/views/AccountView.vue", "frontend/src/components/DeleteAccount.vue")
# Someone with a library of their own, to picture deleting an account that takes a library with it.
SOLO = ("casey@example.org", "Casey Morgan", "Home group")
# The welcome above a new account's song list, with its sample song, and Import that it points to.
# Casey's library keeps the sample song sign-up adds; the other sample libraries leave it out.
WELCOME = (
    "frontend/src/components/WelcomeCard.vue",
    "frontend/src/lib/welcome.ts",
    "backend/redlark/welcome.py",
)
# Adding someone without an account when email is set up: no starting password, an emailed invite,
# and the page its link opens to choose their own password.
INVITE = ("frontend/src/views/LibraryView.vue", "frontend/src/views/OrgView.vue")
# The organization picker beside the profile circle, there only for someone in more than one: Alex is
# also in Riverside Church (added by its owner). Switching to it, and the Organizations page (from the
# menu) for renaming, leaving, deleting and making one.
ORG_SWITCHER = (
    "frontend/src/components/OrgSwitcher.vue",
    "frontend/src/views/OrganizationsView.vue",
    "frontend/src/stores/app.ts",
    "frontend/src/views/OrgView.vue",
    "backend/redlark/api/orgs.py",
    "backend/redlark/orgs.py",
)
# Another church Alex belongs to: its owner, the owner's name, and its library's songs.
RIVERSIDE = ("lee@example.org", "Lee Brooks", "Riverside Church")
RIVERSIDE_SONGS = [
    ("Be Thou My Vision", "Irish traditional", "D", "[V1]\n.D        G    D\n Be Thou my vision, O Lord of my heart\n"),
    ("Come Thou Fount", "Robert Robinson", "D", "[V1]\n.D                 G       D\n Come, Thou Fount of every blessing\n"),
    ("Holy, Holy, Holy", "Reginald Heber", "E", "[V1]\n.E    C#m   A    E\n Holy, holy, holy! Lord God Almighty\n"),
]
# Forgot password? at an address Amazon SES reported as bouncing, which Redlark no longer emails.
BLOCKED_EMAIL = ("backend/redlark/suppressions.py",)
# Addresses on the Admin page's blocked list, as SES bounce and complaint reports would leave them.
SAMPLE_BLOCKED = [
    ("old.address@example.org", "bounce", "Permanent/General: smtp; 550 5.1.1 user unknown", "2026-12-27 18:20:00"),
    ("jordan.p@example.net", "complaint", "abuse", "2026-12-28 21:05:00"),
]

# Each group of pictures by name, with the files it shows. "song" is the standard layout and Fit;
# "fit" is Fit alone, picked only by name, for a change that leaves the standard layout as it was.
SCREENS: dict[str, tuple[str, ...]] = {
    "header": HEADER,
    "set": SET_VIEW,
    "search": SEARCH,
    "alphabet": ALPHABET,
    "rowend": ROW_END,
    "mixed": MIXED_SET,
    "unsaved": UNSAVED_SET,
    "lastset": LAST_SET,
    "swipe": SONG_VIEW,
    "song": SONG_VIEW,
    "fit": (),
    "drawer": SET_DRAWER,
    "titlebar": SET_NAV,
    "colors": COLORS,
    "settings": SETTINGS_PAGE,
    "teams": TEAMS_PAGE,
    "library": LIBRARY_PAGE,
    "libraries": LIBRARIES_PAGE,
    "copy": LIBRARY_COPY,
    "delete": LIBRARY_DELETE,
    "reports": REPORTS_PAGE,
    "whatsnew": WHATS_NEW,
    "feedback": FEEDBACK,
    "admin": ADMIN_PAGE,
    "login": LOGIN_PAGE,
    "legal": LEGAL_PAGES,
    "account": ACCOUNT,
    "welcome": WELCOME,
    "blocked": BLOCKED_EMAIL,
    "invite": INVITE,
    "orgs": ORG_SWITCHER,
    "pageturner": PAGE_TURNER,
}


def _covers(sources: tuple[str, ...], path: str) -> bool:
    return any(path == s or (s.endswith("/") and path.startswith(s)) for s in sources)


def screens_named(pr_body: str) -> set[str] | None:
    """The screen names on a "Screens:" line of a pull request description, if it has one."""
    for line in pr_body.splitlines():
        head, sep, rest = line.strip().strip("*_").partition(":")
        if sep and head.strip().strip("*_").lower() == "screens":
            if rest.strip().strip("`*_ ").lower() == "none":
                return set()  # nothing on screen changed (a server-only change, for example)
            names = {n.strip().strip("`*_ ").lower() for n in rest.split(",")}
            names = {n for n in names if n in SCREENS}
            if names:
                return names
    return None


def screen_filter(changed: list[str] | None, named: set[str] | None = None):
    """A test, by screen name, for which screens to capture: the named ones, all of them, or those
    showing a changed file."""
    if named is not None:
        return lambda name: name in named
    if changed is None or any(_covers(EVERY_SCREEN, p) for p in changed):
        return lambda name: name != "fit"  # "song" already has the Fit pictures
    return lambda name: any(_covers(SCREENS[name], p) for p in changed)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(workdir: Path) -> tuple[subprocess.Popen, str]:
    port = _free_port()
    env = {
        **os.environ,
        "REDLARK_MODE": "server",
        "REDLARK_DATABASE_URL": f"sqlite:///{workdir / 'screens.db'}",
        "REDLARK_ALLOW_SIGNUP": "true",
        "REDLARK_ATTACHMENTS_DIR": str(workdir / "attachments"),
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "redlark.app:create_app", "--factory", "--port", str(port)],
        env=env,
        cwd=Path(__file__).resolve().parents[1],
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{base}/api/info", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            pass
        if proc.poll() is not None:
            raise SystemExit("The Redlark server stopped while starting")
        time.sleep(0.2)
    proc.terminate()
    raise SystemExit("The Redlark server didn't start")


def _ok(r: httpx.Response) -> dict:
    if r.status_code >= 400:
        raise SystemExit(f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text}")
    return r.json() if r.content else {}


def seed(base: str) -> None:
    solo = httpx.Client(base_url=base, timeout=30)
    email, name, library = SOLO
    _ok(solo.post("/api/auth/signup", json={"email": email, "password": PASSWORD, "name": name, "library_name": library}))
    c = httpx.Client(base_url=base, timeout=30)
    _ok(
        c.post(
            "/api/auth/signup",
            json={"email": EMAIL, "password": PASSWORD, "name": "Alex Rivera", "library_name": "Grace Church"},
        )
    )
    lib = _ok(c.get("/api/libraries"))[0]
    lib_id, org_id = lib["id"], lib.get("org_id")
    # Sign-up starts a library with a sample song; Grace Church has songs of its own instead.
    for song in _ok(c.get(f"/api/libraries/{lib_id}/songs")):
        _ok(c.delete(f"/api/libraries/{lib_id}/songs/{song['id']}"))
    song_ids = []
    for i, (title, author, key, lyrics) in enumerate(SONGS):
        ccli = SAMPLE_CCLI[i] if i < len(SAMPLE_CCLI) else ""
        song_ids.append(
            _ok(
                c.post(
                    f"/api/libraries/{lib_id}/songs",
                    json={
                        "title": title,
                        "author": author,
                        "key": key,
                        "ccli": ccli,
                        "lyrics": lyrics,
                        "tags": SAMPLE_TAGS.get(title, []),
                        **SAMPLE_DETAILS.get(title, {}),
                    },
                )
            )["id"]
        )
    items = [{"song_id": sid, "key": SONGS[i][2]} for i, sid in enumerate(song_ids[:4])]
    _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": "2026-12-20", "items": [items[1], items[3]]}))
    _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": "2026-12-27", "items": items[:3]}))
    last = {"song_id": song_ids[4], "key": SONGS[4][2]}
    _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": "Easter ideas", "items": [last]}))
    # A set renamed from its date: the list shows the date beside it.
    christmas = {"name": "Christmas Eve candlelight", "date": "2026-12-24", "items": [items[0], items[2]]}
    _ok(c.post(f"/api/libraries/{lib_id}/sets", json=christmas))
    set_id = _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": SET_NAME, "items": items}))["id"]
    for email, name, role in MEMBERS:
        _ok(
            c.post(
                f"/api/libraries/{lib_id}/members",
                json={"email": email, "name": name, "role": role, "password": PASSWORD},
            )
        )
    # Feedback from two of them, for the admins' Feedback inbox.
    for email, kind, message in SAMPLE_FEEDBACK:
        member = httpx.Client(base_url=base, timeout=30)
        _ok(member.post("/api/auth/login", json={"email": email, "password": PASSWORD}))
        _ok(member.post("/api/feedback", json={"kind": kind, "message": message, "page": "/sets", "app_version": "2.0.0a1"}))
    # A second library, so the pictures show the library picker on the pages that have one.
    youth = _ok(c.post("/api/libraries", json={"name": "Youth ministry", "org_id": org_id or ""}))
    for title, author, key, lyrics, tags in YOUTH_SONGS:
        _ok(
            c.post(
                f"/api/libraries/{youth['id']}/songs",
                json={"title": title, "author": author, "key": key, "lyrics": lyrics, "tags": tags},
            )
        )
    if not org_id:  # a version of Redlark without organizations
        return
    _ok(c.patch(f"/api/orgs/{org_id}", json={"name": "Grace Church"}))
    for g in GUESTS:
        _ok(c.post(f"/api/orgs/{org_id}/people", json={"name": g}))
    people = {p["name"]: p["id"] for p in _ok(c.get(f"/api/orgs/{org_id}/people"))}
    sunday = _ok(
        c.post(
            f"/api/orgs/{org_id}/teams",
            json={
                "name": "Sunday band",
                "person_ids": [people[n] for n in ("Alex Rivera", "Sam Lee", "Jordan Park", "Guest drummer")],
            },
        )
    )
    _ok(
        c.post(
            f"/api/orgs/{org_id}/teams",
            json={"name": "Youth band", "person_ids": [people[n] for n in ("Jordan Park", "Riley Chen")]},
        )
    )
    # This week: the Sunday band, without Jordan, plus Morgan on sound.
    roster = [people[n] for n in ("Alex Rivera", "Sam Lee", "Guest drummer", "Morgan (sound)")]
    _ok(c.put(f"/api/libraries/{lib_id}/sets/{set_id}/roster", json={"team_id": sunday["id"], "person_ids": roster}))
    seed_riverside(base)


def seed_riverside(base: str) -> None:
    """A second church Alex belongs to, whose owner added Alex to it and to its library. It sorts after
    Grace Church, so the app still opens in Grace Church for every other picture."""
    email, name, org_name = RIVERSIDE
    lee = httpx.Client(base_url=base, timeout=30)
    _ok(lee.post("/api/auth/signup", json={"email": email, "password": PASSWORD, "name": name, "library_name": "Riverside songs"}))
    org_id = _ok(lee.get("/api/orgs"))[0]["id"]
    _ok(lee.patch(f"/api/orgs/{org_id}", json={"name": org_name}))
    lib_id = _ok(lee.get("/api/libraries"))[0]["id"]
    for song in _ok(lee.get(f"/api/libraries/{lib_id}/songs")):
        _ok(lee.delete(f"/api/libraries/{lib_id}/songs/{song['id']}"))
    for title, author, key, lyrics in RIVERSIDE_SONGS:
        _ok(lee.post(f"/api/libraries/{lib_id}/songs", json={"title": title, "author": author, "key": key, "lyrics": lyrics}))
    _ok(lee.post(f"/api/orgs/{org_id}/members", json={"email": EMAIL, "role": "member"}))
    _ok(lee.post(f"/api/libraries/{lib_id}/members", json={"email": EMAIL, "role": "editor"}))


def make_admin(db_path: Path, email: str) -> None:
    """A site admin, to picture the Feedback inbox (sign-up can't make one)."""
    import sqlite3

    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE users SET is_admin = 1 WHERE email = ?", (email,))


def seed_admin(base: str, workdir: Path) -> None:
    """A site admin, a second organization made from the Admin page, and an account turned off."""
    env = {**os.environ, "REDLARK_DATABASE_URL": f"sqlite:///{workdir / 'screens.db'}"}
    subprocess.run(
        [sys.executable, "-m", "redlark.cli", "create-user", ADMIN_EMAIL, "--password", PASSWORD, "--name", "Sky Admin"]
        + ["--admin"],
        env=env,
        cwd=Path(__file__).resolve().parents[1],
        check=True,
        capture_output=True,
    )
    c = httpx.Client(base_url=base, timeout=30)
    _ok(c.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD}))
    _ok(
        c.post(
            "/api/admin/users",
            json={
                "email": "pat@example.org",
                "name": "Pat Morgan",
                "password": PASSWORD,
                "org_name": "Hope Fellowship",
                "library_name": "Hope songs",
            },
        )
    )
    riley = next(u for u in _ok(c.get("/api/admin/users")) if u["email"] == "riley@example.org")
    _ok(c.patch(f"/api/admin/users/{riley['id']}", json={"disabled": True}))
    # Addresses SES reported, for the Admin page's blocked list (the sample server gets no reports).
    import sqlite3

    with sqlite3.connect(workdir / "screens.db") as conn:
        conn.executemany(
            "INSERT INTO email_suppressions (email, reason, detail, created_at) VALUES (?, ?, ?, ?)",
            SAMPLE_BLOCKED,
        )


def admin_page(ctx, base: str, label: str, mobile: bool, snap) -> None:
    """The Admin page, signed in as a site admin, and the new account form (desktop)."""
    page = ctx.new_page()
    size = page.viewport_size
    page.set_viewport_size({"width": size["width"], "height": 2200 if mobile else 1500})
    page.goto(f"{base}/login")
    page.get_by_label("Email").fill(ADMIN_EMAIL)
    page.get_by_label("Password").fill(PASSWORD)
    page.keyboard.press("Enter")
    page.wait_for_url(lambda u: "/login" not in u)
    page.goto(f"{base}/admin")
    page.locator(".admin-orgs li", has_text="Hope Fellowship").wait_for()
    snap(page, f"{label}-admin.png", f"Admin page: every account and organization ({label})")
    page.locator("#admin-new-account").click()
    page.locator("#admin-email").fill("jamie@example.org")
    page.locator("#admin-name").fill("Jamie Ortiz")
    page.locator("#admin-password").fill("welcome-2027")
    page.locator("#admin-org-name").fill("Riverside Church")
    snap(page.locator(".admin-form"), f"{label}-admin-new-account.png", f"Admin page: a new account ({label})")
    page.locator(".admin-blocked li", has_text=SAMPLE_BLOCKED[0][0]).scroll_into_view_if_needed()
    snap(
        page.locator(".admin-blocked"),
        f"{label}-admin-blocked.png",
        f"Admin page: blocked email addresses, with Allow again ({label})",
    )
    if mobile:
        page.set_viewport_size(size)
        page.goto(f"{base}/")
        page.locator("#profile-icon").tap()
        page.wait_for_timeout(300)
        if not page.locator("#profile.open").count():
            page.locator("#profile-icon").dispatch_event("mouseenter")
        page.locator("#admin-button").wait_for()
        snap(page, f"{label}-admin-menu.png", "Admin in the top bar's menu, for site admins only (phone)")
    ctx.close()


def welcome_card(ctx, base: str, label: str, mobile: bool, snap) -> None:
    """A new account's song list: the sample song and the welcome, then Import that it points to."""
    page = ctx.new_page()
    sign_in(page, base, SOLO[0])
    page.goto(f"{base}/")
    page.locator("#welcome-card").wait_for()
    snap(page, f"{label}-welcome.png", f"A new account's library: the sample song and the welcome ({label})")
    page.locator("#welcome-card").get_by_role("link", name="Import your songs").click()
    page.wait_for_url(lambda u: "/libraries" in u)
    page.locator("#import-export").wait_for()
    page.wait_for_timeout(400)
    snap(page, f"{label}-welcome-import.png", f"Import your songs opens Libraries at Import / Export ({label})")
    page.goto(f"{base}/")
    page.locator("#welcome-card").get_by_role("button", name="Close the welcome").click()
    page.locator("#welcome-card").wait_for(state="detached")
    snap(page, f"{label}-welcome-closed.png", f"After closing the welcome: the sample song stays ({label})")
    ctx.close()


def invite_pages(ctx, page, base: str, label: str, mobile: bool, snap) -> None:
    """With email set up: adding a member asks for no password, and the invite link's page."""

    def info(route) -> None:
        data = route.fetch().json()
        route.fulfill(json={**data, "email_enabled": True})

    ctx.route("**/api/info", info)
    try:
        page.goto(f"{base}/library")
        note = page.locator(".member-invite-note")
        note.wait_for()
        snap(page, f"{label}-library-invite.png", f"Adding someone to a library: they get an emailed invite ({label})", full=True)
        page.goto(f"{base}/org")
        page.locator(".member-invite-note").wait_for()
        snap(page, f"{label}-teams-invite.png", f"Adding someone to the organization, with email set up ({label})", full=True)
        page.goto(f"{base}/reset-password?token=sample&invite=1")
        page.get_by_text("Choose a password for your Redlark account").wait_for()
        snap(page.locator(".login-card"), f"{label}-invite-choose-password.png", f"The invite link: choose your own password ({label})")
    finally:
        ctx.unroute_all()


def org_switcher(browser, ctx_opts, page, base: str, label: str, mobile: bool, snap) -> None:
    """The organization picker: Alex's two churches, switching to Riverside Church and back, then the
    Organizations page, with handing Grace Church over and deleting it opened. Also the top bar of
    someone in one organization, which has no picker."""

    def accept(dialog) -> None:
        dialog.accept()  # "Switching organizations clears the set you haven't saved"

    page.on("dialog", accept)
    try:
        page.goto(f"{base}/")
        page.locator("#song-list li.song").first.wait_for()
        button = page.locator("#org-switcher-button")
        menu = page.locator("#org-switcher-menu")
        button.click()
        menu.wait_for()
        snap(page, f"{label}-org-switcher.png", f"The organization picker beside the profile circle: Alex's two churches ({label})")
        menu.locator(".org-switcher-item", has_text=RIVERSIDE[2]).click()
        page.locator("#org-switcher-button", has_text=RIVERSIDE[2]).wait_for()
        page.locator("#song-list li.song", has_text=RIVERSIDE_SONGS[0][0]).wait_for()
        snap(page, f"{label}-org-riverside.png", f"After switching: Riverside Church's library and songs ({label})")
        button.click()
        menu.locator(".org-switcher-item", has_text="Grace Church").click()
        page.locator("#org-switcher-button", has_text="Grace Church").wait_for()
        page.locator("#song-list li.song").first.wait_for()
    finally:
        page.remove_listener("dialog", accept)

    open_menu(page, mobile)
    page.locator("#organizations-button").click()
    page.wait_for_url(lambda u: "/organizations" in u)
    page.locator(".org-card", has_text=RIVERSIDE[2]).wait_for()
    if mobile:
        show_whole_panel(page)
    snap(
        page,
        f"{label}-organizations.png",
        f"Organizations, from the menu: Alex's churches, with rename, leave and delete, and New organization ({label})",
        full=True,
    )
    grace = page.locator('.org-card[data-org="Grace Church"]')
    grace.get_by_role("button", name="Hand over").click()
    grace.locator(".org-card-handover select option", has_text="Sam Lee").wait_for(state="attached")
    grace.locator(".org-card-handover select").select_option(label="Sam Lee (sam@example.org)")
    snap(grace, f"{label}-organizations-handover.png", f"Handing an organization to another member, who becomes its owner ({label})")
    grace.get_by_role("button", name="Delete").click()
    grace.locator(".org-card-delete").wait_for()
    snap(grace, f"{label}-organizations-delete.png", f"Deleting an organization: its name is typed again ({label})")
    if mobile:
        fits_without_sideways_scroll(page, "Organizations page")
        page.set_viewport_size(ctx_opts["viewport"])
        return

    solo = browser.new_context(**ctx_opts)
    spage = solo.new_page()
    sign_in(spage, base, SOLO[0])
    spage.goto(f"{base}/")
    spage.locator("#header").wait_for()
    spage.locator("#song-list li.song").first.wait_for()
    snap(spage.locator("#header"), f"{label}-header-one-org.png", "Someone in one organization: no picker in the top bar (desktop)")
    solo.close()


def blocked_email(ctx, page, base: str, label: str, snap) -> None:
    """Forgot password? for an address SES reported as bouncing: the page says why no email comes."""
    from redlark.suppressions import UNDELIVERABLE

    def info(route) -> None:
        data = route.fetch().json()
        route.fulfill(json={**data, "email_enabled": True, "allow_signup": True})

    ctx.route("**/api/info", info)
    ctx.route("**/api/auth/forgot-password", lambda route: route.fulfill(status=400, json={"detail": UNDELIVERABLE}))
    try:
        card = page.locator(".login-card")
        page.goto(f"{base}/login")
        page.get_by_role("button", name="Forgot password?").click()
        page.get_by_label("Email").fill("old.address@example.org")
        page.get_by_role("button", name="Send reset link").click()
        page.get_by_text("can't send email to that address").wait_for()
        snap(card, f"{label}-forgot-password-blocked.png", f"Forgot password? at an address that bounced ({label})")
    finally:
        ctx.unroute_all()


def capture(base: str, out: Path, want) -> list[tuple[str, str]]:
    from playwright.sync_api import Locator, sync_playwright

    shots: list[tuple[str, str]] = []
    if not any(want(name) for name in SCREENS):
        return shots

    def snap(target, name: str, caption: str, full: bool = False) -> None:
        """Screenshot a page, or just one element when given a locator."""
        page = target.page if isinstance(target, Locator) else target
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(600)  # let panels settle (the set slider animates, the fit layout measures)
        if isinstance(target, Locator):
            target.screenshot(path=str(out / name))
        else:
            page.screenshot(path=str(out / name), full_page=full)
        shots.append((name, caption))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for label, viewport, mobile in (
            ("desktop", {"width": 1366, "height": 860}, False),
            ("phone", {"width": 390, "height": 844}, True),
        ):
            ctx_opts = dict(
                viewport=viewport,
                device_scale_factor=2 if mobile else 1,
                is_mobile=mobile,
                has_touch=mobile,
                color_scheme="light",
            )
            ctx = browser.new_context(**ctx_opts)
            page = ctx.new_page()
            if want("login"):
                account_pages(ctx, page, base, label, mobile, snap)
            if want("legal"):
                legal_pages(page, base, label, mobile, snap)
            if want("blocked"):
                blocked_email(ctx, page, base, label, snap)
            sign_in(page, base, EMAIL)

            if want("header"):
                header_menu(page, base, label, mobile, snap)
            if want("set"):
                page.goto(f"{base}/sets")
                page.locator("#set-list li.set", has_text=SET_NAME).wait_for()
                snap(
                    page.locator("#set"),
                    f"{label}-set-list.png",
                    "Set list: newest first, each set's date with any name of its own in parentheses",
                )
                page.locator("#set-list li.set", has_text="Christmas Eve").click()
                page.locator("#set-name").wait_for()
                snap(page.locator("#set"), f"{label}-set-renamed.png", "A renamed set: its date, then its own name")
                page.goto(f"{base}/sets")
                page.locator("#set-list li.set", has_text=SET_NAME).click()
                page.locator("#set-song-list li.song").first.wait_for()
                page.locator("#team .member").first.wait_for()
                if mobile:
                    snap(page, f"{label}-set.png", "Set tab on a phone, with this week's team")
                else:
                    snap(page, f"{label}-set-team.png", "Songs, the open set and its Team panel (desktop)")

            if want("search"):
                advanced_search(page, base, label, mobile, snap)
            if want("alphabet"):
                alphabet_bar(ctx, page, base, label, mobile, snap)
            if want("rowend"):
                song_row_ends(ctx, page, base, label, mobile, snap)
            if want("mixed"):
                # A different Youth ministry song on each, since the first run copies its song in.
                song, day = (
                    ("Joyful, Joyful, We Adore Thee", "2027-03-14")
                    if mobile
                    else ("This Little Light of Mine", "2027-03-07")
                )
                mixed_set(page, base, label, mobile, snap, song, day)
            if want("unsaved"):
                unsaved_set(page, base, label, mobile, snap)
            if want("lastset"):
                last_set(page, base, label, mobile, snap)

            if mobile and want("swipe"):
                swipe_through_set(ctx, page, base, label, snap)
            if want("song") or want("fit"):
                song_layouts(page, base, label, mobile, snap, standard=want("song"))
            if want("drawer"):
                set_drawer(ctx, page, base, label, mobile, snap)
            if want("pageturner"):
                page_turner(page, base, label, mobile, snap)
            if want("titlebar"):
                set_nav_titles(ctx, page, base, label, mobile, snap)
            if not mobile and want("colors"):
                color_themes(page, base, label, snap)
            if mobile and want("colors"):
                page.evaluate("localStorage.setItem('redlark.colors', JSON.stringify({ theme: 'red' }))")
                page.goto(f"{base}/sets")
                page.locator("#set-list li.set", has_text=SET_NAME).click()
                page.locator("#set-song-list li.song").first.wait_for()
                snap(page, f"{label}-theme-red.png", "The Red theme on a phone: header, tab count and buttons")
                page.evaluate("localStorage.removeItem('redlark.colors')")
            if not mobile and want("settings"):
                page.goto(f"{base}/settings")
                page.get_by_text("Chord color", exact=True).wait_for()
                snap(
                    page.locator(".form-page"),
                    f"{label}-settings.png",
                    "Settings page (desktop)",
                )
                capo_field = page.locator(".panel .field").filter(has=page.locator("#capo-chords-setting"))
                snap(capo_field, f"{label}-settings-capo.png", "Settings > Songs with a capo (desktop)")

            if want("account"):
                account_page(browser, page, base, label, mobile, snap)

            # The Teams and library pages on a phone are taken at 360px wide, a common Android width
            # and narrower than the other phone pictures, so a table that runs off the edge shows.
            narrow = {"width": NARROW_PHONE_WIDTH, "height": viewport["height"]}
            if want("teams"):
                if mobile:
                    page.set_viewport_size(narrow)
                page.goto(f"{base}/org")
                page.get_by_text("Sunday band").first.wait_for()
                if mobile:
                    page.locator("table.people-table td.person-email").first.wait_for()
                    show_whole_panel(page)
                width = f"phone, {NARROW_PHONE_WIDTH}px wide" if mobile else label
                snap(page, f"{label}-teams-page.png", f"Teams page: teams, people and members ({width})", full=True)
                if mobile:
                    fits_without_sideways_scroll(page, "Teams page")
                    page.set_viewport_size(viewport)
                else:
                    page.get_by_role("button", name="Edit").first.click()
                    page.locator(".team-editor").wait_for()
                    snap(page, f"{label}-team-editor.png", "Editing a team (desktop)", full=True)
            if want("library"):
                if mobile:
                    page.set_viewport_size(narrow)
                page.goto(f"{base}/library")
                page.locator("table.people-table td.person-email").first.wait_for()
                if mobile:
                    show_whole_panel(page)
                width = f"phone, {NARROW_PHONE_WIDTH}px wide" if mobile else "desktop"
                snap(
                    page,
                    f"{label}-library.png",
                    f"Who can use a library, opened from the Libraries page ({width})",
                    full=True,
                )
                if mobile:
                    fits_without_sideways_scroll(page, "Library page")
                    page.set_viewport_size(viewport)

            if want("libraries"):
                libraries_page(page, base, label, mobile, snap)
            if want("copy"):
                library_copy(page, base, label, mobile, snap)
            if want("delete"):
                library_delete(page, base, label, mobile, snap)
            if want("whatsnew"):
                whats_new(page, base, label, mobile, snap)
            if want("feedback"):
                feedback(page, base, label, mobile, snap)
            if want("admin"):
                admin_page(browser.new_context(**ctx_opts), base, label, mobile, snap)
            if want("welcome"):
                welcome_card(browser.new_context(**ctx_opts), base, label, mobile, snap)
            if want("invite"):
                invite_pages(ctx, page, base, label, mobile, snap)
            if want("orgs"):
                org_switcher(browser, ctx_opts, page, base, label, mobile, snap)

            if not want("reports"):
                ctx.close()
                continue
            # Song usage report on the Reports page.
            page.goto(f"{base}/reports")
            report = page.locator("section.usage-report")
            report.locator("input[type=date]").nth(0).fill(REPORT_RANGE[0])
            report.locator("input[type=date]").nth(1).fill(REPORT_RANGE[1])
            report.get_by_role("button", name="Show report").click()
            report.locator("table.usage-songs").wait_for()
            for summary in report.locator("details summary").all():
                summary.click()
            snap(page, f"{label}-reports.png", f"Reports page: song usage for Dec 1 to Jan 31 ({label})", full=True)
            ctx.close()
        browser.close()
    return shots


def show_whole_panel(page) -> None:
    """The page scrolls inside its panel, so make the narrow phone window tall enough to show all of
    it, the people tables and the add forms under them included."""
    height = page.locator(".form-page .panel").first.evaluate("el => el.scrollHeight")
    page.set_viewport_size({"width": NARROW_PHONE_WIDTH, "height": min(int(height) + 300, 4000)})


def fits_without_sideways_scroll(page, what: str) -> None:
    """Fail the check if the page's panel is wider than the phone, so its tables need side scrolling."""
    over = page.evaluate(
        "() => [...document.querySelectorAll('.form-page .panel')]"
        ".map(p => p.scrollWidth - p.clientWidth).reduce((a, b) => Math.max(a, b), 0)"
    )
    if over > 1:
        raise SystemExit(f"{what} runs {over}px past the edge of a {NARROW_PHONE_WIDTH}px phone")


def account_pages(ctx, page, base: str, label: str, mobile: bool, snap) -> None:
    """Log in, sign-up and password reset as they look when the server sends email. The sample server
    sends none, so the answers that depend on email are stood in for here."""

    def info(route) -> None:
        data = route.fetch().json()
        route.fulfill(json={**data, "email_enabled": True, "allow_signup": True})

    def answer(status: int, body: dict):
        return lambda route: route.fulfill(status=status, json=body)

    ctx.route("**/api/info", info)
    try:
        card = page.locator(".login-card")
        page.goto(f"{base}/login")
        card.wait_for()
        snap(card, f"{label}-login.png", f"Log in, with Forgot password? when email is set up ({label})")

        page.get_by_role("button", name="Create an account").click()
        page.get_by_label("Email").fill("pat@example.org")
        page.get_by_label("Password").fill("a good password")
        ctx.route("**/api/auth/signup", answer(202, {"verify": True, "email": "pat@example.org"}))
        page.get_by_role("button", name="Create account").click()
        page.get_by_text("Check your email").wait_for()
        snap(card, f"{label}-signup-check-email.png", f"After signing up: confirm your email first ({label})")
        if mobile:
            return

        ctx.route(
            "**/api/auth/login",
            answer(403, {"detail": "Please confirm your email address first. Open the link in the email we sent you."}),
        )
        page.goto(f"{base}/login")
        page.get_by_label("Email").fill("pat@example.org")
        page.get_by_label("Password").fill("a good password")
        page.get_by_role("button", name="Log in").click()
        page.get_by_role("button", name="Send the confirmation email again").wait_for()
        snap(card, f"{label}-login-unconfirmed.png", "Logging in before confirming: send the email again")
        ctx.unroute("**/api/auth/login")

        page.goto(f"{base}/login")
        page.get_by_role("button", name="Forgot password?").click()
        page.get_by_label("Email").fill("pat@example.org")
        snap(card, f"{label}-forgot-password.png", "Forgot password? asks for the account's email")
        ctx.route("**/api/auth/forgot-password", answer(202, {"ok": True}))
        page.get_by_role("button", name="Send reset link").click()
        page.get_by_text("Check your email").wait_for()
        snap(card, f"{label}-forgot-password-sent.png", "After asking for a reset link")

        page.goto(f"{base}/reset-password?token=sample")
        page.get_by_label("New password").wait_for()
        snap(card, f"{label}-reset-password.png", "Choosing a new password from the emailed link")

        page.goto(f"{base}/verify-email?token=used")
        page.get_by_role("button", name="Go to log in").wait_for()
        snap(card, f"{label}-verify-expired.png", "A confirmation link that expired or was already used")
    finally:
        ctx.unroute_all()


IMPORT_COUNT = 30


def sign_in(page, base: str, email: str) -> None:
    page.goto(f"{base}/login")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password").fill(PASSWORD)
    page.keyboard.press("Enter")
    page.wait_for_url(lambda u: "/login" not in u)
    # What's new has been opened, so the menu's dot stays out of every other picture.
    page.evaluate(f"localStorage.setItem('{WHATS_NEW_SEEN}', '999999')")


def legal_pages(page, base: str, label: str, mobile: bool, snap) -> None:
    """Create an account's line about the terms, then the Privacy policy and Terms of use, whole on
    desktop and the top of each on a phone."""
    page.goto(f"{base}/login")
    card = page.locator(".login-card")
    card.get_by_role("button", name="Create an account").click()
    card.locator(".legal-consent").wait_for()
    snap(card, f"{label}-signup-terms.png", f"Create an account: signing up agrees to the terms and privacy policy ({label})")
    size = page.viewport_size
    for path, name, caption in (
        ("privacy", "privacy", "Privacy policy"),
        ("terms", "terms", "Terms of use, with song licensing"),
    ):
        page.goto(f"{base}/{path}")
        page.locator(".legal-page h3").first.wait_for()
        if not mobile:
            # The page scrolls inside its panel, so make the window as tall as the text to show all of it.
            height = page.locator(".legal-page .panel").evaluate("el => el.scrollHeight")
            page.set_viewport_size({"width": size["width"], "height": min(int(height) + 120, 6000)})
        snap(page, f"{label}-{name}.png", f"{caption}, before signing in ({label})")
        page.set_viewport_size(size)


def account_page(browser, page, base: str, label: str, mobile: bool, snap) -> None:
    """The menu's name, email and Account item, the Account page, a password change with a typo in the
    confirmation, changing the sign-in email, then Delete my account: blocked for the sample owner, and
    the confirm step for someone with a library of their own (nothing is deleted or changed: the dialog
    is closed, the form not sent). The sample server sends no email, so the page is shown as it is on a
    server that does, and the answers about an email change are stood in for."""

    def info(route) -> None:
        data = route.fetch().json()
        route.fulfill(json={**data, "email_enabled": True})

    page.context.route("**/api/info", info)
    page.goto(f"{base}/")
    page.locator("#header").wait_for()
    if mobile:
        page.locator("#profile-icon").tap()
        page.wait_for_timeout(300)
        if not page.locator("#profile.open").count():
            page.locator("#profile-icon").dispatch_event("mouseenter")
    else:
        page.locator("#profile-icon").hover()
    page.locator("#account-button").wait_for()
    size = page.viewport_size
    snap(page, f"{label}-account-menu.png", f"The top bar's menu: your name and email, then Account ({label})")
    page.locator("#account-button").click()
    page.wait_for_url(lambda u: u.endswith("/account"))
    page.locator("#device-count").wait_for()
    # The page scrolls inside its panel, so make the window tall enough to show all of it.
    height = page.locator(".account-page .panel").evaluate("el => el.scrollHeight")
    page.set_viewport_size({"width": size["width"], "height": min(int(height) + 120, 3000)})
    snap(page, f"{label}-account.png", f"Account page: details, password, devices and Delete my account ({label})")
    page.locator("#current-password").fill(PASSWORD)
    page.locator("#new-password").fill("a-new-password")
    page.locator("#confirm-password").fill("a-new-pasword")
    page.locator(".account-password .error-text").wait_for()
    snap(page.locator(".account-password"), f"{label}-account-password.png",
         f"Change password, with the confirmation typed differently ({label})")
    page.set_viewport_size(size)
    email_change(page, base, label, snap)
    page.context.unroute("**/api/info")
    page.goto(f"{base}/account")
    page.get_by_role("button", name="Delete my account").click()
    dialog = page.locator(".delete-account-dialog")
    dialog.locator(".delete-blockers").wait_for()
    snap(page, f"{label}-delete-blocked.png", f"Delete my account, blocked for an organization's only owner ({label})")
    dialog.get_by_role("button", name="OK").click()

    other = browser.new_context(
        viewport=page.viewport_size,
        device_scale_factor=2 if mobile else 1,
        is_mobile=mobile,
        has_touch=mobile,
        color_scheme="light",
    )
    solo = other.new_page()
    sign_in(solo, base, SOLO[0])
    solo.goto(f"{base}/account")
    solo.locator(".delete-account").get_by_role("button", name="Delete my account").click()
    dialog = solo.locator(".delete-account-dialog")
    dialog.get_by_label("Your password").wait_for()
    snap(solo, f"{label}-delete-confirm.png", f"Delete my account: what goes with it, then your password ({label})")
    other.close()


def email_change(page, base: str, label: str, snap) -> None:
    """Change email on the Account page: an address someone else uses, then the link sent and waiting,
    then the page an expired link opens. Nothing is sent or changed: the server's answers are stood in for."""
    new = "alex.new@example.org"
    pending = {"pending": {"email": new, "expires_at": "2027-01-04T17:30:00+00:00"}}
    answers = {"POST": (409, {"detail": "That email already has a Redlark account. Use a different one."})}

    def change(route) -> None:
        status, body = answers.get(route.request.method, (200, {"pending": None}))
        route.fulfill(status=status, json=body)

    page.route("**/api/auth/email-change", change)
    page.goto(f"{base}/account")
    page.locator("#change-email").click()
    form = page.locator(".account-email-change")
    form.locator("#new-email").fill("sky@example.org")
    form.locator("#email-password").fill(PASSWORD)
    form.get_by_role("button", name="Send confirmation link").click()
    form.locator(".error-text").wait_for()
    snap(form, f"{label}-email-change-taken.png", f"Change email: an address that has another account ({label})")

    answers["POST"] = (202, pending)
    answers["GET"] = (200, pending)
    form.locator("#new-email").fill(new)
    form.get_by_role("button", name="Send confirmation link").click()
    page.locator("#email-pending").wait_for()
    snap(page, f"{label}-email-change-sent.png",
         f"Change email: the link sent to the new address, and the email it replaces still in use until then ({label})")
    page.unroute("**/api/auth/email-change")

    page.route(
        "**/api/auth/confirm-email-change",
        lambda route: route.fulfill(
            status=400,
            json={"detail": "This link has expired or was already used. Your sign-in email didn't change; "
                  "you can ask again on the Account page."},
        ),
    )
    page.goto(f"{base}/confirm-email?token=sample")
    page.locator(".login-card .error-text").wait_for()
    snap(page, f"{label}-email-change-expired.png", f"The emailed link, opened after it expired ({label})")
    page.unroute("**/api/auth/confirm-email-change")


def library_delete(page, base: str, label: str, mobile: bool, snap) -> None:
    """Deleting a library from the Libraries page: a library made for this ("Old songs", in Alex's
    organization, with a song in it), its Delete form with the name part typed, then the page once
    it's deleted. The other libraries are left as they were."""
    name = "Old songs"
    alex = httpx.Client(base_url=base, timeout=30)
    _ok(alex.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD}))
    grace = next(lib for lib in _ok(alex.get("/api/libraries")) if lib["name"] == "Grace Church")
    lib = _ok(alex.post("/api/libraries", json={"name": name, "org_id": grace["org_id"]}))
    _ok(alex.post(f"/api/libraries/{lib['id']}/songs", json={"title": "Sample hymn", "key": "G"}))
    size = page.viewport_size

    def accept(dialog) -> None:
        dialog.accept()  # "Delete Old songs and all of its songs, sets and files for everyone?"

    page.on("dialog", accept)
    try:
        page.set_viewport_size({"width": size["width"], "height": 1600})
        page.goto(f"{base}/libraries")
        card = page.locator("section.library-card", has=page.locator(f"input[aria-label='Name of {name}']"))
        card.get_by_role("button", name="Delete").first.wait_for()
        snap(card, f"{label}-delete-button.png", f"A library on the Libraries page, with Delete for its owner ({label})")
        card.get_by_role("button", name="Delete").first.click()
        form = card.locator(".library-delete-form")
        form.locator("input").fill("Old so")
        snap(card, f"{label}-delete-form.png", f"Delete opened, with the name not typed in full yet ({label})")
        form.locator("input").fill(name.lower())
        form.get_by_role("button", name=f"Delete {name}").click()
        page.locator(".toast", has_text=f"Deleted {name}").wait_for()
        card.wait_for(state="detached")
        if any(x["id"] == lib["id"] for x in _ok(alex.get("/api/libraries"))):
            raise SystemExit(f"{name} is still listed after deleting it")
        if alex.get(f"/api/libraries/{lib['id']}/songs").status_code != 404:
            raise SystemExit(f"{name}'s songs can still be opened after deleting it")
        snap(page, f"{label}-delete-done.png", f"The Libraries page once {name} is deleted ({label})")
    finally:
        page.remove_listener("dialog", accept)
        page.set_viewport_size(size)
        if any(x["id"] == lib["id"] for x in _ok(alex.get("/api/libraries"))):
            alex.request("DELETE", f"/api/libraries/{lib['id']}", json={"name": name})


def library_copy(page, base: str, label: str, mobile: bool, snap) -> None:
    """Copying Grace Church's library into Riverside Church from the Libraries page, then opening the
    copy there. Lee makes Alex an admin of Riverside Church for this (copying into an organization
    needs that), and everything is put back afterwards so the other pictures stay the same."""
    email, _name, org_name = RIVERSIDE
    lee = httpx.Client(base_url=base, timeout=30)
    _ok(lee.post("/api/auth/login", json={"email": email, "password": PASSWORD}))
    riverside = _ok(lee.get("/api/orgs"))[0]["id"]
    _ok(lee.post(f"/api/orgs/{riverside}/members", json={"email": EMAIL, "role": "admin"}))
    size = page.viewport_size
    page.goto(f"{base}/libraries")
    kept = page.evaluate("() => [localStorage.getItem('redlark.org'), localStorage.getItem('redlark.library')]")
    try:
        page.set_viewport_size({"width": size["width"], "height": 1400})
        page.reload()
        card = page.locator("section.library-card", has=page.locator("input[aria-label='Name of Grace Church']"))
        card.get_by_role("button", name="Copy to another organization").click()
        form = card.locator(".library-copy-form")
        form.locator("select").wait_for()
        if form.locator("select").input_value() == "":
            form.locator("select").select_option(label=org_name)
        snap(card, f"{label}-copy-form.png", f"Copy to another organization, opened on Grace Church's library ({label})")
        form.get_by_role("button", name="Copy", exact=True).click()
        form.locator(".library-copy-done").wait_for()
        snap(card, f"{label}-copy-done.png", f"Grace Church's library copied into {org_name} ({label})")

        # The copy is in Riverside Church with the same songs and sets.
        src = _ok(lee.get("/api/libraries"))  # Lee sees only Riverside's libraries, the copy included
        copied = next((lib for lib in src if lib["name"] == "Grace Church"), None)
        if copied is None:
            raise SystemExit(f"The copy isn't in {org_name}: {src}")
        alex_libs = page.request.get(f"{base}/api/libraries").json()
        grace = next(lib for lib in alex_libs if lib["name"] == "Grace Church" and lib["org_id"] != riverside)
        for what in ("songs", "sets"):
            a = page.request.get(f"{base}/api/libraries/{grace['id']}/{what}").json()
            b = page.request.get(f"{base}/api/libraries/{copied['id']}/{what}").json()
            if len(a) != len(b) or not b:
                raise SystemExit(f"The copy has {len(b)} {what}, the original {len(a)}")

        form.get_by_role("button", name=f"Open it in {org_name}").click()
        page.locator("#org-switcher-button", has_text=org_name).wait_for()
        page.locator("#song-list li.song").first.wait_for()
        page.set_viewport_size(size)
        snap(page, f"{label}-copy-opened.png", f"The copy, opened in {org_name} ({label})")
    finally:
        page.set_viewport_size(size)
        for lib in _ok(lee.get("/api/libraries")):
            if lib["name"] == "Grace Church":
                _ok(lee.delete(f"/api/libraries/{lib['id']}"))
        _ok(lee.post(f"/api/orgs/{riverside}/members", json={"email": EMAIL, "role": "member"}))
    # Back to the organization and library the other pictures start in.
    page.evaluate(
        """([org, lib]) => {
            for (const [key, value] of [['redlark.org', org], ['redlark.library', lib]]) {
                if (value === null) localStorage.removeItem(key)
                else localStorage.setItem(key, value)
            }
        }""",
        kept,
    )
    page.goto(f"{base}/libraries")


def libraries_page(page, base: str, label: str, mobile: bool, snap) -> None:
    """The Libraries page with Import / Export, then a big import checked (its list scrolls in a box)."""
    # The page scrolls inside its panel, so a full-page picture only shows the window: make it tall instead.
    size = page.viewport_size
    page.set_viewport_size({"width": size["width"], "height": 2000})
    page.goto(f"{base}/libraries")
    section = page.locator("section.import-export")
    section.locator(".export-list li").first.wait_for()
    snap(page, f"{label}-libraries.png", f"Libraries page, with Import / Export at the bottom ({label})")
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i in range(1, IMPORT_COUNT + 1):
            path = Path(tmp) / f"hymn-{i:02d}.cho"
            path.write_text(f"{{title: Sample hymn {i}}}\n[G]Praise the [C]Lord, [D]sing a new [G]song\n")
            paths.append(str(path))
        section.locator("input[type=file]:not([webkitdirectory])").set_input_files(paths)
        section.locator(".import-items").wait_for()
    # Back to the real window height, since the list's box is at most half the window tall.
    page.set_viewport_size(size)
    section.locator("h4").first.evaluate("el => el.scrollIntoView({ block: 'start' })")
    snap(
        page,
        f"{label}-import-preview.png",
        f"Importing {IMPORT_COUNT} files: the list scrolls in its box, with Import right below it ({label})",
    )
    storage_folder(page, label, snap)


# A folder inside the browser's private file system stands in for the one a user would pick, since
# a test can't answer the folder picker. The app writes into it just the same.
FAKE_FOLDER_PICKER = """() => {
    window.showDirectoryPicker = async () =>
        (await navigator.storage.getDirectory()).getDirectoryHandle('Redlark songs', { create: true })
}"""


def storage_folder(page, label: str, snap) -> None:
    """This device: where files are kept, before and after picking a storage folder."""
    page.locator(".import-actions button", has_text="Cancel").click()
    box = page.locator(".storage-folder")
    if not box.get_by_role("button", name="Choose a folder").count():
        print(f"Note: no Choose a folder button in this browser ({label}); skipping the storage folder pictures")
        return
    heading = page.get_by_role("heading", name="This device", exact=True)
    heading.evaluate("el => el.scrollIntoView({ block: 'start' })")
    snap(
        page, f"{label}-storage-browser.png", f"This device: files kept in the browser, with Choose a folder ({label})"
    )
    page.evaluate(FAKE_FOLDER_PICKER)
    box.get_by_role("button", name="Choose a folder").click()
    box.get_by_text("Each library has its own folder here").wait_for()
    page.get_by_text("Last saved").wait_for()
    page.wait_for_function("() => !document.querySelector('.mini-loader')")
    heading.evaluate("el => el.scrollIntoView({ block: 'start' })")
    snap(page, f"{label}-storage-folder.png", f"This device: files kept in the folder Redlark songs ({label})")
    # Back to the browser's storage, for the pictures that follow.
    page.once("dialog", lambda d: d.accept())
    box.get_by_role("button", name="Use browser storage").click()
    box.get_by_role("button", name="Choose a folder").wait_for()


WHATS_NEW_SEEN = "redlark.whatsNewSeen"


def changelog_count() -> int:
    """How many changes CHANGELOG.md lists (as frontend/src/lib/whatsNew.ts counts them)."""
    text = (Path(__file__).resolve().parents[2] / "CHANGELOG.md").read_text()
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    count, in_day = 0, False
    for line in text.splitlines():
        if re.match(r"##\s+\d{4}-\d{2}-\d{2}", line):
            in_day = True
        elif in_day and re.match(r"[-*]\s+", line):
            count += 1
    return count


def open_menu(page, mobile: bool) -> None:
    """The top bar's menu (the avatar), by hovering on a computer and tapping on a phone."""
    if mobile:
        # A tap also counts as the pointer arriving, which opens the menu, so the tap itself can close it again.
        page.locator("#profile-icon").tap()
        page.wait_for_timeout(300)
        if not page.locator("#profile.open").count():
            page.locator("#profile-icon").dispatch_event("mouseenter")
    else:
        page.locator("#profile-icon").hover()
    page.locator("#profile.open #profile-menu-options").wait_for()


def whats_new(page, base: str, label: str, mobile: bool, snap) -> None:
    """The dot on the menu while What's new has changes not seen yet, then the page itself with the two
    newest labeled New (as for someone who last opened it two changes ago)."""
    page.goto(f"{base}/")
    page.evaluate(f"localStorage.setItem('{WHATS_NEW_SEEN}', '{max(0, changelog_count() - 2)}')")
    page.reload()
    page.locator("#profile-icon .news-dot").wait_for()
    if not mobile:
        snap(page.locator("#header"), f"{label}-news-dot.png", "A dot on the menu when there's something new (desktop)")
    open_menu(page, mobile)
    snap(
        page if mobile else page.locator("#profile-menu-options"),
        f"{label}-menu-whats-new.png",
        f"The menu with What's new and Send feedback ({label})",
    )
    page.goto(f"{base}/whats-new")
    page.locator(".whats-new-day").first.wait_for()
    snap(page, f"{label}-whats-new.png", f"What's new, the changes since last time labeled New ({label})")
    page.evaluate(f"localStorage.setItem('{WHATS_NEW_SEEN}', '999999')")


def feedback(page, base: str, label: str, mobile: bool, snap) -> None:
    """Send feedback, opened from the menu and filled in, then the site admins' Feedback inbox."""
    page.goto(f"{base}/")
    page.locator("#header").wait_for()
    open_menu(page, mobile)
    page.locator("#feedback-button").click()
    dialog = page.locator(".feedback-dialog")
    dialog.wait_for()
    dialog.get_by_role("button", name="An idea", exact=True).click()
    dialog.locator("textarea").fill("It would help to see who led each song the last time we used it.")
    snap(page, f"{label}-feedback-form.png", f"Send feedback, from the menu on any page ({label})")
    if not mobile:
        dialog.get_by_role("button", name="Send", exact=True).click()
        dialog.get_by_text("Thanks").wait_for()
        snap(dialog, f"{label}-feedback-sent.png", "After sending feedback (desktop)")
    page.keyboard.press("Escape")
    page.goto(f"{base}/feedback")
    page.locator(".feedback-item").first.wait_for()
    snap(page, f"{label}-feedback-inbox.png", f"Feedback inbox for site admins, newest first ({label})")


def header_menu(page, base: str, label: str, mobile: bool, snap) -> None:
    """The top bar on a computer; on a phone, the top bar's menu, which holds the other pages."""
    page.goto(f"{base}/")
    page.locator("#header").wait_for()
    if not mobile:
        snap(page.locator("#header"), f"{label}-header.png", "Top bar with the page tabs (desktop)")
        return
    # A tap also counts as the pointer arriving, which opens the menu, so the tap itself can close it again.
    page.locator("#profile-icon").tap()
    page.wait_for_timeout(300)
    if not page.locator("#profile.open").count():
        page.locator("#profile-icon").dispatch_event("mouseenter")
    page.locator("#profile-menu-options").wait_for()
    snap(page, f"{label}-header-menu.png", "The top bar's menu on a phone, which lists the other pages")


def advanced_search(page, base: str, label: str, mobile: bool, snap) -> None:
    """The song list's advanced search (Search by), and "All libraries" in the Songs library picker."""
    page.goto(f"{base}/")
    page.locator("#song-list li.song").first.wait_for()
    target = page if mobile else page.locator("#songs")
    picker = page.locator(".songs-library select")
    picker.select_option(label="All libraries")
    page.locator("#song-list .song-library").first.wait_for()
    snap(target, f"{label}-search-all-libraries.png", f"All libraries picked: every library's songs ({label})")

    page.locator("#song-searchbox").fill("grace")
    page.locator("#song-list li.song").nth(1).wait_for()
    snap(target, f"{label}-search-grace.png", f'Searching all libraries for "grace" ({label})')

    page.locator(".search-options-toggle").click()
    options = page.locator("#song-search-options")
    options.get_by_role("button", name="Tag", exact=True).click()
    page.locator("#song-searchbox").fill("upbeat")
    page.locator("#song-list li.song", has_text="Joyful").wait_for()
    if mobile:
        snap(
            page, f"{label}-search-tag.png", 'Advanced search open: searching all libraries by the tag "upbeat" (phone)'
        )
    else:
        page.locator("#song-list li.song", has_text="Joyful").locator(".song-title-container").click()
        page.locator("#preview .preview-library").wait_for()
        snap(
            page, f"{label}-search-tag.png", "Search by Tag across libraries, with a Youth ministry song open (desktop)"
        )
    page.locator(".search-reset").first.click()
    page.locator("#song-searchbox").fill("")
    picker.select_option(label="Grace Church")


# Extra titles for the A to Z bar pictures, so the list is long enough to scroll. None start with
# E, Q, U, V, X, Y or Z, so those letters show dimmed; one starts with a digit, for "#".
LONG_LIST_TITLES = [
    "10,000 Hallelujahs",
    "A Mighty Fortress Is Our God",
    "Abide with Me",
    "All Creatures of Our God and King",
    "All Hail the Power of Jesus' Name",
    "And Can It Be",
    "Be Still, My Soul",
    "Blessed Assurance",
    "Christ the Lord Is Risen Today",
    "Crown Him with Many Crowns",
    "Day by Day",
    "Fairest Lord Jesus",
    "For the Beauty of the Earth",
    "Great Is Thy Faithfulness",
    "Guide Me, O Thou Great Jehovah",
    "Hark! The Herald Angels Sing",
    "How Firm a Foundation",
    "I Need Thee Every Hour",
    "I Surrender All",
    "It Is Well with My Soul",
    "Jesus Paid It All",
    "Jesus, Lover of My Soul",
    "Joy to the World",
    "Just as I Am",
    "Kum Ba Yah",
    "Lead On, O King Eternal",
    "Let All Mortal Flesh Keep Silence",
    "Love Divine, All Loves Excelling",
    "My Faith Looks Up to Thee",
    "My Jesus, I Love Thee",
    "Nearer, My God, to Thee",
    "Now Thank We All Our God",
    "O for a Thousand Tongues to Sing",
    "O God, Our Help in Ages Past",
    "O Worship the King",
    "Praise to the Lord, the Almighty",
    "Rock of Ages",
    "Savior, Like a Shepherd Lead Us",
    "Silent Night",
    "Softly and Tenderly",
    "Stand Up, Stand Up for Jesus",
    "Take My Life and Let It Be",
    "The Church's One Foundation",
    "There Is a Fountain",
    "To God Be the Glory",
    "Turn Your Eyes upon Jesus",
    "We Gather Together",
    "What a Friend We Have in Jesus",
    "When I Survey the Wondrous Cross",
    "Wonderful Grace of Jesus",
]


def alphabet_bar(ctx, page, base: str, label: str, mobile: bool, snap) -> None:
    """The A to Z bar on a long song list: the bar itself, then sliding along it to a letter."""
    lib_id = page.request.get(f"{base}/api/libraries").json()[0]["id"]
    songs = page.request.get(f"{base}/api/libraries/{lib_id}/songs").json()
    extra = [
        {
            **songs[0],
            "id": f"sample-{i}",
            "uuid": f"sample-{i}",
            "title": t,
            "author": "",
            "tags": [],
            "last_set": None,
            "recency": 0,
        }
        for i, t in enumerate(LONG_LIST_TITLES)
    ]
    long_list = sorted(songs + extra, key=lambda s: s["title"].lower())
    # Whichever library the list has open gets the long list.
    pattern = re.compile(r".*/api/libraries/[^/]+/songs(\?.*)?$")

    def serve(route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=long_list)
        else:
            route.fallback()

    # Only these pictures see the long list; the sample library itself stays as it is.
    ctx.route(pattern, serve)
    try:
        page.goto(f"{base}/")
        bar = page.locator("#songs .alphabet-bar")
        bar.wait_for()
        target = page if mobile else page.locator("#songs")
        snap(
            target,
            f"{label}-alphabet-bar.png",
            f"A to Z bar beside a long song list; dimmed letters have no songs ({label})",
        )

        # Press on the bar and slide down to "S": the list jumps there and the bubble shows the letter.
        box = bar.bounding_box()
        x = box["x"] + box["width"] / 2

        def letter_y(i: int) -> float:
            return box["y"] + 2 + (box["height"] - 4) * (i + 0.5) / 27

        page.mouse.move(x, letter_y(1))
        page.mouse.down()
        for i in range(2, 20):  # A .. S
            page.mouse.move(x, letter_y(i))
        page.locator("#songs .alphabet-bubble").wait_for()
        snap(
            target,
            f"{label}-alphabet-slide.png",
            f'Sliding along the bar to "S": the list jumps to the S songs ({label})',
        )
        page.mouse.up()
    finally:
        ctx.unroute(pattern, serve)


def song_row_ends(ctx, page, base: str, label: str, mobile: bool, snap) -> None:
    """The song list with recent-set dots at each row's right end. On a computer, also a row under
    the mouse, where the + takes the dot's place."""
    lib_id = page.request.get(f"{base}/api/libraries").json()[0]["id"]
    songs = page.request.get(f"{base}/api/libraries/{lib_id}/songs").json()
    # Every other song was in a recent set, the newer ones with a stronger dot.
    rows = []
    for i, s in enumerate(sorted(songs, key=lambda s: s["title"].lower())):
        recency = (1.0, 0.0, 0.6, 0.0, 0.3)[i % 5]
        rows.append({**s, "recency": recency, "last_set": "2026-12-20" if recency else None})
    pattern = re.compile(r".*/api/libraries/[^/]+/songs(\?.*)?$")

    def serve(route) -> None:
        if route.request.method == "GET":
            route.fulfill(json=rows)
        else:
            route.fallback()

    ctx.route(pattern, serve)
    try:
        page.goto(f"{base}/")
        page.locator("#song-list .song .recent").first.wait_for()
        target = page if mobile else page.locator("#songs")
        snap(
            target,
            f"{label}-song-row-ends.png",
            f"Song list: the recent-set dot sits at the right end of each row ({label})",
        )
        if not mobile:
            row = page.locator("#song-list li.song").filter(has=page.locator(".recent")).first
            row.hover()
            row.locator("button.add").wait_for(state="visible")
            snap(target, f"{label}-song-row-hover.png", "A row under the mouse: the + takes the dot's place")
            page.mouse.move(0, 0)
    finally:
        ctx.unroute(pattern, serve)


def mixed_set(page, base: str, label: str, mobile: bool, snap, song: str, day: str) -> None:
    """With "All libraries", add songs from both libraries to a set and save it. The set is kept in
    the organization's All libraries home and points at each song where it is (checked): nothing is
    copied into Grace Church."""
    page.goto(f"{base}/")
    page.evaluate("localStorage.removeItem('redlark.unsavedSet'); localStorage.removeItem('redlark.lastSet')")
    page.reload()
    page.locator(".songs-library select").select_option(label="All libraries")
    page.locator("#song-list .song-library").first.wait_for()
    # The shared home is ready (on a phone the Set tab is hidden for now, so just in the page).
    page.locator("#set h2 .chip", has_text="All libraries").wait_for(state="attached")
    for title, library in (("Amazing Grace", "Grace Church"), (song, "Youth ministry")):
        row = page.locator("#songs li.song", has_text=title).filter(has=page.locator(".song-library", has_text=library))
        # The + button only shows on hover on a computer, so press it directly.
        row.locator("button.add").dispatch_event("click")
    if mobile:
        page.locator(".tab-bar").get_by_role("button", name="Set").click()
    page.locator("#set-song-list .set-song-library", has_text="Youth ministry").wait_for()
    page.locator("#set-date").fill(day, force=True)
    page.locator("#set").get_by_role("button", name="Save", exact=True).click()
    page.locator(".toast", has_text="in All libraries").wait_for()
    snap(page, f"{label}-mixed-set.png", f"All libraries: a saved set with a song from each library ({label})")

    libs = page.request.get(f"{base}/api/libraries").json()
    grace, youth = libs[0]["id"], libs[1]["id"]
    shared = libs[0].get("shared_sets_id")
    if not shared or any(lib["id"] == shared for lib in libs):
        raise SystemExit(f"The All libraries home is missing or listed as a library: {libs}")
    titles = [s["title"] for s in page.request.get(f"{base}/api/libraries/{grace}/songs").json()]
    if song in titles:
        raise SystemExit(f"Saving the set copied {song!r} into Grace Church")
    youth_ids = {s["id"] for s in page.request.get(f"{base}/api/libraries/{youth}/songs").json()}
    saved = next(x for x in page.request.get(f"{base}/api/libraries/{shared}/sets").json() if x["date"] == day)
    items = page.request.get(f"{base}/api/libraries/{shared}/sets/{saved['id']}").json()["items"]
    if len(items) != 2 or items[1]["song_id"] not in youth_ids:
        raise SystemExit(f"The saved set doesn't point at the Youth ministry song: {items}")
    page.evaluate("localStorage.removeItem('redlark.allLibraries')")
    page.goto(f"{base}/")


def unsaved_set(page, base: str, label: str, mobile: bool, snap) -> None:
    """Build a set without saving it, refresh the page, and check it comes back as an unsaved set
    (and that it wasn't added to the library's saved sets)."""
    lib_id = page.request.get(f"{base}/api/libraries").json()[0]["id"]
    saved_before = len(page.request.get(f"{base}/api/libraries/{lib_id}/sets").json())
    page.goto(f"{base}/")
    page.evaluate("localStorage.removeItem('redlark.unsavedSet'); localStorage.removeItem('redlark.lastSet')")
    page.reload()
    for title in ("Be Thou My Vision", "Come Thou Fount", "Amazing Grace"):
        # The + button only shows on hover on a computer, so press it directly.
        page.locator("#songs li.song", has_text=title).locator("button.add").dispatch_event("click")
    if mobile:
        page.locator(".tab-bar").get_by_role("button", name="Set").click()
    page.locator("#set-date").fill("2027-01-10", force=True)  # the set's date comes back too
    page.wait_for_timeout(300)
    page.reload()
    if mobile:
        page.locator(".tab-bar").get_by_role("button", name="Set").click()
    page.locator("#set-song-list li.song").nth(2).wait_for()
    titles = [t.strip() for t in page.locator("#set-song-list li.song .song-title-container").all_inner_texts()]
    if titles != ["Be Thou My Vision", "Come Thou Fount", "Amazing Grace"]:
        raise SystemExit(f"The unsaved set didn't come back after a refresh: {titles}")
    if page.locator("#set .date-text").inner_text().strip() != "2027-01-10":
        raise SystemExit("The unsaved set's date didn't come back after a refresh")
    page.locator("#set .chip.warn", has_text="Unsaved").wait_for()
    caption = "After a refresh: the set that wasn't saved is still there, marked Unsaved"
    snap(page, f"{label}-unsaved-set.png", f"{caption} ({label})")
    if len(page.request.get(f"{base}/api/libraries/{lib_id}/sets").json()) != saved_before:
        raise SystemExit("Keeping the unsaved set added a saved set")
    page.evaluate("localStorage.removeItem('redlark.unsavedSet')")
    page.goto(f"{base}/")


def _set_titles(page) -> list[str]:
    return [t.strip() for t in page.locator("#set-song-list li.song .song-title-container").all_inner_texts()]


def last_set(page, base: str, label: str, mobile: bool, snap) -> None:
    """Open a saved set, refresh the page, and check the same set is open again: as the saved set (not
    an unsaved one), in its own library even when another library is the one to open first. Also
    checks that a set changed but not saved comes back as the unsaved set instead, and that a set
    that's gone leaves the Set panel empty."""
    page.goto(f"{base}/")
    page.evaluate("localStorage.removeItem('redlark.unsavedSet'); localStorage.removeItem('redlark.lastSet')")
    page.goto(f"{base}/sets")
    page.locator("#set-list li.set", has_text=SET_NAME).click()
    page.locator("#set-song-list li.song").first.wait_for()
    before = _set_titles(page)
    date = page.locator("#set .date-text").inner_text().strip()

    # Another library set to open first (Libraries page): the set's own library still opens.
    youth = next(
        lib["id"] for lib in page.request.get(f"{base}/api/libraries").json() if lib["name"] == "Youth ministry"
    )
    page.evaluate(f"localStorage.setItem('redlark.defaultLibrary', {json.dumps(youth)})")
    page.goto(f"{base}/")
    if mobile:
        page.locator(".tab-bar").get_by_role("button", name="Set").click()
    page.locator("#set-song-list li.song").nth(len(before) - 1).wait_for()
    if _set_titles(page) != before or page.locator("#set .date-text").inner_text().strip() != date:
        raise SystemExit(f"The set that was open didn't come back after a refresh: {_set_titles(page)}")
    if page.locator("#set .chip.warn", has_text="Unsaved").count():
        raise SystemExit("The set that was open came back as an unsaved set")
    picked = page.eval_on_selector(".songs-library select", "el => el.options[el.selectedIndex].text")
    if picked != "Grace Church":
        raise SystemExit(f"The set came back in the wrong library: {picked}")
    snap(page, f"{label}-last-set.png", f"After a refresh: the set that was open is open again ({label})")
    page.evaluate("localStorage.removeItem('redlark.defaultLibrary')")

    # Changed but not saved: the changes come back, as the unsaved set.
    if mobile:
        page.locator(".tab-bar").get_by_role("button", name="Songs").click()
    page.locator("#songs li.song", has_text="Holy, Holy, Holy").locator("button.add").dispatch_event("click")
    page.wait_for_timeout(300)
    page.reload()
    if mobile:
        page.locator(".tab-bar").get_by_role("button", name="Set").click()
    page.locator("#set .chip.warn", has_text="Unsaved").wait_for()
    if _set_titles(page) != [*before, "Holy, Holy, Holy"]:
        raise SystemExit(f"The changed set didn't come back as the unsaved set: {_set_titles(page)}")

    # A set that's gone (deleted, or no longer this person's): the Set panel starts empty.
    page.evaluate(
        "localStorage.removeItem('redlark.unsavedSet');"
        "const d = JSON.parse(localStorage.getItem('redlark.lastSet'));"
        "d.setId = 'no-such-set'; localStorage.setItem('redlark.lastSet', JSON.stringify(d))"
    )
    page.reload()
    page.locator("#songs li.song").first.wait_for(state="attached")
    page.wait_for_function("localStorage.getItem('redlark.lastSet') === null", timeout=10000)
    if page.locator("#set-song-list li.song").count():
        raise SystemExit("A set that's gone still filled the Set panel")
    page.goto(f"{base}/")


def song_layouts(page, base: str, label: str, mobile: bool, snap, standard: bool = True) -> None:
    """The first song of the set in the standard layout and full screen, then with Fit on (and in Lyrics
    on a computer). On a computer also a song opened from the song list, and the song printed."""
    page.goto(f"{base}/sets")
    page.locator("#set-list li.set", has_text=SET_NAME).click()
    page.locator("#set-song-list li.song").first.locator(".song-title-container").click()
    page.locator("#preview-window .song-sheet").wait_for()
    target = page if mobile else page.locator("#preview")
    fit_button = page.locator(".song-toolbar").get_by_role("button", name="Fit", exact=True)
    if page.locator(".song-sheet.fit").count():  # the last layout used is remembered
        fit_button.click()
        page.locator(".song-sheet:not(.fit)").wait_for()
    if standard:
        snap(target, f"{label}-song-standard.png", f"Song preview, standard layout, capo 5 ({label})")
        song_capo(page, label, mobile, target, snap)
        toolbar = page.locator(".song-toolbar")
        toolbar.get_by_role("button", name="Full screen", exact=True).click()
        page.locator("#preview-window.is-fullscreen").wait_for()
        snap(page, f"{label}-song-fullscreen.png", f"Full screen: the song and what's needed to play it ({label})")
        toolbar.get_by_role("button", name="Exit full screen", exact=True).click()
        page.locator("#preview-window:not(.is-fullscreen)").wait_for()
    fit_button.click()
    page.locator(".song-sheet.fit").wait_for()
    snap(target, f"{label}-song-fit.png", f"Song preview with Fit on: the whole song at once ({label})")
    if not mobile:
        page.locator(".song-toolbar").get_by_role("button", name="Lyrics", exact=True).click()
        snap(target, f"{label}-song-fit-lyrics.png", "Fit in the Lyrics view (desktop)")
        if standard:
            page.locator(".song-toolbar").get_by_role("button", name="Chords", exact=True).click()
            song_from_list(page, base, snap)
            key_change_capo(page, base, snap)
            printed_song(page, base, label, snap)


def song_capo(page, label: str, mobile: bool, target, snap) -> None:
    """The capo menu, capo and actual chords, and the More menu that holds the song actions. Leaves
    the song as it was (capo chords, capo 5)."""
    toolbar = page.locator(".song-toolbar")
    toolbar.locator(".capo-btn").click()
    menu = page.locator(".capo-menu")
    menu.wait_for()
    snap(target, f"{label}-song-capo-menu.png", f"Tap the capo: the fret, and how chords show with a capo ({label})")
    menu.get_by_role("button", name="Capo + actual").click()
    page.keyboard.press("Escape")
    menu.wait_for(state="detached")
    page.locator(".song-sheet .chord-sounds").first.wait_for()
    snap(target, f"{label}-song-capo-both.png", f"Capo and actual chords: shapes to play, then as they sound ({label})")
    toolbar.locator(".capo-btn").click()
    menu.get_by_role("button", name="Capo chords").click()
    page.keyboard.press("Escape")
    menu.wait_for(state="detached")
    # The song actions sit in a More menu, on a phone and in the computer's side panel.
    toolbar.get_by_role("button", name="More", exact=True).click()
    page.locator(".more-menu").wait_for()
    snap(target, f"{label}-song-more-menu.png", f"The More menu: Last set, print, export, edit, dark mode ({label})")
    page.keyboard.press("Escape")
    page.locator(".more-menu").wait_for(state="detached")


def key_change_capo(page, base: str, snap) -> None:
    """A new key sets the capo back to none. Opened from the song list, so the set isn't changed."""
    page.goto(f"{base}/")
    page.locator("#song-list li.song", has_text="Amazing Grace").locator(".song-title-container").click()
    page.locator("#preview .song-sheet.capo-on").wait_for()
    page.locator("#key-select").select_option("A")
    page.locator("#preview .song-sheet:not(.capo-on)").wait_for()
    snap(page.locator("#preview"), "desktop-song-key-change.png", "Key changed from G to A: the capo goes back to none")


def song_from_list(page, base: str, snap) -> None:
    """A song opened from the song list (not a set): its title sits in the bar above the toolbar."""
    page.goto(f"{base}/")
    page.locator("#song-list li.song", has_text="Be Thou My Vision").locator(".song-title-container").click()
    page.locator("#preview .song-titlebar", has_text="Be Thou My Vision").wait_for()
    snap(page.locator("#preview"), "desktop-song-from-list.png", "A song opened from the song list (desktop)")


def printed_song(page, base: str, label: str, snap) -> None:
    """What Print and PDF make of one song: the title, key, tempo, time and capo, and the copyright."""
    lib_id = page.request.get(f"{base}/api/libraries").json()[0]["id"]
    songs = page.request.get(f"{base}/api/libraries/{lib_id}/songs").json()
    song = next(s for s in songs if s["title"] == "Amazing Grace")
    body = {
        "format": "html",
        "items": [{"song_id": song["id"], "key": song.get("key") or "G"}],
        "combine": True,
        "print_layout": True,
    }
    doc = page.request.post(f"{base}/api/libraries/{lib_id}/export", data=body).text()
    printed = page.context.new_page()
    printed.set_viewport_size({"width": 816, "height": 1056})  # Letter at 96 px per inch
    printed.emulate_media(media="print")
    printed.set_content(doc, wait_until="load")
    printed.wait_for_function("window.__REDLARK_READY__ === true")
    snap(printed, f"{label}-print-song.png", "Printed page and PDF of one song: header and copyright kept")
    printed.close()


def open_first_song(page, base: str) -> None:
    page.goto(f"{base}/sets")
    page.locator("#set-list li.set", has_text=SET_NAME).click()
    page.locator("#set-song-list li.song").first.locator(".song-title-container").click()
    page.locator("#preview-window .song-sheet").wait_for()


def color_themes(page, base: str, label: str, snap) -> None:
    """The Red theme in light and dark, custom colors with a custom chord color, and a printed page."""

    def use(theme: str, colors: dict, chord: str = "accent", chord_custom: str = "") -> None:
        page.evaluate(
            """([theme, colors, chord, custom]) => {
                localStorage.setItem('redlark.layout', 'standard')
                localStorage.setItem('redlark.view', 'chords')
                localStorage.setItem('redlark.theme', theme)
                localStorage.setItem('redlark.colors', JSON.stringify(colors))
                localStorage.setItem('redlark.chordColor', chord)
                if (custom) localStorage.setItem('redlark.chordCustom', custom)
            }""",
            [theme, colors, chord, chord_custom],
        )

    custom = {"theme": "custom", "accent": "#7b3fa0", "header": "#2b2233"}
    use("light", {"theme": "red"})
    open_first_song(page, base)
    snap(page, f"{label}-theme-red.png", "Colors set to Red: header, buttons and chords (desktop)")
    use("dark", {"theme": "red"})
    open_first_song(page, base)
    snap(page, f"{label}-theme-red-dark.png", "The Red theme in dark mode (desktop)")
    use("light", custom, "custom", "#d35400")
    open_first_song(page, base)
    snap(page, f"{label}-theme-custom.png", "Custom colors: purple accent, dark plum header, orange chords (desktop)")
    page.goto(f"{base}/settings")
    page.get_by_text("Header bar").wait_for()
    fields = page.locator(".panel .field").filter(has=page.locator("#colors-label, #chord-color-label"))
    snap(fields.first, f"{label}-settings-colors.png", "Settings > Colors with Custom picked (desktop)")
    snap(fields.nth(1), f"{label}-settings-chord-color.png", "Settings > Chord color with Custom picked (desktop)")
    page.evaluate(
        "['redlark.theme', 'redlark.colors', 'redlark.chordColor', 'redlark.chordCustom']"
        ".forEach((k) => localStorage.removeItem(k))"
    )

    # What Print and PDF use with the Red theme and chords set to Same as screen (Black is the
    # default and looks as before): the set's print document, rendered for paper.
    lib_id = page.request.get(f"{base}/api/libraries").json()[0]["id"]
    sets = page.request.get(f"{base}/api/libraries/{lib_id}/sets").json()
    set_id = next(s["id"] for s in sets if s["name"] == SET_NAME)
    body = {
        "format": "html",
        "set_id": set_id,
        "print_layout": True,
        "highlight_chords": True,
        "chord_color": "#b8323f",  # the Red theme's accent in light mode (lib/colors.ts)
        "chord_color_dark": "#d68489",
    }
    doc = page.request.post(f"{base}/api/libraries/{lib_id}/export", data=body).text()
    printed = page.context.new_page()
    printed.set_viewport_size({"width": 816, "height": 1056})  # Letter at 96 px per inch
    printed.emulate_media(media="print")
    printed.set_content(doc, wait_until="load")
    printed.wait_for_function("window.__REDLARK_READY__ === true")
    snap(printed, f"{label}-print-theme-chords.png", "Printed page and PDF, Red theme, chords set to Same as screen")
    printed.close()


def swipe_through_set(ctx, page, base: str, label: str, snap) -> None:
    """Open a set's first song on a phone and swipe through the set with real touch input.

    Also checks the gesture: an up-and-down drag must leave the song alone, and a sideways swipe
    must move to the next song and back (the run fails otherwise).
    """
    page.goto(f"{base}/sets")
    page.locator("#set-list li.set", has_text=SET_NAME).click()
    page.locator("#set-song-list li.song").first.locator(".song-title-container").click()
    nav = page.locator(".set-nav-label")
    nav.filter(has_text="1 / 4").wait_for()
    snap(page, f"{label}-song-in-set.png", "Song tab on a phone: the first song of the set")

    cdp = ctx.new_cdp_session(page)
    box = page.locator(".swipe-area").bounding_box()
    mid_y = box["y"] + box["height"] / 2

    def drag(x0: float, y0: float, dx: float, dy: float, hold=None) -> None:
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y0, "id": 1}]})
        for i in range(1, 11):
            point = {"x": x0 + dx * i / 10, "y": y0 + dy * i / 10, "id": 1}
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [point]})
            page.wait_for_timeout(16)
        if hold:
            hold()
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    drag(box["x"] + box["width"] / 2, mid_y + 150, 0, -250)
    page.wait_for_timeout(400)
    if "1 / 4" not in nav.inner_text():
        raise SystemExit("Scrolling up and down on the song changed the song")

    start_x = box["x"] + box["width"] * 0.8
    drag(
        start_x,
        mid_y,
        -170,
        8,
        hold=lambda: snap(page, f"{label}-swipe-middle.png", "Swiping left: the song follows the finger"),
    )
    nav.filter(has_text="2 / 4").wait_for(timeout=5000)
    page.wait_for_timeout(300)  # the next song slides in
    snap(page, f"{label}-swipe-next.png", "After the swipe: the second song of the set")

    drag(box["x"] + box["width"] * 0.2, mid_y, 170, 0)
    nav.filter(has_text="1 / 4").wait_for(timeout=5000)


def page_turner(page, base: str, label: str, mobile: bool, snap) -> None:
    """Settings > Page turner, with keys learned and tried as a pedal would send them; then, on a
    phone, the set's first song turned with Page Down (the default keys): a page, then on to the
    next song at its end, and back with Page Up. The run fails if a key press doesn't do that."""
    page.goto(f"{base}/settings")
    field = page.locator(".page-turner-setting")
    field.wait_for()
    field.scroll_into_view_if_needed()
    page.keyboard.press("PageDown")
    field.get_by_text("turns to the next page").wait_for()
    snap(field, f"{label}-page-turner.png", f"Settings > Page turner, with a pedal's Page Down pressed ({label})")
    field.get_by_role("button", name="My own keys", exact=True).click()
    buttons = field.get_by_role("button", name="Learn", exact=True)
    buttons.nth(0).click()
    page.keyboard.press("Space")
    field.get_by_role("button", name="Learn", exact=True).nth(1).click()
    page.keyboard.press("Shift+Space")
    if "Shift+Space" not in field.inner_text() or field.locator("kbd").count() < 2:
        raise SystemExit("Settings > Page turner didn't learn the keys pressed")
    page.keyboard.press("Shift+Space")
    field.get_by_text("turns to the previous page").wait_for()
    snap(field, f"{label}-page-turner-own.png", f"Page turner with My own keys learned: Space and Shift+Space ({label})")
    # Back to the default keys for the song below.
    field.get_by_role("button", name="Page Down / Up", exact=True).click()
    if not mobile:
        return

    page.goto(f"{base}/sets")
    page.locator("#set-list li.set", has_text=SET_NAME).click()
    page.locator("#set-song-list li.song").first.locator(".song-title-container").click()
    page.locator("#preview-window .song-sheet").wait_for()
    nav = page.locator(".set-nav-label")
    nav.filter(has_text="1 / 4").wait_for()
    fit_button = page.locator(".song-toolbar").get_by_role("button", name="Fit", exact=True)
    if page.locator(".song-sheet.fit").count():  # the last layout used is remembered
        fit_button.click()
        page.locator(".song-sheet:not(.fit)").wait_for()
    scroller = page.locator("#preview-window .sheet-scroll")
    scroll_top = lambda: scroller.evaluate("el => el.scrollTop")  # noqa: E731
    if scroller.evaluate("el => el.scrollHeight <= el.clientHeight"):
        raise SystemExit("The set's first song fits without scrolling, so the page turner can't be pictured")
    page.keyboard.press("PageDown")
    page.wait_for_timeout(200)
    if scroll_top() <= 0 or "1 / 4" not in nav.inner_text():
        raise SystemExit("Page Down didn't turn a page of the song")
    snap(page, f"{label}-page-turner-page2.png", "A page turner's Page Down: the song's next page, starting on a whole line")
    for _ in range(12):
        if "2 / 4" in nav.inner_text():
            break
        page.keyboard.press("PageDown")
        page.wait_for_timeout(150)
    nav.filter(has_text="2 / 4").wait_for(timeout=3000)
    if scroll_top() != 0:
        raise SystemExit("The next song didn't open at its top")
    snap(page, f"{label}-page-turner-next-song.png", "Page Down at the end of a song: the next song in the set")
    page.keyboard.press("PageUp")
    nav.filter(has_text="1 / 4").wait_for(timeout=3000)


def set_drawer(ctx, page, base: str, label: str, mobile: bool, snap) -> None:
    """Full screen on the set's first song, then the set's songs in the list that slides in from the
    left: opened with its button, a song picked from it, and on a phone opened by swiping in from the
    screen's left edge with real touch input (checked: the run fails if it doesn't open or close)."""
    page.goto(f"{base}/sets")
    page.locator("#set-list li.set", has_text=SET_NAME).click()
    page.locator("#set-song-list li.song").first.locator(".song-title-container").click()
    page.locator("#preview-window .song-sheet").wait_for()
    nav = page.locator(".set-nav-label")
    nav.filter(has_text="1 / 4").wait_for()
    toolbar = page.locator(".song-toolbar")
    toolbar.get_by_role("button", name="Full screen", exact=True).click()
    page.locator("#preview-window.is-fullscreen").wait_for()
    list_button = page.locator(".set-list-btn")
    list_button.click()
    page.locator(".set-drawer-root.open").wait_for()
    snap(
        page,
        f"{label}-set-drawer.png",
        f"Full screen: the set's songs, opened with the list button at top left ({label})",
    )

    page.locator(".set-drawer-song", has_text="Holy, Holy, Holy").click()
    nav.filter(has_text="3 / 4").wait_for(timeout=5000)
    page.locator(".set-drawer-root:not(.open)").wait_for()
    snap(page, f"{label}-set-drawer-picked.png", f"After picking the third song: it opens in full screen ({label})")

    if not mobile:
        list_button.click()
        page.locator(".set-drawer-root.open").wait_for()
        # The browser's own full screen takes Esc for itself; the stand-in that fills the window doesn't.
        native = page.evaluate("!!document.fullscreenElement")
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        if page.locator(".set-drawer-root.open").count():
            raise SystemExit("Esc didn't close the set's songs")
        if not native and not page.locator("#preview-window.is-fullscreen").count():
            raise SystemExit("Esc in the set's songs left full screen instead of closing the list")
    else:
        cdp = ctx.new_cdp_session(page)
        box = page.locator("#preview-window").bounding_box()
        mid_y = box["y"] + box["height"] / 2

        def drag(x0: float, dx: float, hold=None) -> None:
            start = {"x": x0, "y": mid_y, "id": 1}
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [start]})
            for i in range(1, 11):
                point = {"x": x0 + dx * i / 10, "y": mid_y + 2 * i / 10, "id": 1}
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [point]})
                page.wait_for_timeout(16)
            if hold:
                hold()
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

        drag(
            box["x"] + 6,
            180,
            hold=lambda: snap(
                page, f"{label}-set-drawer-pull.png", "Swiping in from the left edge: the list follows the finger"
            ),
        )
        page.locator(".set-drawer-root.open").wait_for(timeout=5000)
        if "3 / 4" not in nav.inner_text():
            raise SystemExit("Swiping in from the left edge changed the song")
        snap(page, f"{label}-set-drawer-swiped.png", "After the swipe: the set's songs are open, the third song marked")
        drag(box["x"] + 250, -200)
        page.locator(".set-drawer-root:not(.open)").wait_for(timeout=5000)
    if page.locator("#preview-window.is-fullscreen").count():
        toolbar.get_by_role("button", name="Exit full screen", exact=True).click()
    page.locator("#preview-window:not(.is-fullscreen)").wait_for()


def set_nav_titles(ctx, page, base: str, label: str, mobile: bool, snap) -> None:
    """The bar above a set's song with a short title and with long ones (the set's songs renamed for
    these pictures only): the position stays on one line and the title ends in an ellipsis. On a
    phone in full screen, also on a narrower 360px screen."""
    pattern = re.compile(r".*/api/libraries/[^/]+/songs(\?.*)?$")

    def serve(route) -> None:
        if route.request.method != "GET":
            route.fallback()
            return
        songs = route.fetch().json()
        route.fulfill(json=[{**s, "title": LONG_SET_TITLES.get(s["title"], s["title"])} for s in songs])

    ctx.route(pattern, serve)
    toolbar = page.locator(".song-toolbar")
    bar = page.locator("#preview-window .set-nav")
    nav = page.locator(".set-nav-label")
    try:
        page.goto(f"{base}/sets")
        page.locator("#set-list li.set", has_text=SET_NAME).click()
        page.locator("#set-song-list li.song").first.locator(".song-title-container").click()
        page.locator("#preview-window .song-sheet").wait_for()
        nav.filter(has_text="1 / 4").wait_for()
        if mobile:
            toolbar.get_by_role("button", name="Full screen", exact=True).click()
            page.locator("#preview-window.is-fullscreen").wait_for()
            snap(bar, f"{label}-titlebar-short.png", "Full screen top bar with a short title (phone)")
        nxt = page.get_by_role("button", name="Next song in set")
        nxt.click()
        nxt.click()
        nav.filter(has_text="3 / 4").wait_for(timeout=5000)
        where = "Full screen top bar" if mobile else "Top bar of the song preview"
        snap(bar, f"{label}-titlebar-long.png", f"{where} with a long title: 3 / 4 stays on one line ({label})")
        if mobile:
            nxt.click()
            nav.filter(has_text="4 / 4").wait_for(timeout=5000)
            snap(bar, f"{label}-titlebar-longer.png", "Full screen top bar with a very long title (phone)")
            toolbar.get_by_role("button", name="Exit full screen", exact=True).click()
            page.locator("#preview-window:not(.is-fullscreen)").wait_for()
            snap(bar, f"{label}-titlebar-preview.png", "Song preview's top bar, outside full screen (phone)")
            # The window can't be resized while in full screen, so resize first, then go back in.
            page.set_viewport_size({"width": 360, "height": 780})
            page.get_by_role("button", name="Previous song in set").click()
            nav.filter(has_text="3 / 4").wait_for(timeout=5000)
            toolbar.get_by_role("button", name="Full screen", exact=True).click()
            page.locator("#preview-window.is-fullscreen").wait_for()
            snap(bar, f"{label}-titlebar-long-360.png", "Full screen with the long title on a narrower 360px screen")
            toolbar.get_by_role("button", name="Exit full screen", exact=True).click()
            page.locator("#preview-window:not(.is-fullscreen)").wait_for()
            page.set_viewport_size({"width": 390, "height": 844})
    finally:
        ctx.unroute(pattern, serve)
        if page.locator("#preview-window.is-fullscreen").count():
            toolbar.get_by_role("button", name="Exit full screen", exact=True).click()


def main() -> None:
    parser = argparse.ArgumentParser(description="Screenshots of Redlark for pull request review.")
    parser.add_argument("out")
    parser.add_argument("--changed", help="file listing the changed paths, one per line")
    parser.add_argument("--pr-body", help="file with the pull request description (for a Screens: line)")
    parser.add_argument("--seed-only", action="store_true")
    opts = parser.parse_args()
    changed = None
    if opts.changed:
        changed = [line.strip() for line in Path(opts.changed).read_text().splitlines() if line.strip()]
    named = screens_named(Path(opts.pr_body).read_text()) if opts.pr_body else None
    out = Path(opts.out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        proc, base = start_server(Path(tmp))
        try:
            seed(base)
            want = screen_filter(changed, named)
            if want("feedback"):
                make_admin(Path(tmp) / "screens.db", EMAIL)
            if want("admin"):
                seed_admin(base, Path(tmp))
            if opts.seed_only:
                print(f"Seeded {base}")
                return
            shots = capture(base, out, want)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    (out / "index.md").write_text("".join(f"{name}\t{caption}\n" for name, caption in shots))
    print("\n".join(f"{name}: {caption}" for name, caption in shots))


if __name__ == "__main__":
    main()

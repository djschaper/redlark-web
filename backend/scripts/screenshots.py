"""Take screenshots of Redlark's main screens for pull request review.

Starts the hosted app (server mode, a throwaway SQLite database) with sample songs, a set,
people and teams, then captures each screen with Playwright's Chromium. The frontend must be
built first (``npm run build`` in frontend/).

    uv run playwright install chromium
    uv run python scripts/screenshots.py OUT_DIR [--seed-only]

``--seed-only`` starts the app and loads the sample data without a browser (to check the data).
Writes OUT_DIR/*.png and OUT_DIR/index.md (one line per picture: file name and caption).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

EMAIL = "alex@example.org"
PASSWORD = "sample-password"
SET_NAME = "2027-01-03"

# Public-domain hymns, so the pictures carry no licensed lyrics.
SONGS = [
    (
        "Amazing Grace",
        "John Newton",
        "G",
        "[V1]\n.G         C        G\n Amazing grace, how sweet the sound\n.G                  D\n That saved a wretch like me\n",
    ),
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

MEMBERS = [
    ("sam@example.org", "Sam Lee", "editor"),
    ("jordan@example.org", "Jordan Park", "editor"),
    ("riley@example.org", "Riley Chen", "viewer"),
]
GUESTS = ["Guest drummer", "Morgan (sound)"]
# Made-up CCLI numbers for the CCLI report picture; the last two songs are left without one.
SAMPLE_CCLI = ["1000001", "1000002", "1000003"]
REPORT_RANGE = ("2026-12-01", "2027-01-31")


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
    c = httpx.Client(base_url=base, timeout=30)
    _ok(
        c.post(
            "/api/auth/signup",
            json={"email": EMAIL, "password": PASSWORD, "name": "Alex Rivera", "library_name": "Grace Church"},
        )
    )
    lib = _ok(c.get("/api/libraries"))[0]
    lib_id, org_id = lib["id"], lib.get("org_id")
    song_ids = []
    for i, (title, author, key, lyrics) in enumerate(SONGS):
        ccli = SAMPLE_CCLI[i] if i < len(SAMPLE_CCLI) else ""
        song_ids.append(
            _ok(
                c.post(
                    f"/api/libraries/{lib_id}/songs",
                    json={"title": title, "author": author, "key": key, "ccli": ccli, "lyrics": lyrics},
                )
            )["id"]
        )
    items = [{"song_id": sid, "key": SONGS[i][2]} for i, sid in enumerate(song_ids[:4])]
    _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": "2026-12-20", "items": [items[1], items[3]]}))
    _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": "2026-12-27", "items": items[:3]}))
    last = {"song_id": song_ids[4], "key": SONGS[4][2]}
    _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": "Easter ideas", "items": [last]}))
    set_id = _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": SET_NAME, "items": items}))["id"]
    for email, name, role in MEMBERS:
        _ok(
            c.post(
                f"/api/libraries/{lib_id}/members",
                json={"email": email, "name": name, "role": role, "password": PASSWORD},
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


def capture(base: str, out: Path) -> list[tuple[str, str]]:
    from playwright.sync_api import sync_playwright

    shots: list[tuple[str, str]] = []

    def snap(page, name: str, caption: str, full: bool = False) -> None:
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(400)  # let panels settle (the set slider animates)
        page.screenshot(path=str(out / name), full_page=full)
        shots.append((name, caption))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for label, viewport, mobile in (
            ("desktop", {"width": 1366, "height": 860}, False),
            ("phone", {"width": 390, "height": 844}, True),
        ):
            ctx = browser.new_context(
                viewport=viewport,
                device_scale_factor=2 if mobile else 1,
                is_mobile=mobile,
                has_touch=mobile,
                color_scheme="light",
            )
            page = ctx.new_page()
            page.goto(f"{base}/login")
            page.get_by_label("Email").fill(EMAIL)
            page.get_by_label("Password").fill(PASSWORD)
            page.keyboard.press("Enter")
            page.wait_for_url(lambda u: "/login" not in u)

            page.goto(f"{base}/sets")
            page.locator("#set-list li.set", has_text=SET_NAME).click()
            page.locator("#set-song-list li.song").first.wait_for()
            page.locator("#team .member").first.wait_for()
            if mobile:
                snap(page, f"{label}-set.png", "Set tab on a phone, with this week's team")
            else:
                snap(page, f"{label}-set-team.png", "Songs, the open set and its Team panel (desktop)")

            page.goto(f"{base}/org")
            page.get_by_text("Sunday band").first.wait_for()
            snap(page, f"{label}-teams-page.png", f"Teams page: teams, people and members ({label})", full=True)
            if not mobile:
                page.get_by_role("button", name="Edit").first.click()
                page.locator(".team-editor").wait_for()
                snap(page, f"{label}-team-editor.png", "Editing a team (desktop)", full=True)
                page.goto(f"{base}/library")
                snap(page, f"{label}-library.png", "Library page: who can use this library (desktop)", full=True)

            # CCLI report on the Library page.
            page.goto(f"{base}/library")
            report = page.locator("section.ccli-report")
            report.locator("input[type=date]").nth(0).fill(REPORT_RANGE[0])
            report.locator("input[type=date]").nth(1).fill(REPORT_RANGE[1])
            report.get_by_role("button", name="Show report").click()
            report.locator("table.ccli-songs").wait_for()
            for summary in report.locator("details summary").all():
                summary.click()
            report.scroll_into_view_if_needed()
            page.wait_for_load_state("networkidle")
            report.screenshot(path=str(out / f"{label}-ccli-report.png"))
            shots.append((f"{label}-ccli-report.png", f"CCLI report for Dec 1 to Jan 31 on the Library page ({label})"))
            ctx.close()
        browser.close()
    return shots


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        raise SystemExit(__doc__)
    out = Path(args[0])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        proc, base = start_server(Path(tmp))
        try:
            seed(base)
            if "--seed-only" in sys.argv:
                print(f"Seeded {base}")
                return
            shots = capture(base, out)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    (out / "index.md").write_text("".join(f"{name}\t{caption}\n" for name, caption in shots))
    print("\n".join(f"{name}: {caption}" for name, caption in shots))


if __name__ == "__main__":
    main()

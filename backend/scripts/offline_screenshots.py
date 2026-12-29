"""Take screenshots of installing Redlark and using it offline, for pull request review.

Starts the hosted app (server mode, a throwaway SQLite database) with sample songs and sets,
signs in on a phone and a computer so the app saves the whole library (every song and set) on
the device, then stops the server and captures the sets and songs as they open with no connection
(including a song that's in no set). A third
browser keeps its files in a storage folder (a folder in the browser's private file system stands in
for one the user picks), and its set and song must open from that folder offline. Uses
Playwright's Chromium; the frontend must be built first (``npm run build`` in frontend/).

    uv run playwright install chromium
    uv run python scripts/offline_screenshots.py OUT_DIR

Writes OUT_DIR/*.png and OUT_DIR/index.md (one line per picture: file name and caption).
Exits with an error if the app doesn't open offline, so the check also tests the feature.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

EMAIL = "alex@example.org"
PASSWORD = "sample-password"
IPHONE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1"
)

# Public-domain hymns, so the pictures carry no licensed lyrics.
SONGS = [
    (
        "Amazing Grace",
        "John Newton",
        "G",
        "[V1]\n.G         C        G\n Amazing grace, how sweet the sound\n.G                  D\n That saved a wretch like me\n"
        ".G           C        G\n I once was lost, but now am found\n.G       D       G\n Was blind, but now I see\n",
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
    # In no set: offline, it opens because every song is saved.
    (
        "Fairest Lord Jesus",
        "Silesian folk hymn",
        "D",
        "[V1]\n.D        A     D\n Fairest Lord Jesus, Ruler of all nature\n",
    ),
]

# A one-page PDF, standing in for sheet music.
SHEET_PDF = b"""%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj
4 0 obj<</Length 52>>stream
BT /F1 24 Tf 72 700 Td (Amazing Grace - lead sheet) Tj ET
endstream endobj
5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj
trailer<</Root 1 0 R>>
%%EOF
"""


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
    # "localhost" (not 127.0.0.1) so the browser treats it as a secure site and allows a service worker.
    base = f"http://localhost:{port}"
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


def seed(base: str) -> str:
    """Load sample songs and sets. Returns the name of the next upcoming set."""
    c = httpx.Client(base_url=base, timeout=30)
    _ok(
        c.post(
            "/api/auth/signup",
            json={"email": EMAIL, "password": PASSWORD, "name": "Alex Rivera", "library_name": "Grace Church"},
        )
    )
    lib_id = _ok(c.get("/api/libraries"))[0]["id"]
    # Sign-up starts a library with a sample song; these pictures use their own songs instead.
    for song in _ok(c.get(f"/api/libraries/{lib_id}/songs")):
        _ok(c.delete(f"/api/libraries/{lib_id}/songs/{song['id']}"))
    song_ids = []
    for title, author, key, lyrics in SONGS:
        song_ids.append(
            _ok(
                c.post(
                    f"/api/libraries/{lib_id}/songs",
                    json={"title": title, "author": author, "key": key, "lyrics": lyrics},
                )
            )["id"]
        )
    r = c.post(
        f"/api/libraries/{lib_id}/songs/{song_ids[0]}/attachments",
        files={"file": ("Amazing Grace lead sheet.pdf", SHEET_PDF, "application/pdf")},
        data={"label": "Lead sheet"},
    )
    global SHEET_ACCEPTED
    SHEET_ACCEPTED = r.status_code < 400
    if r.status_code >= 400:
        print(f"Note: the sample PDF wasn't accepted ({r.status_code}: {r.text}); carrying on without it")

    def items(*idx: int) -> list[dict]:
        return [{"song_id": song_ids[i], "key": SONGS[i][2]} for i in idx]

    # Next Sunday and the one after, last Sunday, an older set and one with no date.
    today = date.today()
    sunday = today + timedelta(days=(6 - today.weekday()) % 7 or 7)
    upcoming = sunday.isoformat()
    sets = {
        (sunday - timedelta(days=21)).isoformat(): items(2, 3),
        (sunday - timedelta(days=7)).isoformat(): items(1, 2, 3),
        upcoming: items(0, 1, 2, 3),
        f"{(sunday + timedelta(days=7)).isoformat()} Communion": items(4, 3, 1),
        "Youth night": items(4, 0),
    }
    for name, set_items in sets.items():
        _ok(c.post(f"/api/libraries/{lib_id}/sets", json={"name": name, "items": set_items}))
    return upcoming


# The sample PDF was taken by the server (it can refuse attachments), so it must reach the folder too.
SHEET_ACCEPTED = False

# A folder inside the browser's private file system stands in for the one a user would pick, since
# a test can't answer the folder picker. The app and its service worker use it just the same.
FAKE_FOLDER_PICKER = """() => {
    window.showDirectoryPicker = async () =>
        (await navigator.storage.getDirectory()).getDirectoryHandle('Redlark songs', { create: true })
}"""
LIST_FOLDER = """async () => {
    const out = []
    const walk = async (dir, prefix) => {
        for await (const [name, h] of dir.entries()) {
            if (h.kind === 'directory') await walk(h, prefix + name + '/')
            else out.push(prefix + name)
        }
    }
    await walk(await (await navigator.storage.getDirectory()).getDirectoryHandle('Redlark songs'), '')
    return out.sort()
}"""
# What an older Redlark left when the app was closed in the middle of its first save into a folder: the
# library folders, but no .redlark/index.json noting them as Redlark's.
REMOVE_FOLDER_INDEX = """async () => {
    const root = await (await navigator.storage.getDirectory()).getDirectoryHandle('Redlark songs')
    await (await root.getDirectoryHandle('.redlark')).removeEntry('index.json')
}"""
LAST_SAVED = "() => (JSON.parse(localStorage.getItem('redlark.offline.saved') || '{}').at || '')"
# Songs, sets and files the browser still keeps itself (only the account and library list should be left).
BROWSER_COPIES = """async () => {
    const left = []
    for (const name of await caches.keys()) {
        if (name.startsWith('redlark-shell-')) continue
        for (const req of await (await caches.open(name)).keys()) {
            const path = new URL(req.url).pathname
            if (path !== '/api/info' && path !== '/api/libraries') left.push(path)
        }
    }
    return left
}"""


WRITE_FOLDER_FILE = """async ([path, text]) => {
    const names = path.split('/')
    let dir = await (await navigator.storage.getDirectory()).getDirectoryHandle('Redlark songs')
    for (const n of names.slice(0, -1)) dir = await dir.getDirectoryHandle(n, { create: true })
    const w = await (await dir.getFileHandle(names.at(-1), { create: true })).createWritable()
    await w.write(text)
    await w.close()
}"""
READ_FOLDER_FILE = """async (path) => {
    const names = path.split('/')
    let dir = await (await navigator.storage.getDirectory()).getDirectoryHandle('Redlark songs')
    for (const n of names.slice(0, -1)) dir = await dir.getDirectoryHandle(n)
    return (await (await dir.getFileHandle(names.at(-1))).getFile()).text()
}"""
REMOVE_FOLDER_FILE = """async (path) => {
    const names = path.split('/')
    let dir = await (await navigator.storage.getDirectory()).getDirectoryHandle('Redlark songs')
    for (const n of names.slice(0, -1)) dir = await dir.getDirectoryHandle(n)
    await dir.removeEntry(names.at(-1))
}"""
NEW_CHORDPRO = "{title: Crown Him with Many Crowns}\n[D]Crown Him with [G]many [D]crowns\n"


def capture(base: str, out: Path, stop_server, upcoming: str) -> list[tuple[str, str]]:
    from playwright.sync_api import sync_playwright

    shots: list[tuple[str, str]] = []

    def snap(page, name: str, caption: str, full: bool = False) -> None:
        page.wait_for_timeout(500)  # let panels settle (the set slider animates)
        page.screenshot(path=str(out / name), full_page=full)
        shots.append((name, caption))

    def wait_until(page, check: str, what: str, seconds: float = 60) -> None:
        # page.evaluate awaits an async check (wait_for_function would take its promise as true).
        deadline = time.monotonic() + seconds
        while not page.evaluate(check):
            if time.monotonic() > deadline:
                raise SystemExit(f"Timed out waiting for {what}")
            page.wait_for_timeout(250)

    def sign_in_and_save(page) -> None:
        page.goto(f"{base}/login")
        page.get_by_label("Email").fill(EMAIL)
        page.get_by_label("Password").fill(PASSWORD)
        page.keyboard.press("Enter")
        page.wait_for_url(lambda u: "/login" not in u)
        # What's new has been opened, so the menu's dot stays out of the pictures.
        page.evaluate("localStorage.setItem('redlark.whatsNewSeen', '999999')")
        # The service worker is installed and in charge of the page, and the library is saved.
        wait_until(
            page,
            """async () => {
                const reg = await navigator.serviceWorker.getRegistration()
                const keys = await caches.keys()
                return !!reg?.active && keys.some((k) => k.startsWith('redlark-shell-'))
                    && !!localStorage.getItem('redlark.offline.saved')
            }""",
            "the service worker to install and the songs and sets to be saved",
        )
        page.reload()
        wait_until(page, "() => !!navigator.serviceWorker.controller", "the service worker to take over the page")

    def open_set_list(page) -> None:
        page.goto(f"{base}/sets")
        page.get_by_role("button", name="Open a set").click()
        page.locator("#set-list li.set").first.wait_for()

    def open_set_and_song(page, mobile: bool) -> None:
        open_set_list(page)
        page.locator("#set-list li.set", has_text=upcoming).first.click()
        page.locator("#set-song-list li.song").first.wait_for()
        if mobile:
            snap(page, "offline-phone-set.png", "Phone with no signal: the upcoming set opens from the device")
        page.locator("#set-song-list li.song .song-title-container").first.click()
        page.locator("#preview").get_by_text("Amazing Grace").first.wait_for(timeout=15_000)

    def folder_changes(page) -> None:
        """Edits made in the storage folder go into Redlark: an edited song, a new ChordPro file, and a
        deleted song, which waits for the user's answer (checked through the server's answers)."""
        song = "Grace Church/Songs/Come Thou Fount"
        text = page.evaluate(READ_FOLDER_FILE, song)
        page.evaluate(
            WRITE_FOLDER_FILE, [song, text.replace("every blessing", "every blessing (edited in the folder)")]
        )
        page.evaluate(WRITE_FOLDER_FILE, ["Grace Church/Songs/crown him.cho", NEW_CHORDPRO])
        page.evaluate(REMOVE_FOLDER_FILE, "Grace Church/Songs/Be Thou My Vision")
        page.goto(f"{base}/libraries")
        box = page.locator(".storage-folder")
        box.get_by_text("Each library has its own folder here").wait_for()
        page.wait_for_function("() => !document.querySelector('.mini-loader')")
        page.get_by_role("button", name="Save now").click()
        box.locator(".folder-questions li", has_text="Be Thou My Vision").wait_for()
        page.wait_for_function("() => !document.querySelector('.mini-loader')")
        lib = page.request.get(f"{base}/api/libraries").json()[0]["id"]
        songs = {s["title"]: s["id"] for s in page.request.get(f"{base}/api/libraries/{lib}/songs").json()}
        if "Crown Him with Many Crowns" not in songs:
            raise SystemExit(f"The new ChordPro file wasn't brought in: {sorted(songs)}")
        if "Be Thou My Vision" not in songs:
            raise SystemExit("A song deleted from the folder was deleted from Redlark without asking")
        fount = page.request.get(f"{base}/api/libraries/{lib}/songs/{songs['Come Thou Fount']}").json()
        if "edited in the folder" not in json.dumps(fount):
            raise SystemExit("The song edited in the folder wasn't changed in Redlark")
        paths = page.evaluate(LIST_FOLDER)
        if "Grace Church/Songs/Crown Him with Many Crowns" not in paths or "Grace Church/Songs/crown him.cho" in paths:
            raise SystemExit(f"The ChordPro file wasn't replaced by Redlark's own file: {paths}")
        page.get_by_role("heading", name="This device", exact=True).evaluate(
            "el => el.scrollIntoView({ block: 'start' })"
        )
        snap(
            page,
            "offline-folder-changes.png",
            "Edits in the folder went into Redlark; a song deleted from the folder waits for an answer",
        )
        box.get_by_role("button", name="Put it back").click()
        page.wait_for_function("() => !document.querySelector('.folder-questions')")
        page.wait_for_function("() => !document.querySelector('.mini-loader')")
        if "Grace Church/Songs/Be Thou My Vision" not in page.evaluate(LIST_FOLDER):
            raise SystemExit("Put it back didn't write the song into the folder again")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        phone = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            user_agent=IPHONE_UA,
            color_scheme="light",
        )
        desktop = browser.new_context(viewport={"width": 1366, "height": 860}, color_scheme="light")

        # Online: install help on a phone, and what Settings shows is saved.
        ph = phone.new_page()
        sign_in_and_save(ph)
        ph.goto(f"{base}/")
        ph.get_by_text("Install Redlark to open your sets with no signal").wait_for()
        snap(ph, "offline-phone-install-hint.png", "Phone in Safari: a one-time hint to install Redlark")
        ph.get_by_role("link", name="How").click()
        ph.locator(".install-dialog").wait_for()
        snap(ph, "offline-phone-install-steps.png", "Install steps on an iPhone (Share, then Add to Home Screen)")
        ph.get_by_role("button", name="Close").click()
        ph.goto(f"{base}/libraries")
        ph.get_by_text("On this device:").first.wait_for()
        snap(ph, "offline-phone-libraries.png", "Libraries page on a phone", full=True)

        dk = desktop.new_page()
        sign_in_and_save(dk)
        dk.goto(f"{base}/libraries")
        dk.get_by_text("On this device:").first.wait_for()
        snap(
            dk,
            "offline-desktop-libraries.png",
            "Libraries page: rename, what this device keeps, and what's saved",
            full=True,
        )

        # A storage folder: songs, sets and files saved as files in a folder, and nothing of the library
        # left in the browser's own storage.
        folder_ctx = browser.new_context(viewport={"width": 1366, "height": 860}, color_scheme="light")
        fd = folder_ctx.new_page()
        sign_in_and_save(fd)
        fd.goto(f"{base}/libraries")
        box = fd.locator(".storage-folder")
        box.get_by_role("button", name="Choose a folder").wait_for()
        fd.evaluate(FAKE_FOLDER_PICKER)
        box.get_by_role("button", name="Choose a folder").click()
        box.get_by_text("Each library has its own folder here").wait_for()
        wait_until(
            fd,
            "() => localStorage.getItem('redlark.offline.target') === '\"folder\"' && !document.querySelector('.mini-loader')",
            "the songs and sets to be saved into the storage folder",
        )
        paths = fd.evaluate(LIST_FOLDER)
        print("Storage folder:\n  " + "\n  ".join(paths))
        for needed in (
            "Grace Church/Songs/Amazing Grace",
            "Grace Church/Songs/Fairest Lord Jesus",
            f"Grace Church/Sets/{upcoming}",
            ".redlark/index.json",
        ):
            if needed not in paths:
                raise SystemExit(f"{needed} isn't in the storage folder")
        if SHEET_ACCEPTED and not any(p.startswith("Grace Church/Attachments/Amazing Grace/") for p in paths):
            raise SystemExit("The sample PDF isn't in the storage folder's Attachments")
        # Saving again, after a reload and after a first save whose index was never written, keeps each
        # library in its one folder (no "Grace Church (2)"), and asks nothing about files Redlark wrote.
        top = sorted({p.split("/")[0] for p in paths})
        fd.evaluate(REMOVE_FOLDER_INDEX)
        for _ in range(3):
            fd.reload()
            box.get_by_text("Each library has its own folder here").wait_for()
            save_now = fd.get_by_role("button", name="Save now")
            save_now.wait_for()  # the save the app starts by itself when it opens is done
            before = fd.evaluate(LAST_SAVED)
            save_now.click()
            wait_until(
                fd,
                f"() => ({LAST_SAVED})() !== {json.dumps(before)} && !document.querySelector('.mini-loader')",
                "the storage folder to be saved again",
            )
        again = fd.evaluate(LIST_FOLDER)
        if sorted({p.split("/")[0] for p in again}) != top:
            raise SystemExit(f"Saving again made other folders: {sorted({p.split('/')[0] for p in again})}, was {top}")
        if ".redlark/index.json" not in again:
            raise SystemExit("Saving again didn't write .redlark/index.json")
        if fd.locator(".folder-questions li").count():
            raise SystemExit("Saving again asked about files Redlark wrote itself")
        print("Saved three more times; folders: " + ", ".join(top))
        left = fd.evaluate(BROWSER_COPIES)
        if left:
            raise SystemExit(f"The browser still keeps songs or files of its own: {left}")
        fd.get_by_role("heading", name="This device", exact=True).evaluate(
            "el => el.scrollIntoView({ block: 'start' })"
        )
        snap(
            fd, "offline-folder-libraries.png", "Libraries page: files kept in a folder the user picked (Redlark songs)"
        )
        shown = [p for p in paths if not p.startswith(".redlark/")]
        fd.set_content(
            "<body style='font: 15px system-ui; padding: 24px'><h3>What the folder Redlark songs holds</h3><pre>"
            + "\n".join(shown).replace("&", "&amp;").replace("<", "&lt;")
            + "</pre><p>Plus .redlark/, what the app reads with no signal.</p></body>"
        )
        snap(fd, "offline-folder-files.png", "The storage folder's files: OpenSong songs and sets, and sheet music")
        folder_changes(fd)

        # Offline: the server is gone, and the phone has no signal either.
        stop_server()
        phone.set_offline(True)
        open_set_and_song(ph, mobile=True)
        snap(ph, "offline-phone-song.png", "Phone with no signal: a song from the set, with the offline notice")

        open_set_and_song(dk, mobile=False)
        dk.get_by_text("Can't reach Redlark right now").wait_for()
        snap(dk, "offline-desktop-set.png", "Computer with the server unreachable: set and song from the device")
        dk.locator("#songs .song-title-container", has_text="Fairest Lord Jesus").first.click()
        dk.locator("#preview").get_by_text("Fairest Lord Jesus").first.wait_for(timeout=15_000)
        snap(
            dk,
            "offline-desktop-any-song.png",
            "Computer offline: a song that's in no set opens too (every song is saved)",
        )

        # The storage folder's set and song, read from the folder with the server gone.
        open_set_and_song(fd, mobile=False)
        snap(fd, "offline-folder-song.png", "Server unreachable: the set and song open from the storage folder")

        phone.close()
        desktop.close()
        folder_ctx.close()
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

        def stop_server() -> None:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)

        try:
            upcoming = seed(base)
            shots = capture(base, out, stop_server, upcoming)
        finally:
            stop_server()
    (out / "index.md").write_text("".join(f"{name}\t{caption}\n" for name, caption in shots))
    print("\n".join(f"{name}: {caption}" for name, caption in shots))


if __name__ == "__main__":
    main()

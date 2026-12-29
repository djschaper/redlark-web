# Redlark

Plan worship sets from an OpenSong song library: browse and search songs, preview them in any
key, with chords or lyrics only, build sets, and print/export them.

Version 2 runs two ways from one codebase:

| | Where data lives | Accounts |
|---|---|---|
| **Website** (hosted) | Postgres, shared team libraries | Email + password; roles *viewer / editor / owner* |
| **Desktop** | An OpenSong folder (`Songs/`, `Sets/`, read and written in place, so OpenSong itself keeps working) or a local library file | None (optionally a website account, for sync) |

The desktop app always runs its own bundled UI, so it never changes when the website is updated.
To share with a team, connect it to your website account and link a desktop library to an online
library; the two then **sync** both ways (Settings → Sync with an online account). Songs match
by their OpenSong `uuid`, sets by name; anything changed on both sides since the last sync is
listed so you can choose which version to keep. Deletions are not synced.

## Features

- Song list with search and the "recently used" dot (fades over the last 12 dated sets)
- Preview with key transposition, **chords / lyrics-only** toggle, dark mode, YouTube link
- Sets: drag songs in (or tap **+** on phones), reorder, choose a key per song, save/open
  (OpenSong set files), print, PDF, copy an *Order / Song / Key* table with YouTube links
- **Import** OpenSong songs/sets and **ChordPro** files (`.cho .chordpro .chopro .pro .crd`),
  individually, as folders, or zipped
- **Export** one song, a selection, a set, or the whole library as **OpenSong**, **ChordPro**,
  **PDF** (chords or lyrics only) or a **self-contained HTML** page (with its own key selector)
- **Reports** tab: **song usage** for a date range, each song used in the dated sets with its CCLI
  number, sets used and dates, for reporting to CCLI; download as CSV or print
- Song editor (OpenSong or ChordPro syntax)
- Phone-friendly layout: below 900px the Songs / Set / Preview panels become tabs
- **Installable app with offline sets** (the website): add Redlark to a phone's home screen (or
  install it from Chrome / Edge) and it opens in its own window. It keeps whole libraries on the
  device (every song, set and sheet music PDF, and recordings too if turned on in Settings), so
  they open with no signal. The **Libraries** page (menu → Libraries) sets, per device, what to keep
  of each library, and which library opens first; owners and admins rename libraries there. Changes still need a connection. See
  [Offline use](#offline-use-the-website).

## Layout

```
backend/    Python package `redlark`: FastAPI API, Typer CLI, parsers, storage, sync, desktop shell
  redlark/core/      OpenSong + ChordPro parsing, transposition, lyrics-only projection
  redlark/storage/   OpenSong folder store and SQL store (Postgres / SQLite)
  redlark/api/       HTTP routes
  redlark/render/    payloads for the renderer, HTML documents, PDF via Playwright
  packaging/         PyInstaller spec + Inno Setup installer script
frontend/   Vue 3 + Vite + TypeScript
  src/components/SongSheet.vue   the one song renderer (preview, print, PDF and HTML export)
  standalone/                    single-file viewer used for exported HTML and PDFs
shared/fixtures/   test data used by both pytest and vitest
legacy/     Redlark v1 (Electron) for reference; to be removed
```

## Developing

Requirements: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node **22.12+** (or 20.19+),
and Microsoft Edge or Chrome for PDFs (or `uv run playwright install chromium`).

```bash
cd frontend && npm install && npm run build      # builds into backend/redlark/static
cd backend && uv sync
```

Run the offline/local app against an OpenSong folder (use a *copy* while developing):

```bash
uv --directory backend run redlark serve --mode local --library "D:/path/to/OpenSong" --data-dir ./.devdata
```

For frontend hot reload, run that on port 8000 and `npm run dev` in `frontend/` (proxies `/api`).

Run the hosted mode locally with SQLite:

```bash
REDLARK_MODE=server REDLARK_ALLOW_SIGNUP=true uv --directory backend run redlark serve
```

Tests:

```bash
uv --directory backend run pytest
npm --prefix frontend test
```

### CLI

```bash
redlark serve        # web app (local or server mode)
redlark desktop      # desktop window
redlark export LIBRARY OUT -f opensong|chordpro|pdf|html [--song NAME]... [--set NAME] [--lyrics] [--combine]
redlark import LIBRARY FILES... [--overwrite]
redlark migrate      # Postgres schema (Alembic)
redlark create-user EMAIL --library "Church name" [--org "Org name"] [--admin]
redlark set-admin EMAIL [--remove]   # site admin: sees every library and the Admin page
redlark delete-user EMAIL [--yes]   # also deletes organizations it's the only member of
redlark set-password EMAIL                          # reset a password by hand (when email isn't set up)
redlark set-email EMAIL NEW_EMAIL                   # change someone's sign-in email by hand (users change their own on the Account page)
redlark set-org-storage "Org name or id" MB|0|default   # one organization's song file space
redlark upload-library OPENSONG_FOLDER LIBRARY_ID   # bulk copy into a hosted library
```

`LIBRARY` is an OpenSong folder or a `.db` file.

## Offline use (the website)

The built app has a service worker, `frontend/pwa/sw.js`, which the `redlark-service-worker`
plugin in `frontend/vite.config.ts` writes into the build as `sw.js` with the list of files to
keep (so no extra packages). It is registered by `src/stores/offline.ts` in server mode only (the
desktop app removes any it finds) and never in `npm run dev`.

- **App files** are saved when the worker installs; each build gets a new version.
- **Reads** (`GET /api/info`, libraries, songs, sets, tags) go to the server first and fall back
  to the device's copy when there's no connection, or after 4 seconds on a slow one. Answers from
  the device carry `x-redlark-offline: 1`, which shows the offline notice.
- **Saving ahead**: while online (on opening the app, coming back online, at most every 10
  minutes) the page downloads `GET /api/libraries/{id}/offline` for each library kept on this
  device: every song and set, in one request with an ETag so an unchanged library costs a 304
  (`?sets=N` limits it to the N newest sets). It keeps each song and set at its own address, plus
  every song's PDFs. The Libraries page sets each library to **Off**, **Songs and sheet music**
  (the default) or **Also recordings**, stored on the device; Off removes that library's copies.
- **Changes** always go to the server; with no connection they fail with a plain message.
- Logging out, or signing in as someone else, removes everything saved on the device.

iPhones install from Safari's **Share → Add to Home Screen** (the app shows these steps). Safari
may clear a web app's saved data if it isn't opened for a few weeks; opening it with signal
saves the sets again. The `Offline screenshots` check (`backend/scripts/offline_screenshots.py`)
installs the app in Chromium, stops the server and checks that sets and songs still open.

## Configuration (environment, prefix `REDLARK_`)

| Variable | Default | |
|---|---|---|
| `MODE` | `local` | `server` = hosted with accounts |
| `DATABASE_URL` | `sqlite:///./redlark.db` | e.g. `postgresql+psycopg://user:pass@host/db` |
| `DATA_DIR` | `%APPDATA%\RedlarkV2` | local mode settings |
| `ALLOW_SIGNUP` | `false` | let anyone create an account + library |
| `COOKIE_SECURE` | `false` | set `true` behind HTTPS |
| `SESSION_DAYS` | `30` | |
| `PDF_BROWSER_CHANNEL` | *(auto)* | `chromium`, `msedge` or `chrome` |
| `ATTACHMENT_MAX_MB` | `50` | largest song file (audio or PDF) |
| `ATTACHMENTS_MAX_TOTAL_MB` | `10240` | all song files on the server |
| `ORG_STORAGE_MB` | `2048` | song file space for each organization (`0` = no cap); change one with `redlark set-org-storage` |
| `RATE_LIMITS` | `true` | slow down repeated sign-ups, failed log-ins and email requests from one address or email |
| `SIGNUP_LIMIT_PER_HOUR` | `10` | sign-ups from one address per hour |
| `PUBLIC_URL` | | the site's address, e.g. `https://redlark.ca`, for links in emails |
| `MAIL_FROM` | | sender, e.g. `Redlark <no-reply@redlark.ca>` |
| `SMTP_HOST` | | e.g. `email-smtp.us-west-2.amazonaws.com` (Amazon SES) |
| `SMTP_PORT` | `587` | |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | | SMTP credentials (SES: from **SMTP settings**, not your AWS keys) |
| `SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (port 465) or `none` |
| `MAIL_BACKEND` | `smtp` | `console` writes emails to the log instead of sending (for trying it out) |

**Email.** With `PUBLIC_URL`, `MAIL_FROM` and `SMTP_HOST` set, new sign-ups confirm their email
address before they can log in (accounts made by an owner or with `create-user` don't need to), and
the log-in page offers **Forgot password?**. Links work once; confirmation links last 48 hours and
reset links 1 hour. The Account page's **Change email** checks the password, sends a link (24 hours)
to the new address and a note to the current one, and switches the account when the link is opened.
Without email, sign-up signs in right away, passwords are reset with `redlark set-password` and
sign-in emails are changed with `redlark set-email`.

**Rate limits** are counted in the app process (one uvicorn worker), by the address uvicorn gets
from `--proxy-headers`. Behind Caddy that is the visitor's address; Caddy replaces any
`X-Forwarded-For` a visitor sends. Only failed log-ins count against the log-in limit.

On first start the desktop app picks up the OpenSong folder and dark-mode setting from Redlark v1.

## Deploying the website (AWS)

The `Dockerfile` builds one image (Vue app + FastAPI + Chromium for PDFs). It runs migrations on
start. `docker compose up --build` runs it locally with Postgres.

On AWS: an ECR repository, an RDS Postgres instance, and an App Runner service (port 8000) using
the image, with `REDLARK_DATABASE_URL` and `REDLARK_COOKIE_SECURE=true` set. The **Deploy to
AWS** GitHub workflow builds, pushes and redeploys (see the comments in
`.github/workflows/deploy.yml` for the required settings). Then create the first account:

```bash
redlark create-user you@example.org --library "Church name" --admin
redlark upload-library "D:/path/to/OpenSong" <library id>
```

A site admin (`--admin`) gets an **Admin** page in the menu. It lists every account and
organization, and makes accounts with their own organization and first library, adds accounts to
organizations, sets passwords, and turns accounts off or deletes them.

## Desktop releases

Tag `v2.x.y` and push: CI builds `Redlark-Setup-<version>.exe` (PyInstaller + Inno Setup) into a
draft GitHub release. The app checks GitHub releases on start and shows a banner when a newer
version exists. Locally:

```bash
cd frontend && npm run build
cd backend && uv sync --extra desktop && uv run pyinstaller packaging/redlark.spec --noconfirm
iscc packaging/installer.iss
```

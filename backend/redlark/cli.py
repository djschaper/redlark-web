"""Redlark command line: run the server/desktop app, import/export, manage users."""

from __future__ import annotations

import os
from pathlib import Path

import typer

from . import __version__

app = typer.Typer(help="Redlark worship set planner.", no_args_is_help=True, add_completion=False)


def _store_for_path(path: Path):
    """An OpenSong folder, or a .db file (SQLite library)."""
    from .db.session import create_all, make_engine, make_sessionmaker
    from .storage.folder import FolderStore
    from .storage.sql import SqlStore

    if path.suffix == ".db":
        engine = make_engine(f"sqlite:///{path}")
        create_all(engine)
        sessions = make_sessionmaker(engine)
        from .storage.attachments import AttachmentConfig

        return SqlStore(
            sessions,
            SqlStore.ensure_library(sessions, path.stem),
            attachments=AttachmentConfig(path.parent / "Attachments"),
        )
    if not (path / "Songs").is_dir():
        raise typer.BadParameter(f"{path} is not an OpenSong folder (no Songs/ inside)")
    return FolderStore(path)


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Interface to bind."),
    port: int = typer.Option(8000, help="Port."),
    mode: str = typer.Option(
        None, help="'server' (hosted, with accounts) or 'local' (no auth). Default: REDLARK_MODE."
    ),
    library: Path | None = typer.Option(None, help="Local mode: add/select this OpenSong folder as a library."),
    reload: bool = typer.Option(False, help="Auto-reload on code changes (development)."),
    data_dir: Path | None = typer.Option(None, help="Local mode: settings folder (default: per-user app data)."),
) -> None:
    """Run the web app."""
    import uvicorn

    if data_dir:
        os.environ["REDLARK_DATA_DIR"] = str(data_dir)
    if mode:
        os.environ["REDLARK_MODE"] = mode
    if library:
        _register_local_library(library)
    uvicorn.run("redlark.app:create_app", factory=True, host=host, port=port, reload=reload)


def _register_local_library(path: Path) -> None:
    from .config import get_settings
    from .local_settings import LocalLibrary, LocalSettingsStore

    path = path.resolve()
    store = LocalSettingsStore(get_settings().data_dir)
    s = store.load()
    lib = next((x for x in s.libraries if Path(x.path) == path), None)
    if lib is None:
        kind = "sqlite" if path.suffix == ".db" else "folder"
        lib = LocalLibrary(name=path.stem if kind == "sqlite" else path.name, kind=kind, path=str(path))
        s.libraries.append(lib)
    s.active_library = lib.id
    store.save(s)


@app.command()
def desktop(
    port: int = typer.Option(0, help="Local port (0 = pick a free one)."),
    data_dir: Path | None = typer.Option(None, help="Settings folder (default: per-user app data)."),
) -> None:
    """Open the desktop app window."""
    if data_dir:
        os.environ["REDLARK_DATA_DIR"] = str(data_dir)
    from .desktop import run

    run(port=port)


@app.command("export")
def export_cmd(
    library: Path = typer.Argument(..., help="OpenSong folder or .db library."),
    out: Path = typer.Argument(..., help="Output file or folder."),
    format: str = typer.Option("html", "--format", "-f", help="opensong | chordpro | pdf | html"),
    songs: list[str] = typer.Option([], "--song", "-s", help="Song id/name (repeatable). Default: all songs."),
    set_name: str | None = typer.Option(None, "--set", help="Export this set (in its keys)."),
    lyrics: bool = typer.Option(False, help="Lyrics only (pdf/html)."),
    combine: bool = typer.Option(False, help="pdf/html: one document instead of one file per song."),
) -> None:
    """Export songs, a set, or the whole library (replaces tools/batch-export-html.js)."""
    import io
    import zipfile

    from .exchange import ExportItem, export_library, export_set, export_songs

    store = _store_for_path(library)
    mode = "lyrics" if lyrics else "chords"
    if set_name:
        set_id = next((s.id for s in store.list_sets() if s.name == set_name), None)
        if not set_id:
            raise typer.BadParameter(f"No set named {set_name!r}")
        f = export_set(store, store.get_set(set_id), format, mode=mode, combine=combine)  # type: ignore[arg-type]
    elif songs:
        ids = []
        for s in songs:
            sid = store.find_song_id(title=s) or s
            ids.append(ExportItem(sid))
        f = export_songs(store, ids, format, mode=mode, combine=combine)  # type: ignore[arg-type]
    elif format in ("opensong", "chordpro"):
        f = export_library(store, format, name=library.name)  # type: ignore[arg-type]
    else:
        f = export_songs(
            store,
            [ExportItem(s.id) for s in store.list_songs()],
            format,
            mode=mode,  # type: ignore[arg-type]
            combine=combine,
            name=library.name,
        )

    if f.filename.endswith(".zip") and (out.is_dir() or not out.suffix):
        out.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(f.content)) as zf:
            zf.extractall(out)
            typer.echo(f"Wrote {len(zf.namelist())} files to {out}")
        return
    target = out / f.filename if out.is_dir() else out
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(f.content)
    typer.echo(f"Wrote {target}")


@app.command("import")
def import_cmd(
    library: Path = typer.Argument(..., help="Target OpenSong folder or .db library."),
    files: list[Path] = typer.Argument(..., help="OpenSong/ChordPro files, folders, or zips."),
    overwrite: bool = typer.Option(False, help="Overwrite songs/sets that already exist (default: skip)."),
) -> None:
    """Import OpenSong or ChordPro files into a library."""
    from .exchange import analyse, apply_import, read_upload

    store = _store_for_path(library)
    uploads = []
    for p in files:
        paths = [x for x in p.rglob("*") if x.is_file()] if p.is_dir() else [p]
        uploads.extend((str(x.relative_to(p.parent)), x.read_bytes()) for x in paths)
    candidates = analyse(store, read_upload(uploads))
    decisions = {c.source: ("overwrite" if overwrite else "skip") for c in candidates if c.existing_id}
    for c in candidates:
        state = "error: " + c.error if c.error else ("exists" if c.existing_id else "new")
        typer.echo(f"  {c.kind:4} {c.format:8} {c.title}  [{state}]")
    typer.echo(apply_import(store, candidates, decisions))


@app.command()
def migrate(
    adopt_existing: bool = typer.Option(
        False,
        "--adopt-existing",
        help="Adopt a database whose tables were made without migrations (e.g. by `redlark serve` on SQLite): "
        "mark it as at the migration its tables match, then apply the rest.",
    ),
) -> None:
    """Apply database migrations (REDLARK_DATABASE_URL, Postgres or SQLite)."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    from .config import get_settings
    from .db.session import make_engine

    cfg = Config(str(Path(__file__).resolve().parent / "db" / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parent / "db" / "migrations"))

    engine = make_engine(get_settings().database_url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()
    if "users" in tables and "alembic_version" not in tables:
        if not adopt_existing:
            typer.echo(
                "This database already has tables but no migration history. If it was made by `redlark serve` "
                "on SQLite with this version, run `redlark migrate --adopt-existing` once.",
                err=True,
            )
            raise typer.Exit(1)
        # Stamp the newest revision whose tables are already there, then run the rest, so a database
        # made by an older version (e.g. a copy of a desktop server's file) still gets later data changes.
        rev = "0003" if "organizations" in tables else "0002" if "attachments" in tables else "0001"
        command.stamp(cfg, rev)
        typer.echo(f"Existing database marked as at migration {rev}")
    command.upgrade(cfg, "head")
    _organize_libraries()
    typer.echo("Database is up to date")


def _organize_libraries() -> None:
    """Put any library that isn't in an organization yet into one (see orgs.adopt_unorganized)."""
    from .config import get_settings
    from .db.session import make_engine, make_sessionmaker
    from .orgs import adopt_unorganized

    engine = make_engine(get_settings().database_url)
    try:
        with make_sessionmaker(engine)() as db:
            if adopt_unorganized(db):
                db.commit()
                typer.echo("Put libraries without an organization into one")
    finally:
        engine.dispose()


@app.command("backup")
def backup_cmd(
    dest: Path = typer.Argument(..., help="Where to write the copy, for example /data/backup.db."),
) -> None:
    """Take a consistent copy of the hosted SQLite database (REDLARK_DATABASE_URL) and check it."""
    from .backup import BackupError, backup_sqlite, sqlite_path
    from .config import get_settings

    try:
        backup_sqlite(sqlite_path(get_settings().database_url), dest)
    except BackupError as exc:
        typer.echo(f"Backup failed: {exc}", err=True)
        raise typer.Exit(1)
    typer.echo(f"Backed up to {dest}")


@app.command("check-backup")
def check_backup_cmd(path: Path = typer.Argument(..., help="A backup .db file (gunzipped).")) -> None:
    """Check that a backup is a whole Redlark database that can be restored. Exits 1 if it isn't."""
    from .backup import check_backup

    report = check_backup(path)
    for line in report.lines():
        typer.echo(line)
    if not report.ok:
        raise typer.Exit(1)


@app.command("create-user")
def create_user_cmd(
    email: str,
    password: str = typer.Option(..., prompt=True, hide_input=True, confirmation_prompt=True),
    name: str = typer.Option("", help="Display name."),
    admin: bool = typer.Option(False, help="Site admin (gets the Admin page for accounts; opens no other organization's libraries)."),
    library: str = typer.Option("", help="Create a library with this name owned by the user, in a new organization."),
    org: str = typer.Option("", help='Name for that new organization (default: "<name>\'s organization").'),
) -> None:
    """Create a user in the hosted database (REDLARK_DATABASE_URL). The Admin page does the same."""
    from .admin import AdminError, create_account
    from .config import get_settings
    from .db.session import make_engine, make_sessionmaker

    sessions = make_sessionmaker(make_engine(get_settings().database_url))
    with sessions() as db:
        try:
            create_account(db, email, password, name, org_name=org, library_name=library, is_admin=admin)
        except AdminError as exc:
            raise typer.BadParameter(str(exc))
        db.commit()
    typer.echo(f"Created {email}")


@app.command("set-admin")
def set_admin_cmd(
    email: str,
    remove: bool = typer.Option(False, "--remove", help="Take site admin away instead."),
) -> None:
    """Make an existing account a site admin (it gets the Admin page), or take that away."""
    from sqlalchemy import select

    from .admin import AdminError, set_admin
    from .config import get_settings
    from .db.models import User
    from .db.session import make_engine, make_sessionmaker

    sessions = make_sessionmaker(make_engine(get_settings().database_url))
    with sessions() as db:
        user = db.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise typer.BadParameter(f"No user with email {email}")
        try:
            set_admin(db, user, not remove)
        except AdminError as exc:
            raise typer.BadParameter(str(exc))
        db.commit()
    typer.echo(f"{email} is {'no longer ' if remove else ''}a site admin")


@app.command("delete-user")
def delete_user_cmd(
    email: str,
    yes: bool = typer.Option(False, "--yes", help="Don't ask before deleting."),
) -> None:
    """Delete an account for good, with any organization where it's the only member (and its libraries)."""
    from sqlalchemy import select

    from .accounts import remove_library_files
    from .admin import AdminError, delete_account, plan_delete
    from .config import get_settings
    from .db.models import User
    from .db.session import make_engine, make_sessionmaker

    settings = get_settings()
    sessions = make_sessionmaker(make_engine(settings.database_url))
    with sessions() as db:
        user = db.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise typer.BadParameter(f"No user with email {email}")
        plan = plan_delete(db, user)
        if plan.delete_orgs and not yes:
            names = ", ".join(o.name for o in plan.delete_orgs)
            typer.confirm(f"This also deletes {names} and every library in it. Go ahead?", abort=True)
        try:
            plan = delete_account(db, user)
        except AdminError as exc:
            raise typer.BadParameter(str(exc))
        db.commit()
    remove_library_files(settings.server_attachments_dir(), plan.deleted_library_ids)
    typer.echo(f"Deleted {email}")


@app.command("set-password")
def set_password_cmd(
    email: str,
    password: str = typer.Option(..., prompt=True, hide_input=True, confirmation_prompt=True),
) -> None:
    """Set a new password for a user in the hosted database and sign them out everywhere."""
    from .auth import set_password
    from .config import get_settings
    from .db.session import make_engine, make_sessionmaker

    sessions = make_sessionmaker(make_engine(get_settings().database_url))
    with sessions() as db:
        try:
            set_password(db, email, password)
        except ValueError as exc:
            raise typer.BadParameter(str(exc))
        db.commit()
    typer.echo(f"Password updated for {email}")


@app.command("set-email")
def set_email_cmd(email: str, new_email: str) -> None:
    """Change a user's sign-in email in the hosted database (for example, to put back an address
    someone else changed). Users change their own from the Account page."""
    from sqlalchemy import select

    from .auth import change_email, normalize_email
    from .config import get_settings
    from .db.models import User
    from .db.session import make_engine, make_sessionmaker

    sessions = make_sessionmaker(make_engine(get_settings().database_url))
    with sessions() as db:
        user = db.scalar(select(User).where(User.email == normalize_email(email)))
        if user is None:
            raise typer.BadParameter(f"No user with email {email}")
        try:
            change_email(db, user, new_email)
        except ValueError as exc:
            raise typer.BadParameter(str(exc))
        db.commit()
    typer.echo(f"{email} now signs in as {normalize_email(new_email)}")


@app.command("unsuppress-email")
def unsuppress_email_cmd(email: str) -> None:
    """Email an address again after Amazon SES reported it as bouncing or complaining (the Admin page
    lists them too)."""
    from .config import get_settings
    from .db.session import make_engine, make_sessionmaker
    from .suppressions import allow

    sessions = make_sessionmaker(make_engine(get_settings().database_url))
    with sessions() as db:
        if not allow(db, email):
            raise typer.BadParameter(f"{email} isn't blocked")
        db.commit()
    typer.echo(f"Redlark will email {email} again")


@app.command("set-org-storage")
def set_org_storage_cmd(
    org: str = typer.Argument(..., help="Organization name or id."),
    mb: str = typer.Argument(..., help="Song file space in MB, 0 for no cap, or 'default' for the server's default."),
) -> None:
    """Give one organization more (or less) space for song files than REDLARK_ORG_STORAGE_MB."""
    from sqlalchemy import or_, select

    from .config import get_settings
    from .db.models import Organization
    from .db.session import make_engine, make_sessionmaker
    from .orgs import storage_limit_bytes, storage_used_bytes

    settings = get_settings()
    sessions = make_sessionmaker(make_engine(settings.database_url))
    with sessions() as db:
        found = db.scalars(select(Organization).where(or_(Organization.id == org, Organization.name == org))).all()
        if len(found) != 1:
            raise typer.BadParameter(f"{len(found)} organizations match {org!r}; use its id")
        row = found[0]
        if mb.strip().lower() == "default":
            row.storage_limit_mb = None
        else:
            try:
                row.storage_limit_mb = max(0, int(mb))
            except ValueError:
                raise typer.BadParameter("Give a number of MB, 0, or 'default'")
        db.commit()
        limit = storage_limit_bytes(row, settings.org_storage_mb)
        used = storage_used_bytes(db, row.id) // (1024 * 1024)
    cap = "no cap" if limit is None else f"{limit // (1024 * 1024)} MB"
    typer.echo(f"{row.name}: {cap} for song files ({used} MB used)")


@app.command("upload-library")
def upload_library(
    source: Path = typer.Argument(..., help="OpenSong folder to copy into an online library."),
    library_id: str = typer.Argument(..., help="Target library id in the hosted database."),
) -> None:
    """Bulk copy an OpenSong folder into a hosted library (run where REDLARK_DATABASE_URL points)."""
    from .config import get_settings
    from .db.session import make_engine, make_sessionmaker
    from .storage.attachments import AttachmentConfig
    from .storage.sql import SqlStore
    from .sync import apply_sync, plan_sync  # noqa: F401  (shared semantics)

    settings = get_settings()
    src = _store_for_path(source)
    mb = 1024 * 1024
    dst = SqlStore(
        make_sessionmaker(make_engine(settings.database_url)),
        library_id,
        attachments=AttachmentConfig(
            settings.server_attachments_dir(), settings.attachment_max_mb * mb, settings.attachments_max_total_mb * mb
        ),
    )
    n = files = 0
    for s in src.list_songs():
        new_id = dst.save_song(src.get_song(s.id), dst.find_song_id(uuid=s.uuid), keep_timestamp=True)
        n += 1
        for a in src.list_attachments(s.id):
            with src.attachment_path(a.id).open("rb") as f:
                dst.put_attachment(
                    new_id, f, a.filename, label=a.label, sort_order=a.sort_order, updated_at=a.updated_at
                )
            files += 1
    for st in src.list_sets():
        song_set = src.get_set(st.id)
        for item in song_set.items:
            uuid = src.get_song(item.song_id).uuid if item.song_id else ""
            item.song_id = dst.find_song_id(uuid=uuid, title=item.name) or ""
        existing = next((x.id for x in dst.list_sets() if x.name == song_set.name), None)
        dst.save_set(song_set, existing, keep_timestamp=True)
    typer.echo(f"Uploaded {n} songs, {files} attachments and {len(src.list_sets())} sets")


if __name__ == "__main__":
    app()

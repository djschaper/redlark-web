"""Resolves which library stores a request may use, in server (hosted) or local (desktop) mode."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from .auth import membership_role
from .config import Settings
from .db.models import Library, Membership, Organization, OrgLibrary, OrgMember, OrgSharedSets, User
from .db.session import create_all, make_engine, make_sessionmaker
from .local_settings import LocalLibrary, LocalSettingsStore
from .orgs import storage_limit_bytes
from .ratelimit import RateLimiter
from .storage.attachments import AttachmentConfig
from .storage.base import LibraryStore
from .storage.folder import FolderStore
from .storage.sql import SqlStore


@dataclass
class LibraryInfo:
    id: str
    name: str
    role: str  # viewer | editor | owner
    kind: str  # sql | folder | sqlite
    path: str = ""
    org_id: str = ""
    org_name: str = ""
    # The org's home for sets made with "All libraries" picked, once someone has used it.
    shared_sets_id: str = ""


class AppContext:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.mode = settings.mode
        self.sessions: sessionmaker | None = None
        self.local: LocalSettingsStore | None = None
        self._local_stores: dict[str, tuple[str, LibraryStore]] = {}
        self._lock = threading.Lock()
        self.limiter = RateLimiter(enabled=settings.rate_limits and self.mode == "server")
        if self.mode == "server":
            engine = make_engine(settings.database_url)
            if settings.database_url.startswith("sqlite"):
                create_all(engine)
            self.sessions = make_sessionmaker(engine)
        else:
            self.local = LocalSettingsStore(settings.data_dir)

    # ------------------------------------------------------------ local mode
    def attachment_config(self, root: Path) -> AttachmentConfig:
        mb = 1024 * 1024
        return AttachmentConfig(
            root=root,
            max_bytes=self.settings.attachment_max_mb * mb,
            max_total_bytes=self.settings.attachments_max_total_mb * mb,
        )

    def _open_local(self, lib: LocalLibrary) -> LibraryStore:
        if lib.kind == "folder":
            return FolderStore(
                lib.path,
                set_song_path=lib.set_song_path,
                max_attachment_bytes=self.settings.attachment_max_mb * 1024 * 1024,
            )
        path = Path(lib.path)
        path.parent.mkdir(parents=True, exist_ok=True)
        engine = make_engine(f"sqlite:///{path}")
        create_all(engine)
        sessions = make_sessionmaker(engine)
        lib_id = SqlStore.ensure_library(sessions, lib.name)
        # A .db library's files go in an Attachments folder next to the .db file.
        return SqlStore(sessions, lib_id, attachments=self.attachment_config(path.parent / "Attachments"))

    def local_store(self, lib: LocalLibrary) -> LibraryStore:
        sig = lib.model_dump_json()
        with self._lock:
            cached = self._local_stores.get(lib.id)
            if cached and cached[0] == sig:
                return cached[1]
            store = self._open_local(lib)
            self._local_stores[lib.id] = (sig, store)
            return store

    # ------------------------------------------------------------ both modes
    def libraries_for(self, user: User | None, org_id: str | None = None) -> list[LibraryInfo]:
        """The libraries a person can open. In the hosted app that's the libraries of the
        organizations they belong to (all of them as an org admin, else the ones they're added to),
        or with ``org_id`` just that organization's. Site admins can open any library, but only the
        organizations they belong to are listed unless they name one, so their library list (and
        what their device keeps offline) isn't every church on the server."""
        if self.mode == "local":
            assert self.local
            return [LibraryInfo(lib.id, lib.name, "owner", lib.kind, lib.path) for lib in self.local.load().libraries]
        assert self.sessions and user
        with self.sessions() as db:
            orgs = {o.id: o.name for o in db.scalars(select(Organization))}
            shared = dict(db.execute(select(OrgSharedSets.org_id, OrgSharedSets.library_id)).all())
            hidden = set(shared.values())  # listed through shared_sets_id, never as a library
            lib_org = {
                lib_id: lib_org_id
                for lib_id, lib_org_id in db.execute(select(OrgLibrary.library_id, OrgLibrary.org_id)).all()
                if lib_id not in hidden
            }

            def info(lib: Library, role: str) -> LibraryInfo:
                lib_org_id = lib_org.get(lib.id, "")
                return LibraryInfo(
                    lib.id,
                    lib.name,
                    role,
                    "sql",
                    org_id=lib_org_id,
                    org_name=orgs.get(lib_org_id, ""),
                    shared_sets_id=shared.get(lib_org_id, "") if lib_org_id else "",
                )

            roles: dict[str, str] = {}
            if user.is_admin and org_id:
                for lib_id, lib_org_id in lib_org.items():
                    if lib_org_id == org_id:
                        roles[lib_id] = "owner"
            admin_orgs = db.scalars(
                select(OrgMember.org_id).where(OrgMember.user_id == user.id, OrgMember.role.in_(("admin", "owner")))
            ).all()
            for lib_id, lib_org_id in lib_org.items():
                if lib_org_id in admin_orgs:
                    roles[lib_id] = "owner"
            for lib_id, role in db.execute(
                select(Membership.library_id, Membership.role).where(Membership.user_id == user.id)
            ).all():
                if lib_id not in hidden:
                    roles.setdefault(lib_id, "owner" if user.is_admin else role)
            if org_id:
                roles = {lib_id: role for lib_id, role in roles.items() if lib_org.get(lib_id) == org_id}
            libs = db.scalars(select(Library).where(Library.id.in_(list(roles))).order_by(Library.name)).all()
            return [info(lib, roles[lib.id]) for lib in libs]

    def store_for(self, library_id: str, user: User | None) -> tuple[LibraryStore, str] | None:
        """Return (store, role) or None if the library doesn't exist / isn't accessible."""
        if self.mode == "local":
            assert self.local
            for lib in self.local.load().libraries:
                if lib.id == library_id:
                    return self.local_store(lib), "owner"
            return None
        assert self.sessions
        if user is None:
            return None
        with self.sessions() as db:
            lib = db.get(Library, library_id)
            if lib is None:
                return None
            role = membership_role(db, user, library_id)
            if role is None:
                return None
            shared = db.scalar(select(OrgSharedSets).where(OrgSharedSets.library_id == library_id))
            org_id = db.scalar(select(OrgLibrary.org_id).where(OrgLibrary.library_id == library_id))
            org_id = org_id or (shared.org_id if shared is not None else None)
            org = db.get(Organization, org_id) if org_id else None
            limit = storage_limit_bytes(org, self.settings.org_storage_mb) if org is not None else None
            org_quota = (org.id, limit) if org is not None and limit is not None else None
        song_libraries = None
        if shared is not None:
            # Sets made with "All libraries" use songs from the org's libraries this person can open.
            song_libraries = [lib.id for lib in self.libraries_for(user, shared.org_id)]
        store = SqlStore(
            self.sessions,
            library_id,
            read_only=(role == "viewer"),
            attachments=self.attachment_config(self.settings.server_attachments_dir()),
            song_libraries=song_libraries,
            org_quota=org_quota,
        )
        return store, role

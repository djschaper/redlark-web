"""Two-way sync between a local library and an online library.

Songs match by uuid, sets by name, attachments by their song's uuid and file name. A change is detected by comparing each side's
``last_modified`` with the time of the previous sync:

* changed on one side only -> copy it to the other side
* changed on both sides    -> conflict, resolved by the user ("local" or "remote")
* only on one side         -> copy it across (deletions are not propagated)

An attachment whose bytes, label and order match on both sides is left alone, whatever its times.
Attachment bytes go through temporary files, never wholly in memory.
"""

from __future__ import annotations

import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import BinaryIO, Literal
from urllib.parse import quote

import httpx

from .core.model import SetItem, Song, SongSet
from .storage.attachments import sync_name
from .storage.base import LibraryStore, NotFound, SetSummary, SongSummary

Action = Literal["push", "pull", "conflict", "same"]


@dataclass
class SyncEntry:
    key: str  # "song:<uuid>", "set:<name>" or "file:<song uuid>/<file name>"
    kind: Literal["song", "set", "attachment"]
    title: str
    action: Action
    local_id: str | None = None
    remote_id: str | None = None
    local_modified: str = ""
    remote_modified: str = ""
    # Attachments only: the song's uuid, and the file's name, label and order on the side it's copied from.
    song_uuid: str = ""
    filename: str = ""
    remote_filename: str = ""
    local_meta: dict = field(default_factory=dict)
    remote_meta: dict = field(default_factory=dict)


@dataclass
class SyncPlan:
    entries: list[SyncEntry] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        out = {"push": 0, "pull": 0, "conflict": 0, "same": 0}
        for e in self.entries:
            out[e.action] += 1
        return out

    def to_json(self) -> dict:
        public = ("key", "kind", "title", "action", "local_id", "remote_id", "local_modified", "remote_modified")
        return {
            "summary": self.summary(),
            "entries": [{k: getattr(e, k) for k in public} for e in self.entries if e.action != "same"],
        }


class RemoteStore:
    """LibraryStore-like client for an online library, via its /sync endpoints."""

    read_only = False

    def __init__(self, base_url: str, token: str, library_id: str, client: httpx.Client | None = None):
        self.base = base_url.rstrip("/") + f"/api/libraries/{library_id}/sync"
        self.client = client or httpx.Client(timeout=120, headers={"Authorization": f"Bearer {token}"})
        # Filled by manifest(). Empty from a server that doesn't have attachments yet.
        self.attachments: list[dict] = []

    def _get(self, path: str):
        r = self.client.get(self.base + path)
        if r.status_code == 404:
            raise NotFound(path)
        r.raise_for_status()
        return r.json()

    def manifest(self) -> tuple[list[SongSummary], list[SetSummary]]:
        data = self._get("/manifest")
        self.attachments = list(data.get("attachments", []))
        set_fields = ("id", "name", "last_modified")
        sets = [SetSummary(**{k: s[k] for k in set_fields if k in s}) for s in data["sets"]]
        return [SongSummary(**s) for s in data["songs"]], sets

    def get_song(self, song_id: str) -> Song:
        return Song(**self._get(f"/songs/{song_id}"))

    def save_song(self, song: Song) -> str:
        r = self.client.put(self.base + "/songs", json=asdict(song))
        r.raise_for_status()
        return r.json()["id"]

    def get_set(self, set_id: str) -> SongSet:
        data = self._get(f"/sets/{set_id}")
        return SongSet(
            name=data["name"],
            last_modified=data["last_modified"],
            items=[SetItem(**i) for i in data["items"]],
            date=data.get("date", ""),  # "" from a server that doesn't keep set dates yet
        )

    def save_set(self, song_set: SongSet) -> str:
        r = self.client.put(self.base + "/sets", json=asdict(song_set))
        r.raise_for_status()
        return r.json()["id"]

    def _att_url(self, song_uuid: str, filename: str) -> str:
        return self.base + f"/songs/{quote(song_uuid, safe='')}/attachments/{quote(filename, safe='')}"

    def download_attachment(self, song_uuid: str, filename: str, out: BinaryIO) -> None:
        with self.client.stream("GET", self._att_url(song_uuid, filename)) as r:
            if r.status_code == 404:
                raise NotFound(filename)
            r.raise_for_status()
            for chunk in r.iter_bytes(1024 * 1024):
                out.write(chunk)

    def upload_attachment(
        self, song_uuid: str, filename: str, path: Path, *, label: str, sort_order: int, updated_at: str
    ) -> dict:
        params = {"label": label, "sort_order": sort_order, "updated_at": updated_at}
        with path.open("rb") as f:
            r = self.client.put(self._att_url(song_uuid, filename), params=params, content=f)
        r.raise_for_status()
        return r.json()


def _changed(modified: str, since: str) -> bool:
    return not since or (modified or "") > since


def plan_sync(local: LibraryStore, remote: RemoteStore, last_sync: str = "") -> SyncPlan:
    plan = SyncPlan()
    r_songs, r_sets = remote.manifest()
    l_songs = {s.uuid: s for s in local.list_songs() if s.uuid}
    r_by_uuid = {s.uuid: s for s in r_songs if s.uuid}

    def decide(lm: str, rm: str) -> Action:
        if lm == rm:
            return "same"
        lc, rc = _changed(lm, last_sync), _changed(rm, last_sync)
        if lc and rc:
            if not last_sync:
                # First sync of an existing pair: newer wins rather than asking about every song.
                return "push" if lm > rm else "pull"
            return "conflict"
        if lc:
            return "push"
        if rc:
            return "pull"
        return "same"

    for uuid in sorted(set(l_songs) | set(r_by_uuid)):
        ls, rs = l_songs.get(uuid), r_by_uuid.get(uuid)
        title = (ls or rs).title  # type: ignore[union-attr]
        if ls and not rs:
            action: Action = "push"
        elif rs and not ls:
            action = "pull"
        else:
            action = decide(ls.last_modified, rs.last_modified)  # type: ignore[union-attr]
        plan.entries.append(
            SyncEntry(
                f"song:{uuid}",
                "song",
                title,
                action,
                ls.id if ls else None,
                rs.id if rs else None,
                ls.last_modified if ls else "",
                rs.last_modified if rs else "",
            )
        )

    l_sets = {s.name: s for s in local.list_sets()}
    r_set_by_name = {s.name: s for s in r_sets}
    for name in sorted(set(l_sets) | set(r_set_by_name), reverse=True):
        ls, rs = l_sets.get(name), r_set_by_name.get(name)
        if ls and not rs:
            action = "push"
        elif rs and not ls:
            action = "pull"
        else:
            action = decide(ls.last_modified, rs.last_modified)  # type: ignore[union-attr]
        plan.entries.append(
            SyncEntry(
                f"set:{name}",
                "set",
                name,
                action,
                ls.id if ls else None,
                rs.id if rs else None,
                ls.last_modified if ls else "",
                rs.last_modified if rs else "",
            )
        )

    # Attachments, for songs that are (or will be, once songs are copied) on both sides.
    titles = {u: s.title for u, s in r_by_uuid.items()} | {u: s.title for u, s in l_songs.items()}
    local_uuid = {s.id: s.uuid for s in l_songs.values()}
    l_atts: dict[str, dict] = {}
    for a in local.all_attachments():
        uuid = local_uuid.get(a.song_id)
        if uuid:
            l_atts[f"file:{uuid}/{sync_name(a.filename, a.content_type)}"] = {
                "uuid": uuid,
                "id": a.id,
                "filename": a.filename,
                "label": a.label,
                "sort_order": a.sort_order,
                "sha256": a.sha256,
                "updated_at": a.updated_at,
            }
    r_atts: dict[str, dict] = {}
    for a in remote.attachments:
        r_atts[f"file:{a['song_uuid']}/{sync_name(a['filename'])}"] = {**a, "uuid": a["song_uuid"]}

    def same_file(la: dict, ra: dict) -> bool:
        return all(la.get(k) == ra.get(k) for k in ("sha256", "label", "sort_order"))

    for key in sorted(set(l_atts) | set(r_atts)):
        la, ra = l_atts.get(key), r_atts.get(key)
        any_side: dict = la or ra  # type: ignore[assignment]
        if la and not ra:
            action = "push"
        elif ra and not la:
            action = "pull"
        elif same_file(la, ra):  # type: ignore[arg-type]
            action = "same"
        else:
            action = decide(la["updated_at"], ra["updated_at"])  # type: ignore[index]
            if action == "same":  # same times but different files: let the user choose
                action = "conflict"
        plan.entries.append(
            SyncEntry(
                key,
                "attachment",
                f"{titles.get(any_side['uuid'], '')}: {any_side['filename']}",
                action,
                la["id"] if la else None,
                ra["filename"] if ra else None,
                la["updated_at"] if la else "",
                ra["updated_at"] if ra else "",
                song_uuid=any_side["uuid"],
                filename=la["filename"] if la else "",
                remote_filename=ra["filename"] if ra else "",
                local_meta={k: la[k] for k in ("label", "sort_order", "updated_at")} if la else {},
                remote_meta={k: ra[k] for k in ("label", "sort_order", "updated_at")} if ra else {},
            )
        )
    return plan


def _push_attachment(local: LibraryStore, remote: RemoteStore, e: SyncEntry) -> None:
    m = e.local_meta
    remote.upload_attachment(
        e.song_uuid,
        e.filename,
        local.attachment_path(e.local_id),  # type: ignore[arg-type]
        label=m.get("label", ""),
        sort_order=m.get("sort_order", 0),
        updated_at=m.get("updated_at", ""),
    )


def _pull_attachment(local: LibraryStore, remote: RemoteStore, e: SyncEntry) -> bool:
    song_id = local.find_song_id(uuid=e.song_uuid)
    if not song_id:
        return False
    m = e.remote_meta
    with tempfile.TemporaryFile() as buf:
        remote.download_attachment(e.song_uuid, e.remote_filename, buf)
        buf.seek(0)
        local.put_attachment(
            song_id,
            buf,
            e.filename or e.remote_filename,
            label=m.get("label", ""),
            sort_order=m.get("sort_order"),
            updated_at=m.get("updated_at", ""),
        )
    return True


def apply_sync(
    local: LibraryStore, remote: RemoteStore, plan: SyncPlan, resolutions: dict[str, Literal["local", "remote", "skip"]]
) -> dict[str, int]:
    counts = {"pushed": 0, "pulled": 0, "skipped": 0}
    # Songs first, so set items and attachments can be matched to songs on the receiving side.
    order = {"song": 0, "set": 1, "attachment": 2}
    for e in sorted(plan.entries, key=lambda e: order[e.kind]):
        action = e.action
        if action == "conflict":
            res = resolutions.get(e.key, "skip")
            action = {"local": "push", "remote": "pull"}.get(res, "skip")  # type: ignore[assignment]
        if action in ("same", "skip"):
            if action == "skip":
                counts["skipped"] += 1
            continue
        if e.kind == "attachment":
            if action == "push":
                _push_attachment(local, remote, e)
                counts["pushed"] += 1
            elif _pull_attachment(local, remote, e):
                counts["pulled"] += 1
            else:
                counts["skipped"] += 1
        elif e.kind == "song":
            if action == "push":
                remote.save_song(local.get_song(e.local_id))  # type: ignore[arg-type]
                counts["pushed"] += 1
            else:
                local.save_song(remote.get_song(e.remote_id), e.local_id, keep_timestamp=True)  # type: ignore[arg-type]
                counts["pulled"] += 1
        else:
            if action == "push":
                s = local.get_set(e.local_id)  # type: ignore[arg-type]
                for item in s.items:  # send song uuids so the server can resolve them
                    if item.song_id:
                        try:
                            item.attrs = {**item.attrs, "_uuid": local.get_song(item.song_id).uuid}
                        except NotFound:
                            pass
                remote.save_set(s)
                counts["pushed"] += 1
            else:
                s = remote.get_set(e.remote_id)  # type: ignore[arg-type]
                for item in s.items:
                    uuid = item.attrs.pop("_uuid", "")
                    item.song_id = local.find_song_id(uuid=uuid, title=item.name) or ""
                local.save_set(s, e.local_id, keep_timestamp=True)
                counts["pulled"] += 1
    return counts

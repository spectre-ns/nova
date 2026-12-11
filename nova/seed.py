"""A seed: a hub's whole state saved as data, to start a new hub from.

``nova seed save <dir>`` writes what ``nova backup`` writes (every collection as JSON Lines and every stored file, from
one snapshot), without the anchors, and a ``manifest.json``: the core's data contract, each module's, connector's and
the overlay's id, version and digest as they were put into force, when it was saved, and a digest of the seed's
contents. ``nova seed load <dir>`` puts a seed into a new, empty database.

A seed never carries a secret, and the track is sealed with the hub's. So a load **re-signs the track** under the new
hub's secret: every event keeps its content and its hash (the chain is the seed's own) and gets a new seal and, where it
is an electronic signature, a new signature over the same words. Before that each event's chain and content hash are
checked, so a seed whose events were changed after they were recorded is refused rather than sealed. Then one event
says the track was seeded, from which seed and with what versions, and the track is anchored afresh.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from . import cli
from . import pack as packmod
from .contract import CORE_CONTRACT
from .track import GENESIS, Track, hub_secret, with_older

SEED_FORMAT = "nova-seed/1"
MANIFEST = "manifest.json"
HUB = {"id": "hub", "kind": "automation", "name": "Nova"}


def _core_key(version: str) -> tuple:
    return tuple(int(x) for x in str(version).split("."))


def contents_digest(src: Path) -> str:
    """One digest over every file of the seed but its manifest: each file's place and the digest of its bytes."""
    h = hashlib.sha256()
    for p in sorted(x for x in src.rglob("*") if x.is_file() and x.relative_to(src).as_posix() != MANIFEST):
        with open(p, "rb") as fh:
            h.update(f"{p.relative_to(src).as_posix()}\0{hashlib.file_digest(fh, 'sha256').hexdigest()}\n".encode())
    return h.hexdigest()


def _put_in_force(store) -> dict:
    """What was put into force, from the track's events: ``{"overlay": {...}, "modules": {...}, "connectors": {...}}``,
    each with its version and digest. Read only: the seed is saved by a user that may hold no secret, so it reads the
    events as written (the load checks the chain, and seals them itself)."""
    def latest(kinds):
        """The data of the newest event of each subject among these kinds."""
        out = {}
        for ev in store.events.find({"action": {"$in": list(kinds)}}, sort="seq"):
            out[ev["subject"]] = ev["data"]
        return out

    def part(d):
        return {"version": d.get("version"), "digest": d.get("digest")}
    org = list(latest(with_older("organization.installed", "organization.upgraded")).values())[-1:]
    modules, connectors = latest(["module.installed", "module.upgraded"]), latest(["connector.installed",
                                                                                   "connector.upgraded"])
    return {"overlay": {"id": org[0].get("pack"), **part(org[0])} if org else {},
            "modules": {m: part(modules[f"module:{m}"]) for m in store.get_setting("modules", []) or []
                        if f"module:{m}" in modules},
            "connectors": {c: part(connectors[f"connector:{c}"]) for c in store.get_setting("connectors", []) or []
                           if f"connector:{c}" in connectors}}


def save(dest: Path) -> dict:
    """Write a seed of this hub's database into ``dest`` (a new, empty directory); returns its manifest."""
    from .db import utcnow
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"{dest}/ is not empty; save a seed into a new directory")
    with cli.database(read_only=True) as store:
        if not cli._has_hub(store):
            raise SystemExit(f"there is no organization in the database {store.name}")
        dumped = cli._dump(store, dest)
        force = _put_in_force(store)
    dumped.pop("database", None)
    dumped.pop("at", None)
    manifest = {"format": SEED_FORMAT, "core": CORE_CONTRACT, **force, "saved_at": utcnow(),
                "head": dumped["head"], "collections": dumped["collections"], "files": dumped["files"],
                "digest": contents_digest(dest)}
    (dest / MANIFEST).write_text(json.dumps(manifest, indent=2))
    return manifest


def read(src: Path, overlay: str | None = None) -> dict:
    """The seed's manifest, once it is shown fit to load: the right format, contents that are the ones saved, and made
    by code no newer than this (the core's data contract, each module and the overlay). Refuses, in words, otherwise."""
    if not (src / MANIFEST).exists():
        raise SystemExit(f"there is no seed in {src}/ (no {MANIFEST}); `nova seed save` makes one")
    try:
        manifest = json.loads((src / MANIFEST).read_text())
    except ValueError:
        raise SystemExit(f"{src}/{MANIFEST} is not readable: the seed is damaged") from None
    if manifest.get("format") != SEED_FORMAT:
        raise SystemExit(f"{src}/ is not a seed this version of Nova can load (format {manifest.get('format')!r})")
    if contents_digest(src) != manifest.get("digest"):
        raise SystemExit(f"{src}/ does not match its manifest's digest: a file of the seed was changed, added or "
                         f"lost, so it is not loaded")
    try:
        newer = _core_key(manifest.get("core") or "0") > _core_key(CORE_CONTRACT)
    except ValueError:
        raise SystemExit(f"the seed's core version {manifest.get('core')!r} is not a version: it is damaged") from None
    if newer:
        raise SystemExit(f"this seed was made by a newer Nova (data contract {manifest['core']}; this one keeps "
                         f"{CORE_CONTRACT}): load it with that Nova or a later one")
    for mid, m in (manifest.get("modules") or {}).items():
        try:
            disk = packmod.load_module(mid, run_code=False).version
        except (FileNotFoundError, ValueError) as exc:
            raise SystemExit(f"the seed was made with the {mid} module and it is not here to run: {exc}") from None
        if packmod.version_key(disk) < packmod.version_key(m.get("version") or "0"):
            raise SystemExit(f"this seed was made with the {mid} module at version {m['version']}; this Nova has "
                             f"version {disk}: load it with newer code")
    ov = manifest.get("overlay") or {}
    where = overlay_path(src, overlay)
    if where is not None and ov.get("version") is not None:
        try:
            disk = packmod.load(where, run_code=False).version
        except (FileNotFoundError, ValueError) as exc:
            raise SystemExit(f"the overlay {where} does not read: {exc}") from None
        if packmod.version_key(disk) < packmod.version_key(ov["version"]):
            raise SystemExit(f"this seed was made on the overlay {ov.get('id')} at version {ov['version']}; the one "
                             f"at {where} is version {disk}: load it with newer code")
    return manifest


def overlay_path(src: Path, overlay: str | None) -> str | None:
    """The overlay to load the seed on: the one named, else the one the seed's own settings point at (or, where that
    place is gone, one of that name in the overlays directories). None where none is found."""
    if overlay:
        return cli._resolve_overlay(overlay)
    from bson import json_util
    try:
        with open(src / "settings.jsonl", encoding="utf-8") as fh:
            for line in fh:
                doc = json_util.loads(line, json_options=cli._json_options()) if line.strip() else {}
                if doc.get("_id") == "pack" and isinstance(doc.get("value"), str):
                    stored = Path(doc["value"])
                    if stored.is_dir():
                        return str(stored)
                    return str(packmod.find(stored.name))
    except (OSError, FileNotFoundError, ValueError):
        return None
    return None


def resign(store, secret: str) -> int:
    """Seal every event of the track under ``secret`` (``mac``, and the signature of a signed event), in order, keeping
    each one's content and hash. An event whose chain or content hash does not hold is not sealed: the seed was
    changed after it was recorded. Returns how many events there are."""
    from pymongo import UpdateOne
    track, prev, n, ops = Track(store, secret), GENESIS, 0, []
    raw = store.db["events"]
    for row in track.rows_after(0):
        body = {"at": row["at"], "actor": row["actor"], "actor_kind": row["actor_kind"], "action": row["action"],
                "subject": row["subject"], "run_id": row["run_id"], "cause": row["cause"], "data": row["data"],
                "prev": row["prev"]}
        if row["prev"] != prev:
            raise SystemExit(f"the seed's event {row['seq']} does not follow the event before it: the seed was "
                             f"changed after it was recorded, so it is not loaded")
        if track._hash(body) != row["hash"]:
            raise SystemExit(f"the seed's event {row['seq']} was changed after it was recorded, so it is not loaded")
        sets = {"mac": track.seal(row["hash"])}
        if row["signature"]:
            signed = (row["data"] or {}).get("signed")
            if signed is None:
                raise SystemExit(f"the seed's event {row['seq']} has a signature and nothing it signed: it is damaged")
            sets["signature"] = track.sign({**signed, "by": row["actor"], "at": row["at"], "event_hash": row["hash"]})
        ops.append(UpdateOne({"_id": row["_id"]}, {"$set": sets}))
        prev, n = row["hash"], n + 1
        if len(ops) >= 500:
            raw.bulk_write(ops, ordered=True)
            ops = []
    if ops:
        raw.bulk_write(ops, ordered=True)
    return n


def load(args, src: Path, manifest: dict, overlay: str | None = None) -> dict:
    """Load a seed (already read) into this database, which must be empty; seal its track, record where it came from,
    anchor it, open the hub (the upgrades Nova runs as it opens run) and verify. Returns the verified result."""
    sd = cli.state_dir(args)
    where = overlay_path(src, overlay)
    if where is None:
        raise SystemExit("the overlay this seed was made on is not found here: name it with --overlay <path or name>")
    sd.mkdir(parents=True, exist_ok=True)
    secret = hub_secret(sd)  # made here (state/.secret) when there is none: the seed never carries one
    with cli.database() as store:
        if not cli._is_empty(store):
            raise SystemExit(f"the database {store.name} is not empty: a seed is loaded only into a new, empty "
                             f"database (name another with --database)")
        try:
            cli._load(store, src, manifest)
            resign(store, secret)
            store.del_setting("track_verified")  # sealed by the old secret: a result this hub did not write
            store.set_setting("pack", where)
            store.set_setting("overlay", where)
            track = Track(store, secret, cli._anchor_store(sd))
            stale = bool(track.anchors) and track.has_anchors()
            track.append(HUB, "track.seeded", "track",
                         data={"seed": manifest["digest"], "saved_at": manifest.get("saved_at"),
                               "core": manifest["core"], "loaded_with_core": CORE_CONTRACT,
                               "events": manifest["head"]["seq"], "overlay": manifest.get("overlay"),
                               "modules": manifest.get("modules"), "connectors": manifest.get("connectors")})
        except BaseException:
            store.drop_database()  # it was empty when this began: a half-loaded seed is never left behind
            raise
        name = store.name
    hub = cli.build_hub(args)  # the upgrades Nova runs as it opens (names, a pack's UPGRADES, sweeps) run now
    hub.track.anchor()
    v = hub.verify()
    print(f"seeded the database {name} from {src}/ (seed {manifest['digest'][:12]}): the track's "
          f"{manifest['head']['seq']} events are sealed under this hub's secret, and one more says so.")
    if stale:
        print(f"warning: {hub.track.anchors} holds anchors of a track this database did not have, so the track here "
              f"will not verify against them: use a state folder of its own, or move them aside.")
    _say_upgrades(hub, manifest)
    if not v["ok"]:
        print(f"the track does NOT verify ({v['events']} events):", file=sys.stderr)
        for p in v["problems"]:
            print("  -", p, file=sys.stderr)
        raise SystemExit(1)
    print(f"track verifies: {v['events']} events; head {v['head']['seq']} {v['head']['hash'][:16]}")
    return v


def _say_upgrades(hub, manifest: dict) -> None:
    """Where the code here is newer than the seed's: the core's upgrades have run (as they do whenever Nova opens); a
    module's or the overlay's new version waits for a policy owner and a second to review it, as ever."""
    if _core_key(manifest["core"]) < _core_key(CORE_CONTRACT):
        print(f"the seed was made by core {manifest['core']} and this is {CORE_CONTRACT}: the upgrades Nova runs as "
              f"it opens have run.")
    for mid, m in (manifest.get("modules") or {}).items():
        disk = packmod.load_module(mid, run_code=False).version
        if packmod.version_key(disk) > packmod.version_key(m.get("version") or "0"):
            print(f"the {mid} module here is version {disk}, the seed's is {m['version']}: a policy owner puts it in "
                  f"force with `nova module upgrade {mid} --as <policy owner>` after another reviews it.")
    ov = manifest.get("overlay") or {}
    if hub.pack and ov.get("version") is not None and packmod.version_key(hub.pack.version) > packmod.version_key(ov["version"]):
        print(f"the overlay here is version {hub.pack.version}, the seed's is {ov['version']}: `nova overlay upgrade "
              f"--as <policy owner>` puts it in force after another reviews it.")


def cmd_seed_save(args):
    dest = Path(args.dest)
    manifest = save(dest)
    print(f"saved a seed to {dest}/: the track up to event {manifest['head']['seq']}, "
          f"{sum(manifest['collections'].values())} documents and {manifest['files']} file(s); seed "
          f"{manifest['digest'][:12]}. No secret and no anchors are in it: a load seals the track under the new "
          f"hub's secret.")


def cmd_seed_load(args):
    src = Path(args.src)
    manifest = read(src, getattr(args, "overlay", None))
    previous = os.environ.get("NOVA_DATABASE_NAME")
    if args.database:
        os.environ["NOVA_DATABASE_NAME"] = args.database
    try:
        load(args, src, manifest, getattr(args, "overlay", None))
    finally:
        if args.database:
            if previous is None:
                os.environ.pop("NOVA_DATABASE_NAME", None)
            else:
                os.environ["NOVA_DATABASE_NAME"] = previous

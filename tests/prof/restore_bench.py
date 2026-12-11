"""How a prepared hub's database can be put in place, timed on the tests' MongoDB (profiling branch only).

Usage: python tests/prof/restore_bench.py <snapshots dir> <out.json>  (NOVA_TEST_DATABASE: the server)
Reads the snapshot files a test run left (``<key>-<fingerprint>.pickle``, as tests/conftest.py writes them) and times,
for each: unpickling; filling an empty database as ``_fill`` does (collections, indexes, documents, each part apart);
putting every collection back in place as ``_put_back`` does when all differ (delete_many + insert_many); dbHash;
the same with w:1 instead of the default write concern; drop and remake instead of delete; a server-side copy from a
template database with ``$out`` and with ``$merge``; swapping a ready copy in with ``renameCollection``; dropDatabase.
Then what every ``Hub(...)`` does again: ``ensure_indexes`` on a database that has them, and ``pack.load``.
Every database it makes is named ``profbench_*`` and dropped at the end.
"""
import copy
import json
import os
import pickle
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import pymongo  # noqa: E402
from bson.raw_bson import RawBSONDocument  # noqa: E402
from pymongo.write_concern import WriteConcern  # noqa: E402

URI = os.environ["NOVA_TEST_DATABASE"]
client = pymongo.MongoClient(URI)
MADE: set = set()
RESULTS: dict = {}
SEQ = [0]


def dbname(tag):
    SEQ[0] += 1
    n = f"profbench_{tag}_{SEQ[0]}"
    MADE.add(n)
    client.drop_database(n)
    return n


def clock(fn, n):
    out = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        out.append(time.perf_counter() - t)
    return out


def fmt(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return "-"
    return f"median {statistics.median(xs) * 1000:7.1f} ms  (min {min(xs) * 1000:.1f}, max {max(xs) * 1000:.1f}, n={len(xs)})"


def say(key, label, xs):
    RESULTS.setdefault(key, {})[label] = xs
    print(f"  {label:58s} {fmt(xs)}", flush=True)


def load_snap(path):
    snap, _ = pickle.loads(path.read_bytes())
    return {n: ([RawBSONDocument(d) for d in docs], idx) for n, (docs, idx) in snap.items()}


def models(idx):
    return [pymongo.IndexModel(k, **o) for k, o in idx]


def fill(db, snap, *, indexes=True, wc=None):
    """``_fill`` into an empty database, its three parts timed apart."""
    parts = {"create_collection": 0.0, "create_indexes": 0.0, "insert_many": 0.0}
    for coll, (docs, idx) in snap.items():
        t = time.perf_counter()
        db.create_collection(coll)
        parts["create_collection"] += time.perf_counter() - t
        if idx and indexes:
            t = time.perf_counter()
            db[coll].create_indexes(models(idx))
            parts["create_indexes"] += time.perf_counter() - t
        if docs:
            t = time.perf_counter()
            c = db[coll] if wc is None else db.get_collection(coll, write_concern=wc)
            c.insert_many(docs, ordered=False)
            parts["insert_many"] += time.perf_counter() - t
    return parts


def put_back_all(db, snap, wc=None):
    """``_put_back`` when every collection differs: delete_many and insert_many each."""
    parts = {"delete_many": 0.0, "insert_many": 0.0}
    for coll, (docs, _) in snap.items():
        c = db[coll] if wc is None else db.get_collection(coll, write_concern=wc)
        t = time.perf_counter()
        c.delete_many({})
        parts["delete_many"] += time.perf_counter() - t
        if docs:
            t = time.perf_counter()
            c.insert_many(docs, ordered=False)
            parts["insert_many"] += time.perf_counter() - t
    return parts


def drop_remake_all(db, snap):
    parts = {"drop": 0.0, "create+indexes": 0.0, "insert_many": 0.0}
    for coll, (docs, idx) in snap.items():
        t = time.perf_counter()
        db[coll].drop()
        parts["drop"] += time.perf_counter() - t
        t = time.perf_counter()
        db.create_collection(coll)
        if idx:
            db[coll].create_indexes(models(idx))
        parts["create+indexes"] += time.perf_counter() - t
        if docs:
            t = time.perf_counter()
            db[coll].insert_many(docs, ordered=False)
            parts["insert_many"] += time.perf_counter() - t
    return parts


def bench_snapshot(path):
    key = path.name.rsplit("-", 1)[0]
    print(f"\n== {key}  ({path.name}, {path.stat().st_size / 1e6:.2f} MB on disk)", flush=True)
    snap = load_snap(path)
    ndocs = sum(len(d) for d, _ in snap.values())
    nbytes = sum(len(x.raw) for d, _ in snap.values() for x in d)
    nidx = sum(len(i) for _, i in snap.values())
    nonempty = sum(1 for d, _ in snap.values() if d)
    big = sorted(((len(d), sum(len(x.raw) for x in d), c) for c, (d, _) in snap.items()), reverse=True)[:8]
    print(f"  {len(snap)} collections ({nonempty} with documents), {ndocs} documents, {nbytes / 1e6:.2f} MB BSON, "
          f"{nidx} secondary indexes")
    print("  largest: " + ", ".join(f"{c} {n} docs/{b / 1e3:.0f} kB" for n, b, c in big))
    RESULTS.setdefault(key, {})["shape"] = {"collections": len(snap), "nonempty": nonempty, "documents": ndocs,
                                            "bson_bytes": nbytes, "indexes": nidx, "largest": big}
    say(key, "unpickle + RawBSONDocument (as _shared)", clock(lambda: load_snap(path), 5))

    # _fill into an empty database, parts apart
    parts_all = []
    for _ in range(3):
        db = client[dbname("fill")]
        t = time.perf_counter()
        parts = fill(db, snap)
        parts["total"] = time.perf_counter() - t
        parts_all.append(parts)
    for p in ("create_collection", "create_indexes", "insert_many", "total"):
        say(key, f"_fill empty db: {p}", [x[p] for x in parts_all])
    parts_all = []
    for _ in range(3):
        db = client[dbname("fillnoidx")]
        parts_all.append(fill(db, snap, indexes=False))
    say(key, "_fill empty db, no secondary indexes: insert_many", [x["insert_many"] for x in parts_all])

    # in place, in a filled database
    target = client[dbname("target")]
    fill(target, snap)
    say(key, "dbHash (whole database)", clock(lambda: target.command("dbHash"), 5))
    say(key, "listCollections", clock(lambda: target.list_collection_names(), 5))
    for label, wc in (("default write concern", None), ("w:1", WriteConcern(w=1))):
        got = [put_back_all(target, snap, wc) for _ in range(3)]
        for p in ("delete_many", "insert_many"):
            say(key, f"_put_back every collection ({label}): {p}", [x[p] for x in got])
        say(key, f"_put_back every collection ({label}): total", [sum(x.values()) for x in got])
    got = [drop_remake_all(target, snap) for _ in range(3)]
    for p in ("drop", "create+indexes", "insert_many"):
        say(key, f"drop + remake every collection: {p}", [x[p] for x in got])
    say(key, "drop + remake every collection: total", [sum(x.values()) for x in got])

    # server-side copies from a template database
    tmpl = client[dbname("template")]
    fill(tmpl, snap)

    def out_existing():
        for coll in snap:
            tmpl[coll].aggregate([{"$out": {"db": target.name, "coll": coll}}])
    say(key, "$out from template over existing collections (keeps indexes)", clock(out_existing, 3))

    def merge_emptied():
        for coll, (docs, _) in snap.items():
            target[coll].delete_many({})
            if docs:
                tmpl[coll].aggregate([{"$merge": {"into": {"db": target.name, "coll": coll},
                                                  "whenMatched": "replace", "whenNotMatched": "insert"}}])
    say(key, "delete_many + $merge from template", clock(merge_emptied, 3))

    def out_fresh():
        db = client[dbname("outfresh")]
        for coll, (_, idx) in snap.items():
            tmpl[coll].aggregate([{"$out": {"db": db.name, "coll": coll}}])
            if idx:
                db[coll].create_indexes(models(idx))
    say(key, "$out from template into an empty db + create_indexes", clock(out_fresh, 3))

    # a ready copy swapped in: renameCollection within the database (metadata only); the copy itself costs one $out
    def ready_copy():
        for coll in snap:
            tmpl[coll].aggregate([{"$out": {"db": target.name, "coll": f"shadow_{coll}"}}])
            if snap[coll][1]:
                target[f"shadow_{coll}"].create_indexes(models(snap[coll][1]))
    swaps = []
    for _ in range(3):
        ready_copy()
        t = time.perf_counter()
        for coll in snap:
            client.admin.command("renameCollection", f"{target.name}.shadow_{coll}", to=f"{target.name}.{coll}",
                                 dropTarget=True)
        swaps.append(time.perf_counter() - t)
    say(key, "renameCollection a ready copy over each (same db, swap only)", swaps)
    say(key, "  making that ready copy ($out + indexes)", clock(ready_copy, 2))
    for coll in snap:
        target[f"shadow_{coll}"].drop()

    def cross_db_rename():
        src = client[dbname("xsrc")]
        for coll in snap:
            tmpl[coll].aggregate([{"$out": {"db": src.name, "coll": coll}}])
        t = time.perf_counter()
        dst = client[dbname("xdst")]
        for coll in snap:
            client.admin.command("renameCollection", f"{src.name}.{coll}", to=f"{dst.name}.{coll}")
        return time.perf_counter() - t
    say(key, "renameCollection across databases (rename only)", [cross_db_rename() for _ in range(2)])

    def drop_filled():
        db = client[dbname("drop")]
        fill(db, snap)
        t = time.perf_counter()
        client.drop_database(db.name)
        return time.perf_counter() - t
    say(key, "dropDatabase of a filled copy", [drop_filled() for _ in range(3)])
    return snap


def bench_hub_parts(snap):
    print("\n== what every Hub(...) does again", flush=True)
    import conftest  # noqa: F401  (the suite's environment: stand-in model, no model server)
    from nova import pack as packmod
    from nova.db import INDEXES
    from nova.store import Store
    db = client[dbname("hubparts")]
    fill(db, snap)
    store = Store(URI, db.name)
    store.ensure_indexes(INDEXES)
    say("hub", f"ensure_indexes(INDEXES) on a db that has them ({len(INDEXES)} createIndexes)",
        clock(lambda: store.ensure_indexes(INDEXES), 10))
    say("hub", "listIndexes on each of those collections (a check instead)",
        clock(lambda: [list(db[c].list_indexes()) for c in INDEXES], 10))
    ws = conftest.workshop_overlay()
    for name, path in (("workshop overlay", ws), ("openteams overlay", "openteams")):
        say("hub", f"pack.load({name})", clock(lambda: packmod.load(path), 10))
        d = packmod.find(path)
        say("hub", f"  pack.digest({name})", clock(lambda: packmod.digest(d), 10))
        say("hub", f"  pack.byte_digest({name})", clock(lambda: packmod.byte_digest(d), 10))
        p = packmod.load(path)
        try:
            say("hub", f"  copy.deepcopy(loaded {name})", clock(lambda: copy.deepcopy(p), 10))
        except Exception as exc:  # noqa: BLE001
            print(f"  copy.deepcopy(loaded {name}) fails: {type(exc).__name__}: {exc}"[:300])
        say("hub", f"  pack.forked(loaded {name})", clock(lambda: packmod.forked(p), 10))
    for mid in ("dms",):
        say("hub", f"pack.load_module({mid})", clock(lambda: packmod.load_module(mid), 10))


def main():
    snaps = Path(sys.argv[1])
    out = Path(sys.argv[2])
    files = sorted(snaps.glob("*.pickle"))
    print(f"server {client.server_info()['version']}, {len(files)} snapshot files in {snaps}")
    want = ("demo-", "worked-", "openteams-sbir-demo-", "dmstree-dms-")
    first = None
    try:
        for f in files:
            if f.name.startswith(want):
                s = bench_snapshot(f)
                if f.name.startswith("demo-"):
                    first = s
        if first is not None:
            bench_hub_parts(first)
    finally:
        for n in MADE:
            client.drop_database(n)
        out.write_text(json.dumps(RESULTS, indent=1, default=str))


if __name__ == "__main__":
    main()

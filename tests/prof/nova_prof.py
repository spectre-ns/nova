"""Profiling plugin for the per-test setup and teardown (profiling branch only, never merged).

Load with ``-p nova_prof`` and ``PYTHONPATH=tests/prof``. Each test writes one JSON line to ``$NOVA_PROF_OUT``: the
wall time of its setup, call and teardown, the time of each fixture's own setup, inclusive timers around the conftest
helpers and the parts of ``Hub(...)`` (outermost call per label only), and the MongoDB commands each phase sent (count
and server-reported time, from a pymongo command listener). ``NOVA_PROF_CPROFILE=<dir>``: also a cProfile of each
test's setup and teardown, one ``.prof`` file per phase.
"""
import cProfile
import functools
import json
import os
import sys
import threading
import time

import pytest
from pymongo import monitoring

OUT = os.environ.get("NOVA_PROF_OUT", "nova_prof.jsonl")
CPROF = os.environ.get("NOVA_PROF_CPROFILE")

STATE = {"phase": "none", "labels": {}, "mongo": {}, "fixtures": {}, "active": set(), "seq": 0}
_lock = threading.Lock()


def timed(label, fn):
    @functools.wraps(fn)
    def run(*a, **k):
        if label in STATE["active"]:  # only the outermost call of a label counts
            return fn(*a, **k)
        STATE["active"].add(label)
        t = time.perf_counter()
        try:
            return fn(*a, **k)
        finally:
            dt = time.perf_counter() - t
            STATE["active"].discard(label)
            s = STATE["labels"].setdefault(STATE["phase"], {}).setdefault(label, [0.0, 0])
            s[0] += dt
            s[1] += 1
    run._prof_wrapped = True
    return run


def wrap(obj, name, label):
    fn = getattr(obj, name, None)
    if fn is None or getattr(fn, "_prof_wrapped", False):
        return
    setattr(obj, name, timed(label, fn))


class Mon(monitoring.CommandListener):
    def __init__(self):
        self.pending = {}

    def started(self, event):
        self.pending[(event.connection_id, event.request_id)] = (event.command_name, STATE["phase"])

    def _done(self, event):
        name, phase = self.pending.pop((event.connection_id, event.request_id), (event.command_name, STATE["phase"]))
        with _lock:
            s = STATE["mongo"].setdefault(phase, {}).setdefault(name, [0.0, 0])
            s[0] += event.duration_micros / 1e6
            s[1] += 1

    def succeeded(self, event):
        self._done(event)

    def failed(self, event):
        self._done(event)


monitoring.register(Mon())  # every client made from here on (conftest and the hub make theirs later)


def _install():
    import pickle

    import conftest
    import nova.catalog
    import nova.engine
    import nova.hub
    import nova.models
    import nova.overlay_scripts
    import nova.pack
    import nova.restrictions
    import nova.store
    for n in ("_shared", "_fill", "_put_back", "_hashes", "_scratch", "_take", "snapshot_hub", "snapshot_onto",
              "_as_built", "one_item_per_run", "stored_as_written_down", "workshop_overlay", "openteams_demo",
              "_snapshot", "_fingerprint", "_common_hash"):
        orig = getattr(conftest, n, None)
        wrap(conftest, n, f"conftest.{n}")
        new = getattr(conftest, n, None)
        if orig is not None and new is not orig:  # test files and helpers that imported it by name get the timed one
            for mod in list(sys.modules.values()):
                if "/tests/" in str(getattr(mod, "__file__", "")) and getattr(mod, n, None) is orig:
                    setattr(mod, n, new)
    wrap(pickle, "loads", "pickle.loads")
    H = nova.hub.Hub
    wrap(H, "__init__", "Hub.__init__")
    wrap(nova.hub, "open_database", "Hub:open_database")
    wrap(nova.store.Store, "ensure_indexes", "Store.ensure_indexes")
    wrap(H, "_stored_names_upgraded", "Hub._stored_names_upgraded")
    wrap(nova.pack, "load", "pack.load")
    wrap(nova.pack, "_layer_doc", "pack._layer_doc")
    wrap(nova.pack, "_load_module", "pack._load_module")
    wrap(nova.pack, "digest", "pack.digest")
    wrap(nova.pack, "byte_digest", "pack.byte_digest")
    wrap(nova.pack, "_sources", "pack._sources")
    wrap(nova.pack, "parse_skill", "pack.parse_skill")
    wrap(nova.overlay_scripts, "run", "overlay_scripts.run")
    wrap(nova.pack, "load_module", "pack.load_module")
    wrap(nova.pack, "add_module", "pack.add_module")
    wrap(H, "_modules_noted", "Hub._modules_noted")
    wrap(H, "_defs_reset", "Hub._defs_reset")
    wrap(H, "_subjects", "Hub._subjects")
    wrap(nova.models.ModelGateway, "__init__", "ModelGateway.__init__")
    wrap(nova.engine.Engine, "__init__", "Engine.__init__")
    wrap(nova.engine.Engine, "zone", "Engine.zone")
    wrap(nova.restrictions.Restrictions, "__init__", "Restrictions.__init__")
    # what a new Hub parses again on first use (call phase mostly): its parse cache is per Hub object
    for n in ("_def_parse", "_require_sealed", "_def_of_row", "record_types"):
        wrap(H, n, f"Hub.{n}")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(session, config, items):
    _install()


# NOVA_PROF_COLLECT=<file>: with --collect-only, each test's fixtures and the hub helpers its fixtures (and the
# functions of tests/ they name, three levels down) call: how many tests start from which kind of hub.
COLLECT = os.environ.get("NOVA_PROF_COLLECT")
_KIND_CALLS = ("snapshot_onto(", "openteams_demo(", "snapshot_hub(", "Hub(")
_SEEN: dict = {}


def _kinds_of(fn, depth=3):
    import inspect
    code = getattr(fn, "__code__", None)
    if code is None or "/tests/" not in code.co_filename:
        return set()
    key = (code, depth)
    if key in _SEEN:
        return _SEEN[key]
    _SEEN[key] = set()
    try:
        src = inspect.getsource(fn)
    except (OSError, TypeError):
        src = ""
    got = {c.rstrip("(") for c in _KIND_CALLS if c in src}
    if depth > 0:
        g = getattr(fn, "__globals__", {})
        names, codes = set(), [code]
        while codes:
            c = codes.pop()
            names.update(c.co_names)
            codes += [k for k in c.co_consts if hasattr(k, "co_names")]
        for n in names:
            if n in g and callable(g[n]) and n not in ("snapshot_onto", "openteams_demo", "snapshot_hub", "Hub"):
                got |= _kinds_of(g[n], depth - 1)
    _SEEN[key] = got
    return got


def pytest_collection_finish(session):
    if not COLLECT:
        return
    with open(COLLECT, "w") as f:
        for item in session.items:
            kinds = set()
            info = getattr(item, "_fixtureinfo", None)
            for defs in (info.name2fixturedefs.values() if info else ()):
                for fd in defs:
                    kinds |= _kinds_of(fd.func)
            kinds |= _kinds_of(getattr(item, "function", None))
            f.write(json.dumps({"test": item.nodeid, "fixtures": list(item.fixturenames), "kinds": sorted(kinds)}) + "\n")


def _start(phase):
    STATE["phase"] = phase
    if CPROF:
        p = cProfile.Profile()
        p.enable()
        return p
    return None


def _stop(prof, phase, item):
    if prof is not None:
        prof.disable()
        safe = item.nodeid.split("::")[-1][:90]
        mod = item.nodeid.split("::")[0].rsplit("/", 1)[-1].removesuffix(".py")
        prof.dump_stats(os.path.join(CPROF, f"{os.getpid()}-{STATE['seq']:03d}-{mod}-{safe}-{phase}.prof"))
    STATE["phase"] = "none"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    STATE["labels"], STATE["mongo"], STATE["fixtures"] = {}, {}, {}
    STATE["seq"] += 1
    t = time.perf_counter()
    p = _start("setup")
    yield
    _stop(p, "setup", item)
    STATE["setup_wall"] = time.perf_counter() - t


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    t = time.perf_counter()
    STATE["phase"] = "call"
    yield
    STATE["phase"] = "none"
    STATE["call_wall"] = time.perf_counter() - t


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item, nextitem):
    t = time.perf_counter()
    p = _start("teardown")
    yield
    _stop(p, "teardown", item)
    rec = {"pid": os.getpid(), "seq": STATE["seq"], "test": item.nodeid, "fixturenames": list(item.fixturenames),
           "setup": STATE.get("setup_wall"), "call": STATE.get("call_wall"), "teardown": time.perf_counter() - t,
           "fixtures": STATE["fixtures"], "labels": STATE["labels"], "mongo": STATE["mongo"]}
    with open(OUT, "a") as f:
        f.write(json.dumps(rec) + "\n")


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef, request):
    t = time.perf_counter()
    yield
    if STATE["phase"] == "setup":  # its own setup, not its dependencies' (those are set up before this hook)
        STATE["fixtures"][fixturedef.argname] = STATE["fixtures"].get(fixturedef.argname, 0.0) + time.perf_counter() - t

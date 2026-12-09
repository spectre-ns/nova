"""Where the track's anchors are kept: a file, or a MongoDB database of their own.

An anchor is a line the track writes about its newest event (``Track.anchor``), kept apart from the database so that
removing the newest events, or replacing the database, is noticed. A store holds those lines, in order, and does four
things: ``append`` one, read all ``lines``, ``set_aside`` the lines of a track that is dropped on purpose (they are
kept, never deleted), and say whether it ``exists``.

``NOVA_ANCHORS`` chooses the store: a file path is a ``FileAnchors`` (the default is ``<state>/track.anchors``), and a
``mongodb://`` or ``mongodb+srv://`` address is a ``MongoAnchors``. As a Tapas app (``NOVA_AUTH=tapas``) the disk is
emptied at every stop, so only a MongoDB address will do.

``MongoAnchors`` is written by a MongoDB user who may only insert and find, in a database of its own (``nova_anchors``
unless the address names another). Whoever can write Nova's database can then still not cut the anchors: there is no
update, delete or drop to do it with. Each line is one document whose ``_id`` is its place in the sequence, so a second
writer (the server, and a command beside it) that takes the same place is refused by the ``_id`` index and tries the
next one; no index is made, nothing is updated. The collection is made once, by whoever sets the database up.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
from pathlib import Path

import pymongo
from pymongo.errors import DuplicateKeyError

from . import decimals
from .integrations import tapas

COLLECTION = "anchors"
DEFAULT_DATABASE = "nova_anchors"
_MAX_PLACE = 2 ** 53  # a place is a whole number from 1 to here; any other _id in the collection is not one of ours
_TRIES = 200  # how often an append that met another writer's place tries the next one


class SetupError(Exception):
    """Nova is set up in a way it can't run (a setting missing, or one that can't work here): said as it is."""


def is_mongo_url(value) -> bool:
    return str(value or "").strip().lower().startswith(("mongodb://", "mongodb+srv://"))


def _line(line: dict) -> str:
    return json.dumps(line, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=decimals.jsonable)


class FileAnchors:
    """The anchors in a file, one line of JSON each (as before)."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def __str__(self) -> str:
        return str(self.path)

    def __bool__(self) -> bool:
        return True

    def describe(self) -> str:
        return str(self.path)

    def exists(self) -> bool:
        return self.path.exists()

    def append(self, line: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a") as fh:
            fh.write(_line(line) + "\n")

    def lines(self) -> list[dict]:
        """Every line, in order; one that is not JSON is ``{"bad": <its text>}``."""
        if not self.path.exists():
            return []
        out = []
        for raw in self.path.read_text().splitlines():
            try:
                out.append(json.loads(raw))
            except ValueError:
                out.append({"bad": raw})
        return out

    def set_aside(self, mark=None) -> Path:
        """Move the file beside itself under a name with the time, kept and never deleted: the next anchors start a new
        file. ``mark`` is for a store with no file to move, and is not used. Returns where the old lines are."""
        stamp, n = time.strftime("%Y%m%d-%H%M%S", time.gmtime()), 0
        kept = self.path.with_name(f"{self.path.name}.replaced-{stamp}")
        while kept.exists():
            n += 1
            kept = self.path.with_name(f"{self.path.name}.replaced-{stamp}-{n}")
        self.path.rename(kept)
        return kept


_CLIENTS: dict[str, pymongo.MongoClient] = {}
_CLIENTS_LOCK = threading.Lock()


def _client(uri: str) -> pymongo.MongoClient:
    """One client per address in this process. It does not need a replica set: only inserts and finds go through it."""
    with _CLIENTS_LOCK:
        client = _CLIENTS.get(uri)
        if client is None:
            client = _CLIENTS[uri] = pymongo.MongoClient(uri, serverSelectionTimeoutMS=10000)
        return client


class MongoAnchors:
    """The anchors in a MongoDB collection (``anchors``), a document each: ``{"_id": <place>, "line": {...}}``.

    The user in the address needs only ``find`` and ``insert`` on it. Setting aside inserts a marker line (made by the
    track, sealed), so the lines before it are still there, and the track reads only the ones after it."""

    def __init__(self, uri: str):
        self.uri = uri
        parsed = pymongo.uri_parser.parse_uri(uri)
        self.database = parsed.get("database") or DEFAULT_DATABASE
        hosts = ",".join(f"{h}:{p}" if p else str(h) for h, p in parsed.get("nodelist") or [])
        self.host = hosts or urllib.parse.urlsplit(uri).hostname or "?"
        self.collection = _client(uri).get_database(self.database)[COLLECTION]

    def __str__(self) -> str:
        return self.describe()

    def __bool__(self) -> bool:
        return True

    def describe(self) -> str:
        """Where the anchors are, with no password."""
        return f"the anchors database {self.database} on {self.host}"

    def _newest(self) -> int:
        """The newest place: the largest whole-number ``_id`` from 1 to ``_MAX_PLACE``. A document with any other kind
        of ``_id`` (text, a date, a number too large to be a place) is not a line of ours and is left alone: it can
        not stop an append."""
        row = self.collection.find_one({"_id": {"$type": ["int", "long"], "$gte": 1, "$lte": _MAX_PLACE}},
                                       {"_id": 1}, sort=[("_id", pymongo.DESCENDING)])
        return int(row["_id"]) if row else 0

    def _insert(self, make) -> int:
        """Insert ``make(place)`` at the next place, the next again if another writer took it. Returns the place."""
        place = self._newest() + 1
        for _ in range(_TRIES):
            try:
                self.collection.insert_one({"_id": place, "line": make(place)})
                return place
            except DuplicateKeyError:
                place = self._newest() + 1
        raise SetupError(f"{self.describe()} kept refusing a new line: another writer took each place")

    def exists(self) -> bool:
        return self.collection.find_one({}, {"_id": 1}) is not None

    def append(self, line: dict) -> None:
        self._insert(lambda place: line)

    def lines(self) -> list[dict]:
        """Every line, oldest first. A marker (``aside``) is told its own place as ``n``."""
        out = []
        for doc in self.collection.find({}, sort=[("_id", pymongo.ASCENDING)]):
            line = doc.get("line")
            if not isinstance(line, dict):
                out.append({"bad": repr(line)[:200]})
            elif "aside" in line:
                out.append({**line, "n": doc["_id"]})
            else:
                out.append(line)
        return out

    def set_aside(self, mark=None) -> str:
        """Insert the marker ``mark(place)`` gives; nothing is moved or deleted. Returns where the old lines end."""
        if mark is None:
            raise ValueError("a marker is needed to set anchors aside in a database")
        place = self._insert(mark)
        return f"{self.describe()} (lines 1 to {place - 1}; the marker at line {place} ends them)"


def _hosts(uri: str) -> set[str]:
    """The ``host:port`` pairs a MongoDB address names (no credentials, options or database), in a form two spellings of
    one server share. A ``mongodb+srv://`` name has no port and is not looked up."""
    srv = str(uri).strip().lower().startswith("mongodb+srv://")
    authority = urllib.parse.unquote(str(uri).strip().lower().split("://", 1)[-1].split("/", 1)[0].split("?", 1)[0]
                                     .rpartition("@")[2])
    out = set()
    for one in authority.split(","):
        one = one.strip()
        if one.startswith("["):  # [::1]:27017
            host, _, rest = one[1:].partition("]")
            port = rest.lstrip(":")
        else:
            host, _, port = one.partition(":")
        if not host:
            continue
        if host in ("localhost", "::1"):
            host = "127.0.0.1"
        out.add(host if srv else f"{host}:{port if port.isdigit() else 27017}")
    return out


def _database_name(uri: str, default: str) -> str:
    path = urllib.parse.urlsplit(str(uri).strip()).path.lstrip("/").split("/", 1)[0]
    return urllib.parse.unquote(path) or default


def _refuse_the_hubs_own_database(value: str, env) -> None:
    """The anchors must not be in the hub's own database (or one on the same server by the same name): the hub's user
    could then delete them, and ``init --force`` would drop them. Judged by the address's servers and database name
    alone, never its credentials or options."""
    from .store import DEFAULT_URI
    hub_uri = str(env.get("NOVA_DATABASE") or DEFAULT_URI)
    hub_name = str(env.get("NOVA_DATABASE_NAME") or "").strip() or _database_name(hub_uri, "nova")
    if _database_name(value, DEFAULT_DATABASE) == hub_name and _hosts(value) & _hosts(hub_uri):
        raise SetupError(
            f"NOVA_ANCHORS names the hub's own database ({hub_name}). The anchors must be in a database of their own "
            f"(such as {DEFAULT_DATABASE}), kept by a user who can only insert and find: in the hub's database whoever "
            "can write Nova's data could delete them, and init --force would drop them.")


def choose(state_dir: Path | None, env=None):
    """The store ``NOVA_ANCHORS`` names, else ``<state>/track.anchors``, else none (a hub with no state folder).

    As a Tapas app only a MongoDB address will do: the disk is emptied at every stop."""
    import os
    env = os.environ if env is None else env
    value = str(env.get("NOVA_ANCHORS") or "").strip()
    if is_mongo_url(value):
        _refuse_the_hubs_own_database(value, env)
        return MongoAnchors(value)
    if tapas.enabled(env) and state_dir is not None:
        raise SetupError(
            "NOVA_ANCHORS must be a mongodb:// address when Nova runs as a Tapas app: this app's disk is emptied "
            "at every stop, so anchors in a file would be lost. Give the address of the anchors database (a user "
            "that may only insert and find, in a database of its own such as nova_anchors)."
            + (" It is set, but not to one." if value else " It is not set."))
    if value:
        return FileAnchors(value)
    return FileAnchors(Path(state_dir) / "track.anchors") if state_dir is not None else None

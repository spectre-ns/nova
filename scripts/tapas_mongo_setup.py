"""Set up the one-member replica set mongod runs as in Nova's pod (scripts/tapas-start.sh, Phase 4A of
docs/plans/nova-in-tapas.md), and make its three users with passwords made here.

It prints shell ``export`` lines for the start script to ``eval`` (its output is captured and never shown), and nothing
else on stdout. A password is never printed, logged or written to a file: it lives in the exports, in memory. Problems
go to stderr without a password.

The users, all in the ``admin`` database:

* ``nova_app``: ``readWrite`` on Nova's database (NOVA_DATABASE);
* ``nova_anchors``: a role of its own that can only ``find`` and ``insert`` on the one collection ``nova_anchors.anchors``
  (NOVA_ANCHORS), and on nothing else in that database or any other, so a track that was cut is still detected: it can
  neither change nor remove an anchor. ``MongoAnchors`` (nova/anchors.py) uses that collection only, its ``set_aside``
  markers included (an insert). The collection is made here, as root, because that user cannot;
* ``nova_backup``: the built-in ``backup`` role (NOVA_BACKUP_DATABASE).

Environment: ``NOVA_MONGO_PORT`` (27017), ``NOVA_MONGO_DB`` (the database Nova uses, ``nova``) and ``NOVA_ANCHORS``
(left alone when already set, as one set from outside is).
"""

from __future__ import annotations

import os
import secrets
import sys
import time

from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError

REPLICA_SET = "rs0"
ANCHORS_DB = "nova_anchors"
ANCHORS_COLLECTION = "anchors"
ANCHORS_ROLE = "novaAnchorsInsertFind"


def _wait(fn, what: str, seconds: float = 90.0):
    end = time.monotonic() + seconds
    last = None
    while time.monotonic() < end:
        try:
            return fn()
        except PyMongoError as exc:
            last = exc
            time.sleep(0.5)
    raise SystemExit(f"tapas_mongo_setup: {what} did not happen in {seconds:.0f}s ({type(last).__name__})")


def _primary(client) -> None:
    if not client.admin.command("hello").get("isWritablePrimary"):
        raise PyMongoError("not a primary yet")


def setup(port: int, database: str, env: dict) -> dict[str, str]:
    """Initiate the replica set and make the users; returns the environment to export."""
    host = f"127.0.0.1:{port}"
    # before the first user exists mongod admits the localhost exception: initiate and make root, nothing else
    bare = MongoClient(host=f"mongodb://{host}/?directConnection=true", serverSelectionTimeoutMS=1500)
    _wait(lambda: bare.admin.command("ping"), "mongod answering")
    try:
        bare.admin.command("replSetInitiate", {"_id": REPLICA_SET, "members": [{"_id": 0, "host": host}]})
    except OperationFailure as exc:
        if exc.code != 23:  # AlreadyInitialized
            raise
    _wait(lambda: _primary(bare), "a primary")
    root_password = secrets.token_hex(24)
    bare.admin.command("createUser", "nova_root", pwd=root_password, roles=[{"role": "root", "db": "admin"}])
    bare.close()

    root = MongoClient(host=f"mongodb://{host}/?directConnection=true", username="nova_root", password=root_password,
                       authSource="admin", serverSelectionTimeoutMS=5000)
    admin = root.admin
    admin.command("createRole", ANCHORS_ROLE, roles=[], privileges=[
        {"resource": {"db": ANCHORS_DB, "collection": ANCHORS_COLLECTION}, "actions": ["find", "insert"]}])
    # the anchors collection is made here: the anchors user can only find and insert in it
    root[ANCHORS_DB].create_collection(ANCHORS_COLLECTION)
    users = {
        "nova_app": [{"role": "readWrite", "db": database}],
        "nova_anchors": [{"role": ANCHORS_ROLE, "db": "admin"}],
        "nova_backup": [{"role": "backup", "db": "admin"}],
    }
    passwords = {name: secrets.token_hex(24) for name in users}
    for name, roles in users.items():
        admin.command("createUser", name, pwd=passwords[name], roles=roles)
    # root has done its work: nothing outside this process holds its password, and it is dropped from the set
    admin.command("dropUser", "nova_root")
    root.close()

    query = f"authSource=admin&replicaSet={REPLICA_SET}&directConnection=true"

    def url(user: str, db: str) -> str:
        return f"mongodb://{user}:{passwords[user]}@{host}/{db}?{query}"

    out = {"NOVA_DATABASE": url("nova_app", database), "NOVA_BACKUP_DATABASE": url("nova_backup", database)}
    if not env.get("NOVA_ANCHORS"):
        out["NOVA_ANCHORS"] = url("nova_anchors", ANCHORS_DB)
    return out


def main() -> int:
    port = int(os.environ.get("NOVA_MONGO_PORT", "27017"))
    database = os.environ.get("NOVA_MONGO_DB", "nova")
    exports = setup(port, database, os.environ)
    for key, value in exports.items():
        # hex passwords and fixed text only: nothing here needs quoting beyond the single quotes
        print(f"export {key}='{value}'")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())

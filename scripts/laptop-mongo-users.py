#!/usr/bin/env python3
"""The laptop Mongo's users (docs/tapas-laptop.md), made as root and safe to run again.

    laptop-mongo-users.py check|users|verify|reset <config dir> <host:port>

Passwords are read from 0600 files in the config dir and never printed.
  nova          readWrite on `nova`                              (NOVA_DATABASE)
  nova_anchors  find + insert only on nova_anchors.anchors       (NOVA_ANCHORS)
  nova_backup   the built-in `backup` role                       (NOVA_BACKUP_DATABASE)
  root          for the laptop's own restores and admin
"""
import sys
from pathlib import Path

import pymongo
from pymongo.errors import OperationFailure, PyMongoError

ANCHOR_ROLE = "novaAnchorsAppendOnly"


def secret(conf: Path, name: str) -> str:
    return (conf / f"{name}.secret").read_text().strip()


def client(conf: Path, hostport: str, user: str, name: str) -> pymongo.MongoClient:
    return pymongo.MongoClient(
        host=hostport.split(":")[0], port=int(hostport.split(":")[1]), username=user, password=secret(conf, name),
        authSource="admin", directConnection=True, serverSelectionTimeoutMS=4000)


def upsert_user(admin, name, pwd, roles):
    if admin.system.users.find_one({"user": name, "db": "admin"}):
        admin.command("updateUser", name, pwd=pwd, roles=roles)
    else:
        admin.command("createUser", name, pwd=pwd, roles=roles)


def make_users(conf: Path, hostport: str) -> None:
    c = client(conf, hostport, "root", "mongo-root")
    admin = c["admin"]
    privilege = {"resource": {"db": "nova_anchors", "collection": "anchors"}, "actions": ["find", "insert"]}
    if admin.system.roles.find_one({"role": ANCHOR_ROLE, "db": "admin"}):
        admin.command("updateRole", ANCHOR_ROLE, privileges=[privilege], roles=[])
    else:
        admin.command("createRole", ANCHOR_ROLE, privileges=[privilege], roles=[])
    # the collection is made as root: the anchors user may not create one
    if "anchors" not in c["nova_anchors"].list_collection_names():
        c["nova_anchors"].create_collection("anchors")
    upsert_user(admin, "nova", secret(conf, "mongo-nova"), [{"role": "readWrite", "db": "nova"}])
    upsert_user(admin, "nova_anchors", secret(conf, "mongo-anchors"), [{"role": ANCHOR_ROLE, "db": "admin"}])
    upsert_user(admin, "nova_backup", secret(conf, "mongo-backup"), [{"role": "backup", "db": "admin"}])
    print("mongo users: nova, nova_anchors, nova_backup, root")


def verify(conf: Path, hostport: str) -> bool:
    ok = True

    def expect(label, fn, fails):
        nonlocal ok
        try:
            fn()
            got = False
        except OperationFailure:
            got = True
        except PyMongoError as e:
            print(f"mongo {label}: {type(e).__name__}")
            ok = False
            return
        if got != fails:
            ok = False
        print(f"mongo {label}: {'ok' if got == fails else 'WRONG'}")

    try:
        pymongo.MongoClient(host=hostport.split(":")[0], port=int(hostport.split(":")[1]), directConnection=True,
                            serverSelectionTimeoutMS=4000).list_database_names()
        print("mongo unauthenticated: WRONG (allowed)")
        ok = False
    except OperationFailure:
        print("mongo unauthenticated: refused")
    a = client(conf, hostport, "nova", "mongo-nova")
    expect("nova writes nova", lambda: a["nova"]["_probe"].insert_one({"x": 1}), fails=False)
    a["nova"]["_probe"].drop()
    expect("nova writes anchors", lambda: a["nova_anchors"]["anchors"].insert_one({"x": 1}), fails=True)
    b = client(conf, hostport, "nova_anchors", "mongo-anchors")
    expect("anchors insert", lambda: b["nova_anchors"]["anchors"].insert_one({"probe": True}), fails=False)
    expect("anchors find", lambda: b["nova_anchors"]["anchors"].find_one(), fails=False)
    expect("anchors delete", lambda: b["nova_anchors"]["anchors"].delete_many({"probe": True}), fails=True)
    expect("anchors update", lambda: b["nova_anchors"]["anchors"].update_many({}, {"$set": {"x": 1}}), fails=True)
    expect("anchors drop", lambda: b["nova_anchors"].drop_collection("anchors"), fails=True)
    expect("anchors writes nova", lambda: b["nova"]["x"].insert_one({}), fails=True)
    k = client(conf, hostport, "nova_backup", "mongo-backup")
    expect("backup reads", lambda: list(k["nova_anchors"]["anchors"].find().limit(1)), fails=False)
    expect("backup writes", lambda: k["nova"]["x"].insert_one({}), fails=True)
    r = client(conf, hostport, "root", "mongo-root")
    r["nova_anchors"]["anchors"].delete_many({"probe": True})  # tidy up the probe row (root only)
    return ok


def reset_demo(conf: Path, hostport: str) -> None:
    """Drop Nova's database and its anchors (root only), and make the anchors collection again. The users stay."""
    c = client(conf, hostport, "root", "mongo-root")
    c.drop_database("nova")
    c.drop_database("nova_anchors")
    c["nova_anchors"].create_collection("anchors")
    print("dropped databases nova and nova_anchors; the users and the replica set stay")


def main() -> int:
    cmd, conf, hostport = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
    if cmd == "check":  # root can sign in
        client(conf, hostport, "root", "mongo-root").admin.command("ping")
        client(conf, hostport, "root", "mongo-root").admin.command("usersInfo", 1)
        return 0
    if cmd == "users":
        make_users(conf, hostport)
        return 0
    if cmd == "reset":
        reset_demo(conf, hostport)
        return 0
    if cmd == "verify":
        return 0 if verify(conf, hostport) else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())

"""Stand-in app: serves "ok" on 8200 and logs what it reaches. Reads NOVA_DATABASE, NOVA_ANCHORS and the
NOVA_BACKUP_S3_* variables of the laptop data services; prints outcomes only, never a value."""
import datetime
import hashlib
import hmac
import http.server
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pymongo
from pymongo.errors import OperationFailure, PyMongoError

TIMEOUT_MS = 4000


def say(name, result):
    print(f"probe {name}: {result}", flush=True)


def outcome(fn):
    try:
        return fn()
    except OperationFailure as e:
        return f"refused ({e.code})"
    except PyMongoError as e:
        return f"unreachable ({type(e).__name__})"
    except (OSError, urllib.error.URLError) as e:
        return f"unreachable ({type(e).__name__})"


def mongo_unauthenticated():
    host = urllib.parse.urlsplit(os.environ["NOVA_DATABASE"].replace("mongodb://", "http://")).hostname
    port = urllib.parse.urlsplit(os.environ["NOVA_DATABASE"].replace("mongodb://", "http://")).port
    c = pymongo.MongoClient(host=host, port=port, directConnection=True, serverSelectionTimeoutMS=TIMEOUT_MS, connectTimeoutMS=3000, socketTimeoutMS=6000)
    c.list_database_names()
    return "ALLOWED (should be refused)"


def mongo_transaction():
    c = pymongo.MongoClient(os.environ["NOVA_DATABASE"], serverSelectionTimeoutMS=TIMEOUT_MS, connectTimeoutMS=3000, socketTimeoutMS=6000)
    coll = c.get_default_database()["_probe"]
    with c.start_session() as s:
        s.with_transaction(lambda ss: coll.insert_one({"t": time.time()}, session=ss))
    coll.drop()
    return "transaction ok"


def anchors():
    """Reads, and tries to delete and change: never inserts, since this is the real anchors collection and the user may not
    delete what it wrote (an earlier version of this probe left rows there that stopped Nova's start)."""
    c = pymongo.MongoClient(os.environ["NOVA_ANCHORS"], serverSelectionTimeoutMS=TIMEOUT_MS, connectTimeoutMS=3000, socketTimeoutMS=6000)
    coll = c.get_default_database()["anchors"]
    coll.find_one()
    refused = []
    for what, fn in (("delete", lambda: coll.delete_many({"_id": -1})), ("update", lambda: coll.update_many({"_id": -1}, {"$set": {"x": 1}}))):
        try:
            fn()
            return f"ALLOWED {what} (should be refused)"
        except OperationFailure:
            refused.append(what)
    return "find ok, " + " and ".join(refused) + " refused"


def _sign(key, msg):
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def s3(method, path, body=b""):
    endpoint = os.environ["NOVA_BACKUP_S3_ENDPOINT"]
    region = os.environ.get("NOVA_BACKUP_S3_REGION", "us-east-2")
    host = urllib.parse.urlsplit(endpoint).netloc
    now = datetime.datetime.now(datetime.timezone.utc)
    amz, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    payload = hashlib.sha256(body).hexdigest()
    headers = f"host:{host}\nx-amz-content-sha256:{payload}\nx-amz-date:{amz}\n"
    signed = "host;x-amz-content-sha256;x-amz-date"
    canonical = f"{method}\n{path}\n\n{headers}\n{signed}\n{payload}"
    scope = f"{day}/{region}/s3/aws4_request"
    to_sign = f"AWS4-HMAC-SHA256\n{amz}\n{scope}\n{hashlib.sha256(canonical.encode()).hexdigest()}"
    k = _sign(_sign(_sign(_sign(("AWS4" + os.environ["NOVA_BACKUP_S3_SECRET"]).encode(), day), region), "s3"),
              "aws4_request")
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    auth = (f"AWS4-HMAC-SHA256 Credential={os.environ['NOVA_BACKUP_S3_KEY_ID']}/{scope}, SignedHeaders={signed}, "
            f"Signature={sig}")
    req = urllib.request.Request(endpoint + path, data=body or None, method=method, headers={
        "x-amz-date": amz, "x-amz-content-sha256": payload, "Authorization": auth})
    with urllib.request.urlopen(req, timeout=TIMEOUT_MS / 1000) as r:
        return r.status, r.read()


def s3_roundtrip():
    bucket = os.environ["NOVA_BACKUP_S3_BUCKET"]
    key = f"/{bucket}/probe.txt"
    assert s3("PUT", key, b"probe")[0] == 200
    status, data = s3("GET", key)
    assert status == 200 and data == b"probe"
    s3("DELETE", key)
    return "put, get and delete ok"


def run_checks():
    say("mongo-unauthenticated", outcome(mongo_unauthenticated))
    say("mongo-app-user", outcome(mongo_transaction))
    say("mongo-anchors", outcome(anchors))
    say("s3", outcome(s3_roundtrip))


def loop():
    while True:
        try:
            run_checks()
        except Exception as e:  # keep the app up whatever a check does
            say("error", type(e).__name__)
        time.sleep(20)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok\n")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=loop, daemon=True).start()
    http.server.ThreadingHTTPServer(("0.0.0.0", 8200), Handler).serve_forever()

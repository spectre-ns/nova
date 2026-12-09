"""``nova selfcheck``: how a person or an agent who can't open the app learns that it works.

The start script (``scripts/tapas-start.sh``) runs it once Nova answers, and its one line goes to the app's log
(``docs/plans/nova-in-tapas.md``, Phase 3D):

    nova selfcheck: passed (commit <sha>)
    nova selfcheck: failed (commit <sha>)
      <check>: <what is wrong>            one line for each check that failed

Anything worth knowing that is not a failure (a key that is not set, say) follows as ``nova selfcheck: note: ...``.

It only reads. Outside a demo hub it writes nothing: no record, no access request, and it sends no ``X-Tapas-*``
header and renders no page as anyone. It never writes a secret's value or a record's content: a secret is named and
said to be set or missing, and what an error says is scrubbed of every secret in the environment and of any password
in a URL.

The checks are a list of named functions, each registered with ``@check("name")``: a check returns a note (or None), or
raises ``CheckFailed`` saying what is wrong. To add one, write a function and register it; nothing else changes.
"""

from __future__ import annotations

import json
import os
import re
import socket
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

TIMEOUT = 10.0
SEARCH_TIMEOUT = 25.0
# the outside hosts Nova uses (Google's joins once the Drive phase is in): a TLS handshake each, no key sent
OUTSIDE_HOSTS = ("api.anthropic.com", "api.github.com")
# (name, required): a missing required secret fails the check, a missing optional one is a note
EXPECTED_SECRETS = (("NOVA_SECRET", True), ("ANTHROPIC_API_KEY", False))


class CheckFailed(Exception):
    """A check's way of saying what is wrong, in words that hold no secret."""


@dataclass
class Context:
    env: dict
    port: int = 8200


@dataclass
class Result:
    name: str
    ok: bool
    detail: str = ""     # why it failed, or a note when it passed
    notes: list[str] = field(default_factory=list)


CHECKS: list[tuple[str, Callable[[Context], "str | None"]]] = []


def check(name: str):
    """Register a check: ``fn(ctx)`` returns None or a note, or raises ``CheckFailed``."""
    def register(fn):
        CHECKS.append((name, fn))
        return fn
    return register


# ------------------------------------------------------------------------------------------------------- reading
def commit(env=None) -> str:
    """The commit the image was built from: ``NOVA_COMMIT``, else the ``COMMIT`` file the image holds."""
    env = os.environ if env is None else env
    sha = str(env.get("NOVA_COMMIT", "")).strip()
    if not sha or sha == "unknown":
        here = Path(__file__).resolve().parent.parent
        for where in (Path(env.get("NOVA_COMMIT_FILE", "/app/COMMIT")), here / "COMMIT"):
            try:
                sha = where.read_text().strip() or sha
                break
            except OSError:
                continue
    return sha or "unknown"


_SECRETISH = re.compile(r"SECRET|KEY|TOKEN|PASSWORD|PASSPHRASE|DATABASE|ANCHORS", re.I)
_URL_PASSWORD = re.compile(r"(\w[\w+.-]*://[^/\s:@]*):[^@\s/]*@")


def scrub(text: str, env: dict) -> str:
    """``text`` without any password in a URL, and without the value of any variable that may be a secret."""
    text = _URL_PASSWORD.sub(r"\1:***@", str(text))
    for name, value in env.items():
        value = str(value)
        if _SECRETISH.search(name) and len(value) >= 6:
            text = text.replace(value, "***")
    return text


def _mongo_uri(env: dict) -> str:
    from .store import DEFAULT_URI
    return env.get("NOVA_DATABASE") or DEFAULT_URI


# ------------------------------------------------------------------------------------------------------- the checks
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@check("nova answers")
def nova_answers(ctx: Context):
    """Nova's server answers on its port. Any answer counts but a server error: a page is not fetched as anyone."""
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        opener.open(f"http://127.0.0.1:{ctx.port}/", timeout=TIMEOUT).close()
    except urllib.error.HTTPError as exc:  # 3xx, 401, 404: it answered
        if exc.code >= 500:
            raise CheckFailed(f"the server answered {exc.code}") from None
    except (OSError, ValueError) as exc:
        raise CheckFailed(f"nothing answers on port {ctx.port} ({type(exc).__name__})") from None


@check("mongo")
def mongo_transaction(ctx: Context):
    """MongoDB is a replica set and completes a transaction (a read, so nothing is written)."""
    import pymongo
    uri = _mongo_uri(ctx.env)
    client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=int(TIMEOUT * 1000))
    try:
        hello = client.admin.command("hello")
        if not hello.get("setName"):
            raise CheckFailed("the database is not a replica set, so it has no transactions")
        name = (pymongo.uri_parser.parse_uri(uri).get("database") or ctx.env.get("NOVA_DATABASE_NAME") or "nova")
        with client.start_session() as session:
            session.with_transaction(lambda s: client[name]["settings"].find_one({}, session=s))
    except CheckFailed:
        raise
    except pymongo.errors.PyMongoError as exc:
        raise CheckFailed(f"{type(exc).__name__}: {scrub(str(exc), ctx.env)[:200]}") from None
    finally:
        client.close()


@check("secrets")
def secrets_set(ctx: Context):
    """Each secret Nova expects is set. Named, never shown; a missing optional one is a note."""
    missing = [n for n, required in EXPECTED_SECRETS if required and not str(ctx.env.get(n, "")).strip()]
    if missing:
        raise CheckFailed(", ".join(missing) + (" is" if len(missing) == 1 else " are") + " not set")
    absent = [n for n, required in EXPECTED_SECRETS if not required and not str(ctx.env.get(n, "")).strip()]
    if absent:
        return ", ".join(absent) + (" is" if len(absent) == 1 else " are") + " not set"


@check("search")
def search_answers(ctx: Context):
    """SearXNG answers a query in JSON."""
    base = str(ctx.env.get("NOVA_SEARCH_URL", "")).strip()
    if not base:
        return "NOVA_SEARCH_URL is not set: no search to check"
    url = base.rstrip("/").split("?", 1)[0] + "/search?q=nova&format=json"
    try:
        with urllib.request.urlopen(url, timeout=SEARCH_TIMEOUT) as r:
            body = json.loads(r.read(4_000_000).decode("utf-8", "replace"))
    except (OSError, ValueError) as exc:
        raise CheckFailed(f"no JSON answer ({type(exc).__name__})") from None
    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise CheckFailed("the answer is JSON but has no results list")


@check("outside hosts")
def outside_hosts(ctx: Context):
    """The hosts Nova calls answer a TLS handshake. Nothing is sent after it, so no key goes out."""
    bad = []
    context = ssl.create_default_context()
    for host in OUTSIDE_HOSTS:
        try:
            with socket.create_connection((host, 443), timeout=TIMEOUT) as raw:
                with context.wrap_socket(raw, server_hostname=host):
                    pass
        except (OSError, ssl.SSLError) as exc:
            bad.append(f"{host} ({type(exc).__name__})")
    if bad:
        raise CheckFailed("no TLS handshake with " + ", ".join(bad))


# ------------------------------------------------------------------------------------- checks to be added, by lane
# Each is waiting for work that is not in this branch yet; add it with @check above, in the order it should run.
#   - "no viewer is refused": a request with no X-Tapas-Id gets a 401 (the sign-in lane, Phase 3A)
#   - "anchors answer": the anchor store answers (the anchors lane, Phase 3B; NOVA_ANCHORS is a Mongo URL)
#   - "prefix": prefix_status() from the prefix lane: whether a request through the gateway has come, and whether its
#     prefix matched NOVA_PUBLIC_URL (Phase 3D, "Under the app's prefix")
#   - on a demo hub (NOVA_DEMO=1) only: "demo is made", "demo pages carry the prefix" (fetched as a demo person through
#     the picker), and "a demo item is walked by its agent" on the model its
#     profile names (in Hermes, once Phase 10 is in)
#   - "module digests": the installed modules match their reviewed digests (Phase 2); "Hermes starts" (Phase 10)
#   - the hourly re-run of the read-only checks, as a tick of `nova serve --agents` calling run_checks()


# ----------------------------------------------------------------------------------------------------- running them
def run_checks(env=None, port: int = 8200) -> list[Result]:
    """Every check, in order; one that raises anything but ``CheckFailed`` fails too, named and scrubbed."""
    env = dict(os.environ if env is None else env)
    ctx = Context(env, port)
    results = []
    for name, fn in CHECKS:
        try:
            note = fn(ctx)
            results.append(Result(name, True, note or ""))
        except CheckFailed as exc:
            results.append(Result(name, False, scrub(str(exc), env)))
        except Exception as exc:  # a check that breaks is a failed check, never a crash
            results.append(Result(name, False, f"{type(exc).__name__}: {scrub(str(exc), env)[:200]}"))
    return results


def render(results: list[Result], sha: str) -> list[str]:
    failed = [r for r in results if not r.ok]
    lines = [f"nova selfcheck: {'failed' if failed else 'passed'} (commit {sha})"]
    lines += [f"  {r.name}: {r.detail}" for r in failed]
    lines += [f"nova selfcheck: note: {r.name}: {r.detail}" for r in results if r.ok and r.detail]
    return lines


def main(port: int = 8200, env=None, out=None) -> int:
    """Run every check and write the result; the exit status is 0 when they all pass."""
    out = out or sys.stdout
    env = dict(os.environ if env is None else env)
    results = run_checks(env, port)
    for line in render(results, commit(env)):
        print(line, file=out)
    out.flush()
    return 0 if all(r.ok for r in results) else 1

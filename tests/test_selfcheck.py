"""``nova selfcheck`` (nova/selfcheck.py): passes on a sound install and prints the commit; names each failed check;
never writes a secret's value; writes nothing."""

import http.server
import io
import json
import threading

import pytest

from nova import selfcheck
from tests.conftest import TEST_URI


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/search"):
            body = json.dumps({"query": "nova", "results": []}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        else:
            body = b"sign in"
            self.send_response(401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def sound(server, monkeypatch):
    """An environment in which every check passes: no outside host to reach, a server that answers on a port."""
    monkeypatch.setattr(selfcheck, "OUTSIDE_HOSTS", ())
    env = {"NOVA_SECRET": "s3cret-value-1234567890", "ANTHROPIC_API_KEY": "sk-ant-secret-value-xyz",
           "NOVA_DATABASE": TEST_URI, "NOVA_SEARCH_URL": f"http://127.0.0.1:{server}", "NOVA_COMMIT": "abc123def456"}
    return env, server


def run(env, port):
    out = io.StringIO()
    code = selfcheck.main(port=port, env=env, out=out)
    return code, out.getvalue()


def test_passes_on_a_sound_install_and_prints_the_commit(sound):
    env, port = sound
    code, text = run(env, port)
    assert code == 0, text
    assert text == "nova selfcheck: passed (commit abc123def456)\n"


def test_each_failed_check_is_named(sound):
    env, port = sound
    env["NOVA_DATABASE"] = "mongodb://127.0.0.1:1/?replicaSet=rs0&directConnection=true&serverSelectionTimeoutMS=300"
    del env["NOVA_SECRET"]
    env["NOVA_SEARCH_URL"] = "http://127.0.0.1:1"
    code, text = run(env, port)
    lines = text.splitlines()
    assert code == 1
    assert lines[0] == "nova selfcheck: failed (commit abc123def456)"
    failed = {line.split(":")[0].strip(): line for line in lines[1:] if line.startswith("  ")}
    assert set(failed) == {"mongo", "secrets", "search"}
    assert "NOVA_SECRET is not set" in failed["secrets"]


def test_nova_not_answering_is_named(sound):
    env, _ = sound
    code, text = run(env, 1)
    assert code == 1
    assert text.splitlines()[1].startswith("  nova answers: nothing answers on port 1")


def test_an_unreachable_outside_host_is_named(sound, monkeypatch):
    env, port = sound
    monkeypatch.setattr(selfcheck, "OUTSIDE_HOSTS", ("127.0.0.1",))  # nothing listens on its port 443
    monkeypatch.setattr(selfcheck, "TIMEOUT", 2.0)
    code, text = run(env, port)
    assert code == 1
    assert "  outside hosts: no TLS handshake with 127.0.0.1" in text


def test_a_missing_optional_key_is_a_note_not_a_failure(sound):
    env, port = sound
    del env["ANTHROPIC_API_KEY"]
    code, text = run(env, port)
    assert code == 0
    assert text.splitlines() == ["nova selfcheck: passed (commit abc123def456)",
                                 "nova selfcheck: note: secrets: ANTHROPIC_API_KEY is not set"]


def test_never_writes_a_secrets_value(sound):
    env, port = sound
    # a failing Mongo whose URL holds a password, and a check that breaks with a secret in its message
    env["NOVA_DATABASE"] = ("mongodb://nova_app:hunter2hunter2@127.0.0.1:1/nova?replicaSet=rs0&directConnection=true"
                            "&serverSelectionTimeoutMS=300")

    @selfcheck.check("leaky")
    def leaky(ctx):
        raise RuntimeError(f"cannot use {ctx.env['NOVA_SECRET']} or {ctx.env['ANTHROPIC_API_KEY']}")

    try:
        code, text = run(env, port)
    finally:
        selfcheck.CHECKS[:] = [c for c in selfcheck.CHECKS if c[0] != "leaky"]
    assert code == 1
    assert "leaky: RuntimeError" in text
    for value in ("hunter2hunter2", env["NOVA_SECRET"], env["ANTHROPIC_API_KEY"]):
        assert value not in text


def test_scrub_removes_url_passwords_and_secret_values():
    env = {"NOVA_SECRET": "abcdefghij", "OTHER": "visible-value"}
    text = selfcheck.scrub("mongodb://u:pw123@host:1/db and abcdefghij and visible-value", env)
    assert "pw123" not in text and "abcdefghij" not in text
    assert "visible-value" in text


def test_a_check_that_breaks_is_a_failed_check_not_a_crash(sound):
    env, port = sound

    @selfcheck.check("broken")
    def broken(ctx):
        raise ZeroDivisionError("x")

    try:
        code, text = run(env, port)
    finally:
        selfcheck.CHECKS[:] = [c for c in selfcheck.CHECKS if c[0] != "broken"]
    assert code == 1
    assert "  broken: ZeroDivisionError: x" in text


def test_the_commit_comes_from_the_environment_then_the_file(tmp_path):
    assert selfcheck.commit({"NOVA_COMMIT": "aaa"}) == "aaa"
    f = tmp_path / "COMMIT"
    f.write_text("bbb\n")
    assert selfcheck.commit({"NOVA_COMMIT": "unknown", "NOVA_COMMIT_FILE": str(f)}) == "bbb"
    assert selfcheck.commit({"NOVA_COMMIT_FILE": str(tmp_path / "none")}) == "unknown"


def test_it_writes_nothing_to_the_database(sound):
    import pymongo
    env, port = sound
    env["NOVA_DATABASE"] = TEST_URI.replace("27118/", "27118/selfcheck_probe", 1)
    client = pymongo.MongoClient(TEST_URI)
    client.drop_database("selfcheck_probe")
    code, text = run(env, port)
    assert code == 0, text
    assert client["selfcheck_probe"].list_collection_names() == []
    client.close()

"""The image run the way Tapas runs it (docs/plans/nova-in-tapas.md, Phase 3D): as an arbitrary uid with a read-only
root and only /tmp and /scratch writable. mongod, SearXNG and Nova come up on 127.0.0.1 inside it, SearXNG answers JSON,
the demo is made, the self-check's line reaches the log, and a stop shuts them down in order.

Skipped unless docker is here and the image is built (``docker build -t nova:local .``; ``NOVA_TEST_IMAGE`` names
another). It never pulls or pushes an image."""

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

IMAGE = os.environ.get("NOVA_TEST_IMAGE", "nova:local")
PUBLIC = "https://apps.example.org/u/owner/nova"
ROOT = Path(__file__).resolve().parent.parent


def _docker(*args, timeout=120, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=check)


def _have_image() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return _docker("image", "inspect", IMAGE, check=False, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


pytestmark = pytest.mark.skipif(not _have_image(), reason=f"docker and the image {IMAGE} are needed")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _listening(name: str) -> dict:
    """{port: address} of the sockets the container listens on, from /proc/net/tcp."""
    out = _docker("exec", name, "python", "-c",
                  "print(open('/proc/net/tcp').read())").stdout
    found = {}
    for line in out.splitlines()[1:]:
        f = line.split()
        if len(f) > 3 and f[3] == "0A":
            addr, port = f[1].split(":")
            found[int(port, 16)] = ".".join(str(int(addr[i:i + 2], 16)) for i in (6, 4, 2, 0))
    return found


@pytest.fixture(scope="module")
def container(tmp_path_factory):
    name = f"nova-image-test-{secrets.token_hex(4)}"
    port = _free_port()
    secret = secrets.token_hex(16)
    # Tapas mounts a shared app's home read-only (and ~/.cache with it): HOME here is a folder nothing may write in
    home = tmp_path_factory.mktemp("readonly-home")
    home.chmod(0o755)
    # Tapas mode, as the app runs: the anchors are not given, so the start script makes the anchors database and its user
    args = ["run", "-d", "--name", name, "--user", "150000:100", "--read-only", "--tmpfs", "/tmp",
            "--tmpfs", "/scratch", "-v", f"{home}:/home/tapas:ro", "-e", "HOME=/home/tapas",
            "-p", f"127.0.0.1:{port}:8200", "-e", f"NOVA_SECRET={secret}", "-e", "NOVA_DEMO=1", "-e", "NOVA_OVERLAY=openteams",
            "-e", "NOVA_AUTH=tapas", "-e", f"NOVA_PUBLIC_URL={PUBLIC}", "-e", "NOVA_DEMO_PICKER=1",
            "-e", "NOVA_DEFAULT_MODEL=standin"]  # no model server in the sandbox: the demo's agents answer from the stand-in
    _docker(*args, IMAGE)
    try:
        deadline = time.time() + 240
        log = ""
        while time.time() < deadline:
            log = _docker("logs", name, check=False).stdout
            if re.search(r"^nova selfcheck: (passed|failed)", log, re.M):
                break
            if _docker("inspect", "-f", "{{.State.Running}}", name, check=False).stdout.strip() != "true":
                break
            time.sleep(2)
        yield {"name": name, "port": port, "secret": secret, "home": home}
    finally:
        _docker("rm", "-f", name, check=False)


def test_everything_comes_up_on_loopback(container):
    listening = _listening(container["name"])
    assert listening[27017] == "127.0.0.1"
    assert listening[8888] == "127.0.0.1"
    assert listening[8200] == "0.0.0.0"
    with socket.create_connection(("127.0.0.1", container["port"]), timeout=5):
        pass


def test_it_runs_as_the_given_uid_and_writes_only_to_tmp_and_scratch(container):
    name = container["name"]
    assert _docker("exec", name, "id", "-u").stdout.strip() == "150000"
    assert _docker("exec", name, "sh", "-c", "touch /app/x 2>&1; echo $?").stdout.strip().endswith("1")
    assert _docker("exec", name, "sh", "-c", "touch /tmp/x /scratch/x && echo ok").stdout.strip() == "ok"


def test_searxng_answers_json(container):
    out = _docker("exec", container["name"], "python", "-c",
                  "import urllib.request,json;"
                  "print(type(json.load(urllib.request.urlopen('http://127.0.0.1:8888/search?q=nova&format=json',"
                  "timeout=30))['results']).__name__)").stdout.strip()
    assert out == "list"


def test_the_demo_is_made_and_the_self_check_line_is_in_the_log(container):
    logs = _docker("logs", container["name"], check=False)
    log = logs.stdout + logs.stderr
    assert "demo records and work" in log
    line = re.search(r"^nova selfcheck: (passed|failed) \(commit (\S+)\)$", log, re.M)
    assert line, log[-2000:]
    # a failed outside host is the sandbox's network, not the image: only the checks of the image itself are asserted
    after = log[line.end():].split("nova stop")[0]
    failed = re.findall(r"^  (\S[^:]*):", after, re.M) if line.group(1) == "failed" else []
    assert not [f for f in failed if f != "outside hosts"], log[-2000:]
    assert container["secret"] not in log
    assert not re.search(r"mongodb://[^\s'\"]*:[^\s'\"@]+@", log)
    # this start made the demo (its own mongod, a new init), so the checks that write ran: pages as a demo person, and an item
    assert re.search(r"^nova selfcheck: note: demo pages: \d+ pages carry the prefix /u/owner/nova$", log, re.M), log[-2000:]
    # (the server's own agent loop answers from the stand-in at once, so the item may have been worked before the walk)
    assert re.search(r"^nova selfcheck: note: demo item: (the \S+ agent walked one demo item on \S+|the agents had already "
                     r"worked the demo's items: none was left to walk)$", log, re.M), log[-2000:]


def test_the_anchors_are_in_mongo_and_nothing_was_written_under_home(container):
    log = _docker("logs", container["name"], check=False)
    text = log.stdout + log.stderr
    assert "NOVA_ANCHORS must be" not in text and "SetupError" not in text
    assert not list(container["home"].iterdir())  # the read-only home: not a file, not even ~/.cache
    assert "Read-only file system" not in text and "Permission denied" not in text


def test_a_stop_shuts_nova_then_searxng_then_mongod_down(container):
    _docker("stop", "-t", "60", container["name"], timeout=90)
    log = _docker("logs", container["name"], check=False).stdout
    order = [m for m in re.findall(r"^nova start: (nova|searxng|mongod) stopped$", log, re.M)]
    assert order == ["nova", "searxng", "mongod"], log[-1500:]
    assert json.loads(_docker("inspect", "-f", "{{json .State.ExitCode}}", container["name"]).stdout) == 0

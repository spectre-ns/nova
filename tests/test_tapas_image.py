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
def container():
    name = f"nova-image-test-{secrets.token_hex(4)}"
    port = _free_port()
    secret = secrets.token_hex(16)
    args = ["run", "-d", "--name", name, "--user", "150000:100", "--read-only", "--tmpfs", "/tmp", "--tmpfs", "/scratch",
            "-p", f"127.0.0.1:{port}:8200", "-e", f"NOVA_SECRET={secret}", "-e", "NOVA_DEMO=1",
            "-e", "NOVA_OVERLAY=openteams"]
    if "mongodb" not in (ROOT / "nova" / "track.py").read_text():
        # until Nova reads a Mongo URL in NOVA_ANCHORS (the anchors lane), the anchors go to a file under /tmp
        args += ["-e", "NOVA_ANCHORS=/tmp/nova-state/track.anchors"]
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
        yield {"name": name, "port": port, "secret": secret}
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
    log = _docker("logs", container["name"], check=False).stdout + _docker("logs", container["name"], check=False).stderr
    assert "demo records and work" in log
    line = re.search(r"^nova selfcheck: (passed|failed) \(commit (\S+)\)$", log, re.M)
    assert line, log[-2000:]
    # a failed outside host is the sandbox's network, not the image: only the checks of the image itself are asserted
    failed = re.findall(r"^  (\S[^:]*):", log[line.end():].split("nova stop")[0], re.M) if line.group(1) == "failed" else []
    assert not [f for f in failed if f != "outside hosts"], log[-2000:]
    assert container["secret"] not in log
    assert not re.search(r"mongodb://[^\s'\"]*:[^\s'\"@]+@", log)


def test_a_stop_shuts_nova_then_searxng_then_mongod_down(container):
    _docker("stop", "-t", "60", container["name"], timeout=90)
    log = _docker("logs", container["name"], check=False).stdout
    order = [m for m in re.findall(r"^nova start: (nova|searxng|mongod) stopped$", log, re.M)]
    assert order == ["nova", "searxng", "mongod"], log[-1500:]
    assert json.loads(_docker("inspect", "-f", "{{json .State.ExitCode}}", container["name"]).stdout) == 0

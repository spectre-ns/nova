"""The one way the tests run headless Chrome: find it, run a page in it, read what the page's script wrote into
``<pre id="out">``. Every browser test goes through ``chrome_say`` (or ``chrome_json``), so what happens when Chrome is
missing, will not run, or runs out of time is decided here once.

Chrome is *expected* where the workflow installs one (CI sets ``NOVA_TEST_CHROME``, and ``CI``): there a missing Chrome, a
Chrome that fails or times out, and a page that wrote nothing FAIL the test. Only where no Chrome is expected (a laptop
without one) does a test skip. A pass can never turn silently into a skip on CI.

Chrome needs its libraries on some machines: ``NOVA_TEST_CHROME_LIBS=<dir>`` is put on its ``LD_LIBRARY_PATH``.

The page runs under ``--virtual-time-budget``: its timers run as fast as the machine allows, and the budget ends the
run. Chrome draws no frames there (headless, no GPU), and may never fire what is timed by a frame: ``requestAnimationFrame``
callbacks, a ``<dialog>``'s close event, transitions, ``ResizeObserver`` and ``IntersectionObserver`` callbacks. A test
therefore never waits for one: it stubs ``requestAnimationFrame`` to a zero timer (``NO_FRAMES_JS``) where the code under test
asks for a frame, and waits on the state the code leaves, never on the event."""

from __future__ import annotations

import base64
import functools
import glob
import html as htmllib
import json
import os
import re
import shutil
import subprocess
import tempfile

import pytest

from nova.web import assets


def chrome_expected() -> bool:
    """True where a Chrome is to be had (CI, or a run that names one): its absence or failure is then a failure."""
    return bool(os.environ.get("NOVA_TEST_CHROME") or os.environ.get("CI"))


def _unavailable(why: str):
    if chrome_expected():
        pytest.fail(why + " (a Chrome is expected here: NOVA_TEST_CHROME or CI is set)", pytrace=False)
    pytest.skip(why)


def find_chrome() -> str | None:
    """The headless Chrome to use (NOVA_TEST_CHROME first), or None; where one is expected and none is found, the test fails."""
    named = os.environ.get("NOVA_TEST_CHROME")
    if named and not os.path.exists(named):
        pytest.fail(f"NOVA_TEST_CHROME names {named}, which is not there", pytrace=False)
    for c in [named, shutil.which("chromium"), shutil.which("google-chrome"), shutil.which("chrome-headless-shell"),
              *sorted(glob.glob(os.path.expanduser(
                  "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell")))]:
        if c and os.path.exists(c):
            return c
    if chrome_expected():
        pytest.fail("no headless Chrome found, and one is expected here (NOVA_TEST_CHROME or CI is set)", pytrace=False)
    return None


def _run(exe: str, url: str, tmp: str, tag: str, window, budget, timeout, shot) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if os.environ.get("NOVA_TEST_CHROME_LIBS"):
        env["LD_LIBRARY_PATH"] = os.environ["NOVA_TEST_CHROME_LIBS"]
    args = [exe, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp}/u{tag}"]
    if window:
        args.append(f"--window-size={window[0]},{window[1]}")
    if budget:
        args.append(f"--virtual-time-budget={budget}")
    try:
        if shot:
            subprocess.run(args + [f"--screenshot={shot}", url], capture_output=True, timeout=timeout, env=env)
        return subprocess.run(args + ["--dump-dom", url], capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        _unavailable(f"Chrome did not run: {exc}")


def chrome_say(*, doc: str | None = None, url: str | None = None, window: tuple[int, int] | None = None,
               budget: int = 300000, tries: int = 1, timeout: int = 90, shot: str | None = None) -> str:
    """What the page's script wrote into ``<pre id="out">``: the page ``doc`` (a file) or the page at ``url``, run in
    headless Chrome for ``budget`` ms of the page's time (``tries`` runs, each with a longer budget, while it has written
    nothing). Skips when no Chrome is expected and none runs; fails when one is expected, or when the page wrote nothing."""
    exe = find_chrome()
    if not exe:
        pytest.skip("no headless Chrome here")
    with tempfile.TemporaryDirectory() as tmp:
        if doc is not None:
            url = "file://" + os.path.join(tmp, "t.html")
            with open(os.path.join(tmp, "t.html"), "w", encoding="utf-8") as f:
                f.write(doc)
        assert url, "chrome_say needs a page or an address"
        stderr = ""
        for attempt in range(tries):
            ran = _run(exe, url, tmp, str(attempt), window, budget * (attempt + 1) if budget else None, timeout,
                       shot if attempt == 0 else None)
            stderr = ran.stderr
            if ran.returncode != 0:
                _unavailable(f"Chrome did not run (exit {ran.returncode}): " + ran.stderr[-300:])
            if '<pre id="out">' not in ran.stdout:  # Chrome ran: it is the page that is wrong, never a reason to skip
                pytest.fail("Chrome ran, but the page it dumped has no <pre id=out> (the page it was to reach never loaded); "
                            "its stderr ended: " + ran.stderr[-300:], pytrace=False)
            said = htmllib.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0])
            if said.strip():
                return said
    pytest.fail(f"the page's script wrote nothing in {tries} run(s); Chrome's stderr ended: {stderr[-300:]}", pytrace=False)


def chrome_json(**kw):
    """``chrome_say`` read as JSON; a dict that says ``error`` fails the test with it."""
    got = json.loads(chrome_say(**kw))
    if isinstance(got, dict) and "error" in got:
        pytest.fail(f"the page's script failed: {got['error']}", pytrace=False)
    return got


# ------------------------------------------------------------------------------------------------ pages

# a frame the page asks for runs at once, as a zero timer: where Chrome draws no frame the callback is never made
NO_FRAMES_JS = "window.requestAnimationFrame = (f) => setTimeout(() => f(performance.now()), 0);"


@functools.cache
def app_css() -> str:
    """The app's stylesheet with its fonts inlined (``data:`` urls). The served stylesheet names its fonts relatively
    (``url(fonts/...)``, beside /static/app.css); in a test page loaded from a file or inlined those 404, and the page
    would be measured in whatever fonts the runner has. Here the test page has Nova's own, always."""
    def inline(m: re.Match) -> str:
        data = (assets.FONT_DIR / m.group(1)).read_bytes()
        return "url(data:font/woff2;base64," + base64.b64encode(data).decode() + ")"
    css = re.sub(r"url\(fonts/([\w.-]+\.woff2)\)", inline, assets.CSS)
    assert "url(fonts/" not in css, "a font of the stylesheet was not inlined"
    return css


def after_load(script: str) -> str:
    """``script`` as it is to run in a test page: on load, once every font of the page has loaded (so what it measures is
    drawn in Nova's fonts, and not in the runner's), as a timer's turn (an error in it reaches ``window.onerror``). A font
    that cannot load is said in ``<pre id=out>``."""
    return ("window.addEventListener('load', () => {"
            "Promise.all([...document.fonts].map((f) => f.load())).then(() => document.fonts.ready).then(() => {"
            "const bad = [...document.fonts].filter((f) => f.status !== 'loaded').map((f) => f.family + ' ' + f.status);"
            "if (bad.length) throw new Error('fonts not loaded: ' + bad);"
            "setTimeout(() => {" + script + "}, 0);"
            "}).catch((e) => { const o = document.getElementById('out'); if (o) o.textContent = JSON.stringify({error: String(e)}); });"
            "});")

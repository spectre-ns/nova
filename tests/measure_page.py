"""A page drawn in headless Chrome with the app's own stylesheet, and what a script read from it: shared by the tests that
measure layout (tests/test_page_tables.py, tests/test_table_columns_in_browser.py, tests/test_phone_layout_in_browser.py).
Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""
import html
import json
import os
import re
import subprocess
import tempfile

import pytest

from nova.web import assets


def _measure(page: str, width: int, script: str) -> dict:
    """The page drawn at ``width`` in headless Chrome with its own stylesheet; ``script`` returns what to read."""
    from test_page_editor import _chrome
    exe = _chrome()
    if not exe:
        pytest.skip("no headless Chrome here")
    doc = re.sub(r'<link rel="stylesheet" href="/static/app.css">', lambda m: f"<style>{assets.CSS}</style>", page)
    doc = re.sub(r"<script[^>]*src=[^>]*></script>", "", doc)
    doc = doc.replace("</body>", "<pre id=out></pre><script>window.addEventListener('load', () => {"
                      "document.getElementById('out').textContent = JSON.stringify((() => {" + script + "})());});</script></body>")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(doc)
        env = dict(os.environ)
        if os.environ.get("NOVA_TEST_CHROME_LIBS"):
            env["LD_LIBRARY_PATH"] = os.environ["NOVA_TEST_CHROME_LIBS"]
        try:
            ran = subprocess.run([exe, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp}/u",
                                  f"--window-size={width},900", "--virtual-time-budget=5000", "--dump-dom",
                                  "file://" + path], capture_output=True, text=True, timeout=90, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            pytest.skip(f"Chrome did not run: {exc}")
    if ran.returncode != 0 or '<pre id="out">' not in ran.stdout:
        pytest.skip("Chrome did not run: " + ran.stderr[-300:])
    return json.loads(html.unescape(ran.stdout.split('<pre id="out">', 1)[1].split("</pre>", 1)[0]))

"""A page drawn in headless Chrome with the app's own stylesheet and fonts, and what a script read from it: shared by the
tests that measure layout (tests/test_page_tables.py, tests/test_table_columns_in_browser.py).
Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py. The run is
tests/chrome_helper.py's: where a Chrome is expected, one that does not run fails the test."""
import re

from chrome_helper import NO_FRAMES_JS, after_load, app_css, chrome_json


def _measure(page: str, width: int, script: str) -> dict:
    """The page drawn at ``width`` in headless Chrome with its own stylesheet and fonts; ``script`` returns what to read.

    ``script`` runs once Nova's fonts have loaded, and once the page's own script has fitted what it fits at that size
    (a table's width is fitted when the page resizes, which is asked for by a frame: headless Chrome may draw none, so a
    frame here is a zero timer, and the fit is asked for again after the fonts, as a resize does)."""
    doc = re.sub(r'<link rel="stylesheet" href="/static/app.css">', lambda m: f"<style>{app_css()}</style>", page)
    doc = re.sub(r"<script[^>]*src=[^>]*></script>", "", doc)
    doc = doc.replace("<body>", "<body><script>" + NO_FRAMES_JS + "</script>", 1)
    read = ("window.dispatchEvent(new Event('resize'));"  # what a window does once the fonts are in: the page fits itself again
            "setTimeout(() => { const got = (() => {" + script + "})();"
            "document.getElementById('out').textContent = JSON.stringify(got); }, 0);")
    doc = doc.replace("</body>", "<pre id=out></pre><script>" + after_load(read) + "</script></body>")
    return chrome_json(doc=doc, window=(width, 900), budget=5000)

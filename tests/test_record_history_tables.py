"""A record's history in words (``PassPages._history_in_words``, ``_field_text``): a table field is told a row a line, each
row by its columns' labels and the values it has (a column it leaves empty is not told), a change that empties a field says
it was cleared and what it was, and one that sets it says what it was set to. Walked on a trip of the trail outfitter
(tests/packs/flows), whose Draft legs are a table."""

import html
import re
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import M, snapshot_hub
from nova.web.server import App, make_handler
from test_web import call, token

FLOWS = str(Path(__file__).parent / "packs" / "flows")


@pytest.fixture
def firm(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("flow-details:outfitter", FLOWS, lambda h: h.install(FLOWS))


@pytest.fixture
def web(firm):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def _lines(page: str) -> list[str]:
    """What the history's versions say of each change, one entry per changed field, as words."""
    body = page.split('<table class="history-words">', 1)[1].split("</table>", 1)[0] if '<table class="history-words">' in page \
        else page.split("<table class='history-words'>", 1)[1].split("</table>", 1)[0]
    return [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", li)).split()) for li in re.findall(r"<li>(.*?)</li>", body, flags=re.S)]


def test_a_table_is_told_a_row_a_line_and_a_change_that_empties_it_says_it_was_cleared_and_what_it_was(firm, web):
    lee = M(firm, "lee")
    trip = f"Trip/{firm.create_record(lee, 'Trip', {'title': 'Ridge walk'})['id']}"
    firm.update_record(lee, trip, {"legs": [{"title": "Day one", "days": 2, "description": "Up the ridge"},
                                           {"title": "Day two", "days": 3}]})
    firm.update_record(lee, trip, {"legs": [{"title": "Day two", "days": 3}]})
    firm.update_record(lee, trip, {"legs": []})
    page = call(web, "GET", f"/records/{trip}?tab=history", token(firm, "lee"))[1]
    said = _lines(page)
    label = firm.record_type("Trip").field("legs")["label"]
    # a row is a line of its columns' labels and values, a column it leaves empty is not told (Day two has no description)
    assert f"{label} set to Leg Day one · Days 2 · What it is Up the ridge Leg Day two · Days 3" in said
    assert f"{label}: Leg Day one · Days 2 · What it is Up the ridge Leg Day two · Days 3 → Leg Day two · Days 3" in said
    assert f"{label} cleared (was Leg Day two · Days 3)" in said
    assert "Trip: Ridge walk" in said                                                   # the first version tells what it made

"""Small things the second groups walk found: a refusal starts with a capital letter, ..."""
import pytest

from conftest import snapshot_onto
from dmstree import build_dms
from nova.hub import Denied, Invalid
from nova.web.server import App
from test_web import server, token  # noqa: F401 - server is a fixture


@pytest.fixture
def dms(hub):
    snapshot_onto(hub, "dmstree:dms", build_dms, modules=["dms"])
    return hub


def test_a_refusal_starts_with_a_capital_letter_where_it_is_shown(dms):
    h = dms
    app = App(h, dev=False)
    req = {"method": "GET", "path": "/x", "headers": {}, "query": {}, "me": h.member("sam")}
    app._local.me = req["me"]
    page = app.error_page(req, Denied("it needs the document controller role"), ["whoever wrote it may not approve it"])
    assert "<p>It needs the document controller role</p>" in page and "<li>Whoever wrote it may not approve it</li>" in page
    from nova.web.records_pages import RecordPages
    assert RecordPages.refusal_html(Invalid("it is assigned to someone else"), "") == "<p>It is assigned to someone else</p>"
    assert RecordPages.refusal_html(Invalid("it is wrong"), "Not signed: ") == "<p>Not signed: it is wrong</p>"

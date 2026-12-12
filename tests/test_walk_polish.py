"""Small things the second groups walk found: a refusal starts with a capital letter, ..."""
import pytest

from conftest import snapshot_onto
from dmstree import build_dms
from nova.hub import Denied, Invalid
from nova.web.server import App
from test_core_is_neutral import yard  # noqa: F401  (the boatyard, built once)
from test_dms_training import dms  # noqa: F401  (document control with its demo)
from test_web import server, token  # noqa: F401 - server is a fixture


@pytest.fixture
def tree(hub):
    snapshot_onto(hub, "dmstree:dms", build_dms, modules=["dms"])
    return hub


def test_a_refusal_starts_with_a_capital_letter_where_it_is_shown(tree):
    h = tree
    app = App(h, dev=False)
    req = {"method": "GET", "path": "/x", "headers": {}, "query": {}, "me": h.member("sam")}
    app._local.me = req["me"]
    page = app.error_page(req, Denied("it needs the document controller role"), ["whoever wrote it may not approve it"])
    assert "<p>It needs the document controller role</p>" in page and "<li>Whoever wrote it may not approve it</li>" in page
    from nova.web.records_pages import RecordPages
    assert RecordPages.refusal_html(Invalid("it is assigned to someone else"), "") == "<p>It is assigned to someone else</p>"
    assert RecordPages.refusal_html(Invalid("it is wrong"), "Not signed: ") == "<p>Not signed: it is wrong</p>"


# ------------------------------------------------------------------------------ a "yours to do" notice ends with the work
def _told(hub, who):
    return [n for n in hub.db.items.find({"kind": "notice", "assignee": who, "hands": True}, sort="n")]


def test_the_notice_that_gave_work_is_done_when_the_work_is_taken_off_them(yard):  # noqa: F811
    hub, ids = yard
    eng = hub.engine
    una = hub.member("una")
    iid = eng.item(ids["items"][0])["id"]
    eng.take_over(una, iid, "Bo knows the pump", to="bo")
    assert [n["status"] for n in _told(hub, "bo")] == ["open"]
    eng.take_over(una, iid, "Bo is away", to="queue")                    # back in the queue: no longer Bo's
    assert [n["status"] for n in _told(hub, "bo")] == ["done"]
    closed = hub.db.events.find_one({"action": "notice.closed", "subject": f"item:{_told(hub, 'bo')[0]['_id']}"})
    assert closed and "no longer theirs" in closed["data"]["why"]


def test_the_notice_that_gave_work_is_done_when_a_move_of_the_record_does_the_work(dms):
    from conftest import M, make_doc
    from test_module_workflows import open_run
    from test_work_handoff import _file, post
    hub = dms
    rana = M(hub, "rana")
    d = make_doc(hub, rana, {"title": "Mooring procedure", "body": "Tie up fore and aft.", "keeper": "rana", "file": _file(hub)})
    run = open_run(hub, "dms-document", f"Document/{d['id']}")
    step = hub.workflow("dms-document")[0].step("revise")
    hub.engine.told_of_work(run, step, "rana", "Revise is yours to do.")
    assert set(n["status"] for n in _told(hub, "rana")) == {"open"}
    app = App(hub, dev=True)
    code, _, page = post(app, f"/records/Document/{d['id']}/move", "rana", to="review", _screen="1",
                         **{"assign:dms-document/approve": "amara"})
    assert code == 303, page
    assert hub.records.read("Document", d["id"])["status"] == "review"
    assert set(n["status"] for n in _told(hub, "rana")) == {"done"}

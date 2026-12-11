"""The end walk's layout findings (2026-12-11): a record page never scrolls sideways (long values wrap), the workflow strip
reads in order at every width, a narrow Document spaces page has no blank gap, the workflow and block pages have no side
column (their details come below the content), the sidebar has a heading only where it has links, and a Location option
does not start with a lone "…"."""

import re

from conftest import M
from nova.web.assets import CSS, JS
from nova.web.server import NO_SUBJECT, App
from test_web import call, server, token  # noqa: F401 - server is a fixture


def _rule(css: str, selector: str) -> str:
    """The declarations of the first rule that starts with ``selector{``."""
    return css.split(selector + "{", 1)[1].split("}", 1)[0]


def test_a_value_in_the_details_table_wraps_wherever_it_is_long_so_a_record_page_never_scrolls_sideways():
    rule = _rule(CSS, "table.kv td")
    assert "overflow-wrap:anywhere" in rule and "min-width:0" in rule


def test_a_long_workflow_strip_scrolls_inside_its_own_box_and_the_script_brings_the_current_stage_into_view():
    wide = CSS.split("@media (min-width:700px){\n  .wf-strip>ol.wfs{", 1)[1].split("}", 1)[0]
    assert "flex-wrap:nowrap" in wide and "overflow-x:auto" in wide          # one row: no wrapped rows, no lone chevron
    assert "flex:none" in CSS.split(".wf-strip>ol.wfs>li{", 1)[1].split("}", 1)[0]   # a stage keeps its moves in its own column
    assert ".wfs-now" in JS and "ol.wfs" in JS and "scrollLeft" in JS.split(".wf-strip>ol.wfs", 1)[1]


def test_the_navigator_button_row_of_a_narrow_page_is_not_stretched_into_a_blank_gap():
    narrow = CSS.split(".shell>.subnav{order:2}.shell>main{order:3}", 1)[1].split("}", 1)[0]
    assert ".shell{align-content:start}" in narrow.replace("\n", "").replace("  ", "")


def test_the_workflow_page_and_the_block_page_have_no_side_column_their_details_come_below(hub, server):
    rana = token(hub, "rana")
    pages = ["/workflows/workshop-customer-question", "/workflows/workshop-parts-reorder"]
    pages += [f"/blocks/{hub.blocks()[0]['block'].id}"]
    for path in pages:
        code, page = call(server, "GET", path, rana)
        assert code == 200, path
        assert 'class="issue' not in page and "issue-side" not in page and 'id="wf-slot"' not in page, path
        assert page.count('<aside class="details below">') == 1, path
        assert page.index('<aside class="details below">') > page.index("<h2>Versions</h2>") > 0, path   # below the content


def _sidebar(hub, monkeypatch, subjects, booking):
    app = App(hub, dev=False)
    app.subjects = subjects
    monkeypatch.setattr(hub, "of_base", lambda base: ["Booking"] if booking else [])
    return app._sidebar({"path": "/", "query": {}}, M(hub, "rana"))


def test_the_sidebar_has_an_organization_heading_only_when_there_are_links_under_it(hub, monkeypatch):
    bare = _sidebar(hub, monkeypatch, [], False)
    assert "Organization</div>" not in bare and '<div class="sec">Work</div>' in bare
    listed = _sidebar(hub, monkeypatch, [dict(NO_SUBJECT, type="Client", plural="Clients", path="clients")], False)
    under = listed.split('<div class="sec">Organization</div>', 1)[1].split('<div class="sec">', 1)[0]
    assert '<a class="nav' in under and 'href="/clients"' in under
    calendar = _sidebar(hub, monkeypatch, [], True)          # only the calendar: the heading is there for it
    assert re.search(r'<div class="sec">Organization</div>\s*<a class="nav[^>]*href="/schedule"', calendar)


def test_a_place_the_member_may_not_read_above_is_left_out_of_a_location_option_not_shown_as_a_lone_ellipsis():
    from nova.places import Places

    class Idx(Places):
        def __init__(self):
            pass

        def get(self, ref):
            return {"title": ref}

        def chain(self, ref):
            return ["Folder/b", "Space/a"]   # nearest owner first: the folder, then the space (not readable)

        def reaches(self, ref):
            return ref != "Space/a"

    idx = Idx()
    idx.hub = type("H", (), {"title": staticmethod(lambda r: r["title"]), "labelled": staticmethod(lambda r: "DFOLD-4 " + r["title"])})()
    label = idx.label("Folder/c")
    assert not label.startswith("…") and label == "Folder/b › DFOLD-4 Folder/c"

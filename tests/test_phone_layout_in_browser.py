"""Pages that must read on a phone (390 px) and on a desktop (1280 px), drawn in headless Chrome with the app's own
stylesheet: a tree of records with columns (the name keeps a readable line, the columns stack beneath it, nothing scrolls
sideways) and a table field of the details (its rows stack, each cell under its column's name, a long comment has the
whole width).

Chrome needs its libraries here: NOVA_TEST_CHROME_LIBS=<dir>, as in tests/test_board_columns.py."""

from conftest import M
from measure_page import _measure
from nova import views as viewmod
from nova.web.server import App
from test_ui_fixes import _rows_table
from test_view_via import _folders, _view

TREE = """
const rows = [...document.querySelectorAll('ul.tree.cols li:not(.tree-head)')].map(li => {
  const a = li.querySelector(':scope > a').getBoundingClientRect(), cs = [...li.querySelectorAll('.tree-c:not(.none)')];
  return {name: li.querySelector(':scope > a').textContent, w: a.width, h: a.height, bottom: a.bottom,
          cellsTop: cs.length ? Math.min(...cs.map(c => c.getBoundingClientRect().top)) : null,
          cellsRight: cs.length ? Math.max(...cs.map(c => c.getBoundingClientRect().right)) : 0, row: li.getBoundingClientRect().right};
});
const head = document.querySelector('ul.tree.cols li.tree-head');
return {inner: window.innerWidth, page: document.documentElement.scrollWidth, rows, head: head ? getComputedStyle(head).display : null,
        labels: [...document.querySelectorAll('ul.tree.cols .tree-c .vh')].slice(0, 3).map(v => getComputedStyle(v).position)};
"""

WITH_COLUMNS = '''id = "below"
title = "Below"
of = "Binder"

[[widget]]
kind = "tree"
title = "All below it"
type = "Binder"
via = "up"
columns = ["name", "up"]
'''


def _tree_page(hub) -> str:
    made = _folders(hub)
    amara = M(hub, "amara")
    for name in ("Let people save a cart and come back to it on another device without signing in again",
                 "Keep the receipts for every repair a customer asked for in one place, newest first"):
        hub.create_record(amara, "Binder", {"name": name, "up": {"reference": made["Root"]}})
    _view(hub, WITH_COLUMNS)
    v, me = hub.view("below"), amara
    one = viewmod.compute(hub, me, v, viewmod.context(hub, me, v, made["Root"]))[0]
    shown = App(hub, dev=False).view_widget({"me": me, "query": {}, "path": "/views/below"}, me, one, "Below")
    return f'<!doctype html><meta charset=utf-8><link rel="stylesheet" href="/static/app.css"><body><main>{shown}</main></body>'


def test_on_a_phone_a_tree_with_columns_keeps_its_names_readable_and_stacks_the_columns_beneath(hub):
    got = _measure(_tree_page(hub), 390, TREE)
    assert got["inner"] == 390 and got["page"] <= 390, got            # nothing scrolls sideways
    assert len(got["rows"]) >= 5
    for r in got["rows"]:
        assert r["w"] >= 150, r                                       # the name has a line of its own, not a sliver
        assert r["h"] <= 20 * 4, r                                    # a long name takes a few lines, not a column of letters
        assert r["cellsTop"] is None or r["cellsTop"] >= r["bottom"] - 1, r   # the columns are beneath it
        assert r["cellsRight"] <= r["row"] + 1, r
    assert got["head"] == "none"                                     # the names above the columns say nothing now
    assert set(got["labels"]) == {"static"}                           # so each cell says its own


def test_on_a_desktop_a_tree_with_columns_keeps_them_beside_the_name_under_their_heads(hub):
    got = _measure(_tree_page(hub), 1280, TREE)
    assert got["page"] <= 1280, got
    assert len(got["rows"]) >= 5
    for r in got["rows"]:
        assert r["cellsTop"] is None or r["cellsTop"] < r["bottom"], r  # the columns share the name's row
        assert r["w"] >= 300, r
    assert got["head"] == "flex"
    assert set(got["labels"]) == {"absolute"}                         # a screen reader's, not drawn


COMMENT = ("Please add a test for the long case, where the title of the pull request names a story that has since moved, "
           "and say in the description what you did about the review that asked for it. " * 2)
TABLE = """
const t = document.querySelector('table.kv table.rows'), box = t.closest('.tablewrap');
const cell = t.querySelector('td.col-long'), r = cell.getBoundingClientRect();
return {inner: window.innerWidth, page: document.documentElement.scrollWidth, boxScrolls: box.scrollWidth > box.clientWidth + 1,
        w: r.width, h: r.height, label: getComputedStyle(cell, '::before').content, thead: getComputedStyle(t.tHead).display,
        wideLabels: [...t.querySelectorAll('td')].slice(0, 5).map(td => td.getAttribute('data-label'))};
"""


def _comment_page() -> str:
    """The record page's own structure for a table field: the details table, its wide row, the table in its box."""
    table, *_ = _rows_table([("when", "date"), ("by", "string"), ("kind", "string"), ("comment", "text")], [
        {"when": "2026-12-01", "by": "Kim Fraser", "kind": "review", "comment": COMMENT},
        {"when": "2026-12-02", "by": "Lee Ashford", "kind": "note", "comment": "Done."}])
    return ('<!doctype html><meta charset=utf-8><link rel="stylesheet" href="/static/app.css"><body><main>'
            '<table class="kv"><tr class="kv-wide"><th colspan=2 scope=colgroup>Comments</th></tr>'
            f'<tr class="kv-wide"><td colspan=2>{table}</td></tr></table></main></body>')


def test_on_a_phone_a_table_field_stacks_its_rows_so_a_long_comment_has_the_whole_width():
    got = _measure(_comment_page(), 390, TABLE)
    assert got["inner"] == 390 and got["page"] <= 390, got
    assert not got["boxScrolls"], got                                 # no table wider than its box to scroll
    assert got["w"] >= 250, got                                       # the comment reads at the width of the card, not 1-2 letters
    assert got["h"] <= 20 * 14, got
    assert got["label"] == '"Comment"' and got["thead"] == "none", got   # each cell names its column once heads are gone


def test_on_a_desktop_a_table_field_stays_a_table_with_its_heads():
    got = _measure(_comment_page(), 1280, TABLE)
    assert got["page"] <= 1280 and got["thead"] != "none" and got["label"] in ("none", "normal"), got
    assert got["wideLabels"][0] == "When", got

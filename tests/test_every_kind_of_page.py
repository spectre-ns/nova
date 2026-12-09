"""Every kind of page in one tree: the wiki's home, its search and a widget's ``every_kind`` list a page of another module (document
control's controlled document is one) beside the wiki's own, marked with its kind, to whoever may read that kind and to no one else.

OpenTeams as its demo leaves it: a director reads the wiki and document control; the project researcher agent reads the wiki and
nothing of document control."""

import threading
from http.server import ThreadingHTTPServer

import pytest

from conftest import M, openteams_demo
from nova import views as viewmod
from nova.web.server import App, make_handler
from test_web import call, token

READER, WIKI_ONLY = "sophie", "projects-researcher"


@pytest.fixture
def team(monkeypatch):
    return openteams_demo(monkeypatch)


@pytest.fixture
def web(team):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(team, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


HOME = {"id": "test-pages-home", "title": "Pages", "widget": [
    {"kind": "tree", "title": "Spaces and pages", "type": "WikiPage", "every_kind": True,
     "where": "record.status != 'archived'", "columns": ["status"]},
    {"kind": "table", "title": "Recently changed", "type": "WikiPage", "every_kind": True,
     "where": "record.status != 'archived'", "limit": 10,
     "columns": [{"label": "Page", "path": "title"}, {"label": "Status", "path": "status"},
                 {"label": "Changed", "path": "meta.lastUpdated"}]}]}


def home(h):
    """A written view of the two every_kind widgets the wiki's own view had (it was removed in wiki 15)."""
    return viewmod.parse(viewmod.to_text(HOME), h)


def home_widgets(h, who):
    """The wiki home's widgets as the reader sees them, by title."""
    return {w["title"]: w for w in viewmod.compute(h, M(h, who), home(h))}


def test_a_controlled_document_is_a_kind_of_page_in_the_wiki_s_tree(team):
    assert team.record_type("Document").extends == "Page" and team.record_type("WikiPage").extends == "Page"
    assert set(team.tree_types("WikiPage")) == set(team.tree_types("Document")) == {"WikiPage", "Document", "DocumentFolder", "SbirBatch", "SbirProposal"}


def test_the_wiki_s_home_lists_every_kind_of_page_the_reader_may_read_each_marked_with_its_kind(team, web):
    assert team.check_view(home(team)) == []
    documents = {d["title"] for d in team.records.search("Document", limit=None)}
    assert documents
    for who in (READER, WIKI_ONLY):
        w = home_widgets(team, who)
        tree, recent = w["Spaces and pages"], w["Recently changed"]
        shown = [r["title"] for _, r in tree["tree"]]
        assert tree["total"] == len(tree["tree"]) and set(r["title"] for r in recent["rows"]) <= set(shown)
        assert "Delivery handbook" in shown
        if who == READER:
            # no SbirBatch: the demo makes none (the lead starts the month's)
            assert documents <= set(shown) and {r["resourceType"] for _, r in tree["tree"]} == {"WikiPage", "Document"}
        else:                                  # a wiki-only reader: no controlled document in the tree, the count or the list
            assert not (documents & set(shown)) and {r["resourceType"] for _, r in tree["tree"]} == {"WikiPage"}
            assert {r["resourceType"] for r in recent["rows"]} == {"WikiPage"}
    page = call(web, "GET", "/views/base-page-tree", token(team, READER))[1]
    # the generated outline is of the first kind of the family (Document): the other kinds carry their kind's name
    assert '<span class="kind-badge">Wiki page</span>' in page and "Statement of work" in page
    assert "Statement of work" not in call(web, "GET", "/views/base-page-tree", token(team, WIKI_ONLY))[1]


def test_the_wiki_s_own_search_finds_every_kind_of_page_the_reader_may_read(team, web):
    tok, other = token(team, READER), token(team, WIKI_ONLY)
    page = call(web, "GET", "/records/WikiPage?q=Handling", tok)[1]
    assert "Handling client data" in page and "Controlled document" in page and "No wiki pages match" not in page
    assert "Delivery handbook" in call(web, "GET", "/records/WikiPage?q=handbook", tok)[1]
    got = call(web, "GET", "/records/WikiPage?q=Handling", other)[1]
    assert "No wiki pages match" in got and "/records/Document/" not in got
    assert "Delivery handbook" in call(web, "GET", "/records/WikiPage?q=handbook", other)[1]
    # the list as it was without words: wiki pages only, as the type's own list
    assert "Handling client data" not in call(web, "GET", "/records/WikiPage", tok)[1]


def test_every_kind_is_for_a_widget_of_records_of_a_type_in_a_tree_of_kinds(team):
    says = lambda **kw: (lambda one, wrong: wrong or team.check_view(viewmod.View(id="t", title="T", widgets=[one])))(  # noqa: E731
        *viewmod.widget({"kind": "table", "type": "WikiPage", **kw}, 0))
    assert says(every_kind=True) == [] and says() == []
    assert "every_kind is true or false" in says(every_kind="yes")[0]
    other = next(t for t in team.record_types() if team.record_type(t).extends is None and not team.record_type(t).abstract
                 and t not in ("WikiPage", "Document") and team.record_type(t).fields)
    assert "is in no tree of kinds" in says(type=other, every_kind=True)[0]

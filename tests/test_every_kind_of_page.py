"""Every kind of page in one tree: a widget's ``every_kind`` list, and a type's own search, list a page of every other kind
that shares its tree (document control's folders, controlled documents and templates are kinds of page) beside its own,
marked with its kind, to whoever may read that kind and to no one else.

OpenTeams as its demo leaves it: a director reads document control; the project researcher agent reads nothing of it."""

import threading
from http.server import ThreadingHTTPServer

import pytest

from conftest import M, openteams_demo
from nova import views as viewmod
from nova.web.server import App, make_handler
from test_web import call, token

READER, NO_DOCUMENTS = "sophie", "projects-researcher"


@pytest.fixture
def team(monkeypatch):
    h = openteams_demo(monkeypatch)
    nova = {"id": "hub", "kind": "automation", "name": "Nova", "status": "active"}
    space = h.records.search("DocumentSpace", limit=1)[0]   # a folder in the demo's space of controlled documents
    h.create_record(nova, "DocumentFolder", {"title": "Policies", "owned_by": {"reference": f"DocumentSpace/{space['id']}"}})
    return h


@pytest.fixture
def web(team):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(team, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


HOME = {"id": "test-pages-home", "title": "Pages", "widget": [
    {"kind": "tree", "title": "Folders and documents", "type": "DocumentFolder", "every_kind": True,
     "where": "record.status != 'archived'", "columns": ["status"]},
    {"kind": "table", "title": "Recently changed", "type": "DocumentFolder", "every_kind": True,
     "where": "record.status != 'archived'", "limit": 10,
     "columns": [{"label": "Page", "path": "title"}, {"label": "Status", "path": "status"},
                 {"label": "Changed", "path": "meta.lastUpdated"}]}]}


def home(h):
    """A written view of two every_kind widgets, as a person's own view would hold them."""
    return viewmod.parse(viewmod.to_text(HOME), h)


def home_widgets(h, who):
    """The home's widgets as the reader sees them, by title."""
    return {w["title"]: w for w in viewmod.compute(h, M(h, who), home(h))}


def test_a_controlled_document_is_a_kind_of_page_in_the_folders_tree(team):
    assert team.record_type("Document").extends == "Page" and team.record_type("DocumentFolder").extends == "Folder"
    assert {"Document", "DocumentFolder"} <= set(team.tree_types("DocumentFolder")) == set(team.tree_types("Document"))


def test_the_home_lists_every_kind_of_page_the_reader_may_read_each_marked_with_its_kind(team, web):
    assert team.check_view(home(team)) == []
    documents = {d["title"] for d in team.records.search("Document", limit=None)}
    assert documents
    for who in (READER, NO_DOCUMENTS):
        w = home_widgets(team, who)
        tree, recent = w["Folders and documents"], w["Recently changed"]
        shown = [r["title"] for _, r in tree["tree"]]
        assert tree["total"] == len(tree["tree"]) and set(r["title"] for r in recent["rows"]) <= set(shown)
        if who == READER:
            assert documents <= set(shown) and "Policies" in shown
            assert {"Document", "DocumentFolder"} <= {r["resourceType"] for _, r in tree["tree"]}
        else:                                  # a reader of none of document control: nothing in the tree, the count or the list
            assert not shown and not recent["rows"] and tree["total"] == 0
    page = call(web, "GET", "/views/base-page-tree", token(team, READER))[1]
    assert "Statement of work" in page and "Policies" in page
    assert "Statement of work" not in call(web, "GET", "/views/base-page-tree", token(team, NO_DOCUMENTS))[1]


def test_a_type_s_own_search_finds_every_kind_of_page_the_reader_may_read(team, web):
    tok, other = token(team, READER), token(team, NO_DOCUMENTS)
    page = call(web, "GET", "/records/DocumentFolder?q=Handling", tok)[1]
    assert "Handling client data" in page and "Controlled document" in page
    assert "Policies" in call(web, "GET", "/records/DocumentFolder?q=policies", tok)[1]
    got = call(web, "GET", "/records/DocumentFolder?q=Handling", other)[1]
    assert "/records/Document/" not in got and "Handling client data" not in got
    # the list as it was without words: folders only, as the type's own list
    assert "Handling client data" not in call(web, "GET", "/records/DocumentFolder", tok)[1]


def test_every_kind_is_for_a_widget_of_records_of_a_type_in_a_tree_of_kinds(team):
    says = lambda **kw: (lambda one, wrong: wrong or team.check_view(viewmod.View(id="t", title="T", widgets=[one])))(  # noqa: E731
        *viewmod.widget({"kind": "table", "type": "DocumentFolder", **kw}, 0))
    assert says(every_kind=True) == [] and says() == []
    assert "every_kind is true or false" in says(every_kind="yes")[0]
    other = next(t for t in team.record_types() if team.record_type(t).extends is None and not team.record_type(t).abstract
                 and t not in ("DocumentFolder", "Document") and team.record_type(t).fields)
    assert "is in no tree of kinds" in says(type=other, every_kind=True)[0]

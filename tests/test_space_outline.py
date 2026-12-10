"""A space type's page is its spaces as a folded tree (``Hub.outline``, ``nova/web/outline.py``): the sidebar's Wiki spaces
and Document spaces open it. Each space holds its folders and pages, and theirs, as only the reader may read them; the
page offers a New <space> button, and a way to make what a space holds, to whoever may."""

import re

from conftest import M, make_doc
from test_dms_spaces import _folder, _space
from test_module_workflows import install, wiki  # noqa: F401 - wiki is a fixture: dms, the wiki and wiki-sop with their demos
from test_web import call, server, token  # noqa: F401 - server is a fixture


def ref_of(rec):
    return f"{rec['resourceType']}/{rec['id']}"


def _tree(hub):
    rana = M(hub, "rana")
    space = _space(hub, "Quality manual")
    other = _space(hub, "Empty shelf")
    sref = ref_of(space)
    procedures = _folder(hub, rana, "Procedures", sref)
    nested = _folder(hub, rana, "Supplier controls", ref_of(procedures), ref_of(procedures))
    doc = make_doc(hub, rana, {"title": "Supplier checklist", "parent": ref_of(nested)})
    top = make_doc(hub, rana, {"title": "Quality policy", "owned_by": {"reference": sref}})
    return space, other, procedures, nested, doc, top


def test_the_outline_nests_spaces_folders_and_documents_in_one_read_for_each_type(wiki):
    hub = wiki
    space, other, procedures, nested, doc, top = _tree(hub)
    nodes = {n["ref"]: n for n in hub.outline(M(hub, "rana"), "DocumentSpace")}
    assert {ref_of(space), ref_of(other)} <= set(nodes)   # and the demo's own
    q = nodes[ref_of(space)]
    assert [k["ref"] for k in q["kids"]] == [ref_of(procedures), ref_of(top)]   # folders first, then documents
    assert [k["ref"] for k in q["kids"][0]["kids"]] == [ref_of(nested)]
    assert [k["ref"] for k in q["kids"][0]["kids"][0]["kids"]] == [ref_of(doc)]
    assert q["n"] == 4 and nodes[ref_of(other)]["kids"] == [] and nodes[ref_of(other)]["n"] == 0
    assert {"DocumentSpace", "WikiSpace"} <= set(hub.space_types())
    assert hub.outline(M(hub, "rana"), "Document") is None and hub.outline(M(hub, "rana"), "DocumentFolder") is None   # no space
    reads: list[str] = []
    real = hub.records.search
    hub.records.search = lambda t, *a, **k: (reads.append(t), real(t, *a, **k))[1]
    try:
        hub.outline(M(hub, "rana"), "DocumentSpace")
    finally:
        hub.records.search = real
    assert sorted(reads) == sorted(set(reads))   # one query a type, never one a record


def test_the_outline_shows_only_what_the_person_may_read_and_not_what_a_type_hides(wiki):
    hub = wiki
    _tree(hub)
    assert hub.outline(M(hub, "billing-agent"), "DocumentSpace") is None   # an agent whose role does not read documents
    assert hub.outline(M(hub, "billing-agent"), "WikiSpace") is None
    olivia = M(hub, "dr-liam")
    wspace = hub.records.search("WikiSpace", limit=1)[0]
    gone = hub.create_record(olivia, "WikiPage", {"title": "Old and archived", "owned_by": ref_of(wspace)})
    hub.update_record(olivia, ref_of(gone), {"status": "archived"})   # the wiki's navigator hides archived pages: so does this
    held = {k["rec"]["title"] for n in hub.outline(olivia, "WikiSpace") for k in n["kids"]}
    assert held and "Old and archived" not in held


def _page(server, hub, who, path, query=""):
    code, html = call(server, "GET", path + query, token(hub, who))
    assert code == 200, path
    return html


def test_the_sidebar_entries_open_the_trees_with_spaces_folded_and_what_they_hold_inside(wiki, server):
    hub = wiki
    space, other, procedures, nested, doc, top = _tree(hub)
    side = _page(server, hub, "rana", "/")
    assert 'href="/records/DocumentSpace"' in side and 'href="/records/WikiSpace"' in side
    html = _page(server, hub, "rana", "/records/DocumentSpace")
    assert 'class="otree ot-still" data-tree="DocumentSpace"' in html and "<table" not in html
    toggles = len(hub.records.search("DocumentSpace", limit=None)) + len(hub.records.search("DocumentFolder", limit=None))
    assert html.count("<details data-id") == toggles   # every space and folder, and no document: it holds nothing
    assert not re.search(r'<details data-id="[^"]*" open', html)   # every space starts folded
    order = [html.index(f'href="/records/{r}"') for r in (ref_of(space), ref_of(procedures), ref_of(nested), ref_of(doc))]
    assert order == sorted(order)   # a folder follows its space, a document its folder, in the one tree
    assert f'href="/records/{ref_of(top)}"' in html and "Nothing here yet" in html and "Expand all" in html and "Collapse all" in html
    key = hub.key_shown(hub.records.read("Document", doc["id"]))
    assert f'<span class="key">{key}</span>' in html
    assert f'ot-document" href="/records/{ref_of(doc)}"' in html
    assert 'class="loz' in html   # a document not yet in force says so
    wiki_html = _page(server, hub, "rana", "/records/WikiSpace")
    assert 'data-tree="WikiSpace"' in wiki_html and "Quality manual" not in wiki_html and "Supplier checklist" not in wiki_html
    here = _page(server, hub, "rana", "/records/DocumentSpace", f"?at={ref_of(doc)}")
    assert 'aria-current=page' in here and re.search(rf'<details data-id="{ref_of(space)}" open', here)   # opened to the record
    assert 'ot-row on' in here and "<table" in _page(server, hub, "rana", "/records/DocumentSpace", "?as=list")
    assert "<table" in _page(server, hub, "rana", "/records/DocumentSpace", "?q=quality")   # a search is a list of what matched


def test_the_new_space_buttons_are_for_whoever_may_make_one_and_a_space_offers_what_it_holds(wiki, server):
    hub = wiki
    space, other, procedures, nested, doc, top = _tree(hub)
    for who, wiki_btn, docs_btn in (("rana", True, True), ("dr-liam", True, False)):   # a controller makes both, an editor a wiki space only
        w = _page(server, hub, who, "/records/WikiSpace")
        d = _page(server, hub, who, "/records/DocumentSpace")
        assert ('<a class="btn primary" href="/records/WikiSpace/new" data-modal>New wiki space</a>' in w) is wiki_btn, who
        assert ('<a class="btn primary" href="/records/DocumentSpace/new" data-modal>New document space</a>' in d) is docs_btn, who
        assert "Create</a>" not in w and "Create</a>" not in d
    html = _page(server, hub, "rana", "/records/DocumentSpace")
    sref = ref_of(space)
    assert f'href="/records/DocumentFolder/new?owned_by={sref}" data-modal' in html     # a folder lands in its space
    assert 'aria-label="New document folder in Quality manual"' in html
    fref = ref_of(procedures)
    assert f'href="/records/Document/new?owned_by={fref}" data-modal' in html
    assert "No wiki" not in html and 'href="/records/WikiPage/new?owned_by=' not in html   # a document space offers no wiki page
    liam = _page(server, hub, "dr-liam", "/records/DocumentSpace")   # who may write no documents is offered no way to make one
    assert "/new?owned_by=" not in liam and "Nothing here yet" in liam
    # the navigator beside a page: one "+ New" menu, with New space in it, for whoever may
    page = hub.records.search("WikiPage", limit=1)[0]
    nav = lambda who: re.search(r'<nav class="subnav".*?</nav>', _page(server, hub, who, f"/records/WikiPage/{page['id']}"), re.S).group(0)
    assert '>New space</a>' in nav("rana") and '>New space</a>' in nav("dr-liam")   # both may make a wiki space
    docnav = lambda who: re.search(r'<nav class="subnav".*?</nav>', _page(server, hub, who, f"/records/{ref_of(doc)}"), re.S).group(0)
    assert 'href="/records/DocumentSpace/new"' in docnav("rana") and "New space" not in docnav("dr-liam")   # only a controller makes a document space

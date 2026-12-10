"""Controlled documents are kept in document spaces and document folders (dms 13): never loose, never under a wiki page.
A document controller makes a space, whoever may write documents makes folders (which nest and have no review, no
signature and no text of their own), the upgrade moves what an older version left, and wiki-sop asks where the
document it makes is kept."""

import re

import pytest

from conftest import M, a_document_space, make_doc
from nova.hub import Denied, Invalid
from test_module_workflows import install, wiki  # noqa: F401 - wiki is a fixture: dms, the wiki and wiki-sop with their demos
from test_web import call, server, token  # noqa: F401 - server is a fixture


def _space(hub, name="Manual"):
    return hub.create_record(M(hub, "rana"), "DocumentSpace", {"name": name})


def _folder(hub, actor, title, owner, parent=None):
    data = {"title": title, "owned_by": {"reference": owner}}
    if parent:
        data["parent"] = {"reference": parent}
    return hub.create_record(actor, "DocumentFolder", data)


def _ref(v):
    """A reference as stored: the text, or the object with it."""
    return v.get("reference") if isinstance(v, dict) else v


def _named(hub, rtype, title):
    return next(p for p in hub.records.search(rtype, limit=None) if p.get("title") == title)


def test_a_folder_is_a_page_that_holds_pages_and_shows_no_text_of_its_own(wiki):
    hub = wiki
    rt = hub.record_type("DocumentFolder")
    assert hub.is_a("DocumentFolder", "Folder") and hub.is_a("DocumentFolder", "Page") and rt.abstract is False
    assert {"DocumentSpace", "DocumentFolder"} <= set(hub.record_type("Document").owner["target"])   # and the others it may be kept in
    body = rt.field("body")
    assert body is not None and body["type"] == "markdown" and body["show"] is False   # kept, as a Page has it, never shown
    assert rt.layout == "record"


def test_a_document_is_kept_in_a_space_or_a_folder_never_loose_and_never_under_a_wiki_page(wiki):
    hub = wiki
    rana = M(hub, "rana")
    with pytest.raises(Invalid):   # not loose
        hub.create_record(rana, "Document", {"title": "Loose"})
    wspace = hub.records.search("WikiSpace", limit=1)[0]
    with pytest.raises(Invalid):   # not owned by a wiki space
        hub.create_record(rana, "Document", {"title": "In notes", "owned_by": {"reference": f"WikiSpace/{wspace['id']}"}})
    page = _named(hub, "WikiPage", "Clinic handbook")
    space = _space(hub)
    sref = f"DocumentSpace/{space['id']}"
    with pytest.raises(Invalid):   # not under a wiki page
        hub.create_record(rana, "Document", {"title": "Under a page", "owned_by": {"reference": sref},
                                             "parent": f"WikiPage/{page['id']}"})
    with pytest.raises(Invalid):
        hub.create_record(rana, "Document", {"title": "Owned by a page", "owned_by": {"reference": f"WikiPage/{page['id']}"}})
    top = make_doc(hub, rana, {"title": "At the top", "owned_by": {"reference": sref}})
    assert hub.owner_chain(hub.records.read("Document", top["id"])) == [sref]
    with pytest.raises(Invalid):   # moved under a wiki page afterwards
        hub.update_record(rana, f"Document/{top['id']}", {"parent": f"WikiPage/{page['id']}"})
    folder = _folder(hub, rana, "Procedures", sref)
    inside = make_doc(hub, rana, {"title": "In a folder", "parent": f"DocumentFolder/{folder['id']}"})
    rec = hub.records.read("Document", inside["id"])   # its owner and its parent are one record
    assert _ref(rec["owned_by"]) == f"DocumentFolder/{folder['id']}"
    assert hub.owner_chain(rec) == [f"DocumentFolder/{folder['id']}", sref]
    moved = hub.update_record(rana, f"Document/{top['id']}", {"owned_by": {"reference": f"DocumentFolder/{folder['id']}"}})
    assert _ref(moved["parent"]) == f"DocumentFolder/{folder['id']}"
    assert any(e["subject"] == f"Document/{top['id']}" and e["action"] == "record.updated"
               for e in hub.db.events.find({"subject": f"Document/{top['id']}"}))   # a move is on the track like any write


def test_folders_nest_and_a_folder_is_kept_in_a_space_or_a_folder_only(wiki):
    hub = wiki
    rana = M(hub, "rana")
    sref = f"DocumentSpace/{_space(hub)['id']}"
    a = _folder(hub, rana, "Quality", sref)
    b = _folder(hub, rana, "Procedures", f"DocumentFolder/{a['id']}", f"DocumentFolder/{a['id']}")
    c = _folder(hub, rana, "Clinical", f"DocumentFolder/{b['id']}", f"DocumentFolder/{b['id']}")
    assert hub.owner_chain(hub.records.read("DocumentFolder", c["id"])) == [f"DocumentFolder/{b['id']}",
                                                                            f"DocumentFolder/{a['id']}", sref]
    doc = make_doc(hub, rana, {"title": "Hand hygiene", "parent": f"DocumentFolder/{c['id']}"})
    assert hub.owner_chain(hub.records.read("Document", doc["id"]))[-1] == sref
    with pytest.raises(Invalid):   # a folder never sits under a document or a wiki page, or loose
        hub.create_record(rana, "DocumentFolder", {"title": "Loose"})
    page = _named(hub, "WikiPage", "Clinic handbook")
    with pytest.raises(Invalid):
        hub.create_record(rana, "DocumentFolder", {"title": "Under a page", "owned_by": {"reference": sref},
                                                   "parent": f"WikiPage/{page['id']}"})
    with pytest.raises(Invalid):   # nor under itself, or under what it holds
        hub.update_record(rana, f"DocumentFolder/{a['id']}", {"parent": f"DocumentFolder/{c['id']}"})
    assert hub.records.read("DocumentFolder", c["id"]).get("body") in (None, "")   # no text of its own


def test_controllers_make_spaces_and_writers_make_folders_and_nobody_else_makes_either(wiki):
    hub = wiki
    rana, sam, liam = M(hub, "rana"), M(hub, "sam"), M(hub, "dr-liam")
    assert "document-controller" in rana["roles"] and "document-author" not in sam["roles"]
    hub.set_roles(rana, "sam", sam["roles"] + ["document-author"])    # an author who is no controller
    sam = M(hub, "sam")
    with pytest.raises(Denied):
        hub.create_record(sam, "DocumentSpace", {"name": "Mine"})
    space = _space(hub)
    sref = f"DocumentSpace/{space['id']}"
    with pytest.raises(Denied):    # nor renames one
        hub.update_record(sam, sref, {"name": "Renamed by an author"})
    hub.update_record(rana, sref, {"name": "Quality manual"})
    assert hub.records.read("DocumentSpace", space["id"])["name"] == "Quality manual"
    folder = _folder(hub, sam, "Forms", sref)    # a writer of documents makes a folder in it, with no review or signature
    hub.update_record(sam, f"DocumentFolder/{folder['id']}", {"title": "Forms and templates"})
    assert hub.records.read("DocumentFolder", folder["id"]).get("status") is None
    assert not hub.record_type("DocumentFolder").signatures
    assert any(e["action"] == "record.created" for e in hub.db.events.find({"subject": f"DocumentFolder/{folder['id']}"}))
    assert "document-controller" not in liam["roles"] and "document-author" not in liam["roles"]
    with pytest.raises(Denied):
        hub.create_record(liam, "DocumentFolder", {"title": "Mine", "owned_by": {"reference": sref}})
    with pytest.raises(Denied):
        hub.create_record(liam, "DocumentSpace", {"name": "Mine"})
    assert hub.may_read(liam, "DocumentSpace")      # everyone reads where documents are kept


def _old(hub, title, parent=None, **kw):
    """A document as an older dms left it: owned by no one, and perhaps under a page (written straight to the store)."""
    rec = {"resourceType": "Document", "title": title, "status": "released", "keeper": "rana", **kw}
    if parent:
        rec["parent"] = parent
    return f"Document/{hub.records.create('Document', rec)['id']}"


def _run_upgrade(hub):
    dmspack = next(m for m in hub.pack.modules if m.id == "dms").module
    actor = {"id": "hub", "kind": "automation", "name": "Nova"}
    hub.upgrade_state = {}
    got, made, moved = {"more": True}, [], []
    while got and got.get("more"):
        got = dmspack.upgrade_spaces(hub, actor)
        made += got["spaces_and_folders_made"]
        moved += got["documents_moved"]
    return made, moved


def test_the_upgrade_moves_documents_into_a_space_and_folders_named_after_the_pages_they_sat_under(wiki):
    hub = wiki
    rana = M(hub, "rana")
    handbook, rooms = _named(hub, "WikiPage", "Clinic handbook"), _named(hub, "WikiPage", "How we work")
    kept = make_doc(hub, rana, {"title": "Already kept"})    # already in a space: left alone
    one = _old(hub, "Under the handbook", f"WikiPage/{handbook['id']}")
    two = _old(hub, "Also under the handbook", f"WikiPage/{handbook['id']}")
    three = _old(hub, "Under how we work", f"WikiPage/{rooms['id']}")
    bare = _old(hub, "Under nothing")
    kept_before = hub.records.read("Document", kept["id"])
    made, moved = _run_upgrade(hub)
    spaces = [s for s in hub.records.search("DocumentSpace", limit=None) if s["name"] == "Controlled documents"]
    assert len(spaces) == 1 and len(moved) == 4
    sref = f"DocumentSpace/{spaces[0]['id']}"
    folders = {f["title"]: f for f in hub.records.search("DocumentFolder", limit=None) if _ref(f.get("owned_by")) == sref}
    assert set(folders) == {"Clinic handbook", "How we work"}    # one folder for each page, at the top of the space
    fref = lambda t: f"DocumentFolder/{folders[t]['id']}"
    for ref, where in ((one, fref("Clinic handbook")), (two, fref("Clinic handbook")), (three, fref("How we work"))):
        rec = hub.records.read(*ref.split("/", 1))
        assert _ref(rec["owned_by"]) == where and _ref(rec["parent"]) == where
        assert hub.owner_chain(rec) == [where, sref]
    top = hub.records.read(*bare.split("/", 1))
    assert _ref(top["owned_by"]) == sref and not top.get("parent")
    assert hub.records.read("Document", kept["id"])["owned_by"] == kept_before["owned_by"]   # untouched
    assert len(made) == 3 and sref in made
    ev = hub.db.events.find_one({"subject": one, "action": "record.updated"}, sort="-at") or {}
    assert "dms module 13" in str((ev.get("data") or {}).get("comment"))    # on the track, by Nova
    again, moved_again = _run_upgrade(hub)    # idempotent: nothing is moved or made twice
    assert again == [] and moved_again == []
    assert len([s for s in hub.records.search("DocumentSpace", limit=None) if s["name"] == "Controlled documents"]) == 1
    assert len([f for f in hub.records.search("DocumentFolder", limit=None) if f["title"] == "Clinic handbook"]) == 1


def test_the_upgrade_makes_no_space_when_every_document_is_kept_already(wiki):
    hub = wiki
    assert not any(s["name"] == "Controlled documents" for s in hub.records.search("DocumentSpace", limit=None))
    made, moved = _run_upgrade(hub)
    assert made == [] and moved == []
    assert not any(s["name"] == "Controlled documents" for s in hub.records.search("DocumentSpace", limit=None))


def test_the_sidebar_has_one_entry_document_spaces_and_the_documents_board_stays_under_views(wiki, server):
    from nova.web.server import App
    hub = wiki
    app = App(hub, dev=False)
    rana = hub.member("rana")
    shown = {v.id: v for v in app._sidebar_views(rana)}
    assert "dms-documents" in shown and shown["dms-documents"].title == "Documents"
    listed = {v.id for v in hub.views_for(rana)}
    for left_out in ("base-documentfolder-list", "base-document-list", "base-documentspace-list"):
        assert left_out not in shown and (left_out in listed or hub.view(left_out) is not None)
    tok = token(hub, "rana")
    side = call(server, "GET", "/", tok)[1]
    assert 'href="/records/DocumentSpace"' in side and 'href="/records/Document"' not in side
    assert 'href="/records/DocumentFolder"' not in side and 'href="/views/dms-documents"' in side
    assert "Controlled documents</a>" not in side and "Document folders</a>" not in side
    assert call(server, "GET", "/records/DocumentFolder", tok)[0] == 200    # still open by its address
    space = hub.records.search("DocumentSpace", limit=1)[0]
    page = call(server, "GET", f"/records/DocumentSpace/{space['id']}", tok)
    tabs = re.search(r'<nav class="tabs".*?</nav>', page[1], re.S)
    assert page[0] == 200 and not (tabs and "Controlled documents" in tabs.group(0))   # what it holds is in the tree beside it
    form = call(server, "GET", "/records/DocumentFolder/new", tok)[1]
    assert 'name="title"' in form
    # a folder has no text of its own: its form has no body box (the chat's is the only one), as a document's has
    assert form.count('name="body"') == 1 < call(server, "GET", "/records/Document/new", tok)[1].count('name="body"')


def test_a_controlled_document_made_from_a_wiki_page_is_kept_where_the_person_picks_not_under_the_page(wiki):
    hub = wiki
    rana = M(hub, "rana")
    page = _named(hub, "WikiPage", "Cleaning the treatment rooms")
    pref = f"WikiPage/{page['id']}"
    folder = _folder(hub, rana, "Infection control", a_document_space(hub))
    fref = f"DocumentFolder/{folder['id']}"
    with pytest.raises((Invalid, ValueError)):    # where it is kept is asked for
        hub.engine.start(rana, "wiki-sop-file", record=pref, inputs={"number": "SOP-040"})
    wspace = hub.records.search("WikiSpace", limit=1)[0]
    with pytest.raises((Invalid, ValueError)):    # a wiki space is no place for a controlled document
        hub.engine.start(rana, "wiki-sop-file", record=pref, inputs={"number": "SOP-040", "keep_in": f"WikiSpace/{wspace['id']}"})
    assert not any(d.get("number") == "SOP-040" for d in hub.records.search("Document", limit=None))
    run = hub.engine.start(rana, "wiki-sop-file", record=pref, inputs={"number": "SOP-040", "keep_in": fref})
    assert hub.engine.run(run["id"])["status"] == "completed"
    doc = next(d for d in hub.records.search("Document", limit=None) if d.get("number") == "SOP-040")
    assert _ref(doc["owned_by"]) == fref and _ref(doc["parent"]) == fref
    assert hub.owner_chain(doc)[0] == fref
    spaced = hub.engine.start(rana, "wiki-sop-file", record=pref, inputs={"number": "SOP-041", "keep_in": a_document_space(hub)})
    assert hub.engine.run(spaced["id"])["status"] == "completed"
    top = next(d for d in hub.records.search("Document", limit=None) if d.get("number") == "SOP-041")
    assert _ref(top["owned_by"]) == a_document_space(hub) and not top.get("parent")   # at the top of the space
    assert hub.records.read("WikiPage", page["id"])["body"] == page["body"]    # the page is not changed


def _nav(html):
    """The second navigation column of a page, as html ("" when it has none)."""
    i = html.find('<nav class="subnav"')
    return html[i:html.find("</nav>", i)] if i >= 0 else ""


def test_a_documents_navigator_lists_document_spaces_and_a_wiki_pages_lists_wiki_spaces_never_the_other_s(wiki, server):
    hub = wiki
    rana = M(hub, "rana")
    tok = token(hub, "rana")
    space = _space(hub, "Quality manual")
    sref = f"DocumentSpace/{space['id']}"
    folder = _folder(hub, rana, "Infection control", sref)
    fref = f"DocumentFolder/{folder['id']}"
    doc = make_doc(hub, rana, {"title": "Hand hygiene policy", "parent": fref})
    top = make_doc(hub, rana, {"title": "Quality policy", "owned_by": {"reference": sref}})
    other = _space(hub, "Forms")
    wiki_page = _named(hub, "WikiPage", "Clinic handbook")
    wspace = hub.records.search("WikiSpace", limit=1)[0]

    def column(path):
        code, html = call(server, "GET", path, tok)
        assert code == 200
        return _nav(html)
    for path in (f"/records/Document/{doc['id']}", f"/records/DocumentFolder/{folder['id']}", f"/records/{sref}"):
        nav = column(path)
        assert "Document spaces" in nav, path
        assert f'href="/records/{sref}"' in nav and f'href="/records/DocumentSpace/{other["id"]}"' in nav
        assert fref in nav and f"Document/{doc['id']}" in nav and f"Document/{top['id']}" in nav   # the open space's folders and documents
        assert "WikiSpace" not in nav and "WikiPage" not in nav and "Sbir" not in nav and wiki_page["title"] not in nav
        menu = nav.split('<ul class="nav-menu">', 1)[1].split("</ul>", 1)[0]   # the top menu makes a space and nothing else
        assert re.findall(r">(New [^<]+)</a>", menu) == ["New space"], menu
        mine = nav.split(f'aria-label="Add to Quality manual"', 1)[1].split("</ul>", 1)[0]   # what a space takes is its own "+"
        assert sorted(re.findall(r">(New [^<]+)</a>", mine)) == ["New controlled document", "New document folder",
                                                                 "New document package", "New template"], mine
        assert f'href="/records/Document/new?owned_by={sref}"' in mine and "pagetree" not in nav and "+ Add under" not in nav
    nav = column(f"/records/WikiPage/{wiki_page['id']}")      # and a wiki page's lists wiki spaces and pages only
    assert f"WikiSpace/{wspace['id']}" in nav and wiki_page["title"] in nav
    assert "DocumentSpace" not in nav and "DocumentFolder" not in nav and "Document/" not in nav
    assert "Quality manual" not in nav and "Infection control" not in nav and "Hand hygiene policy" not in nav
    assert "New controlled document" not in nav and "New document folder" not in nav
    assert "Document spaces" not in nav


def test_the_navigator_beside_a_record_draws_the_same_tree_as_the_outline_with_the_current_record_marked(wiki, server):
    """One tree style: the record page's column draws with the outline's classes (``ot-*``), the way down to the open
    record is open, the record is marked, titles come first with the key quiet (hover, tooltip), the state is a dot with
    its words, and the whole column reads with no script (``<details>``)."""
    hub = wiki
    rana = M(hub, "rana")
    tok = token(hub, "rana")
    sref = f"DocumentSpace/{_space(hub, 'Quality manual')['id']}"
    a = _folder(hub, rana, "Procedures", sref)
    aref = f"DocumentFolder/{a['id']}"
    b = _folder(hub, rana, "Infection control", aref, aref)
    bref = f"DocumentFolder/{b['id']}"
    other = _folder(hub, rana, "Forms", sref)
    doc = make_doc(hub, rana, {"title": "Hand hygiene policy and the long title of it that a narrow column must cut", "parent": bref})
    code, html = call(server, "GET", f"/records/Document/{doc['id']}", tok)
    assert code == 200
    nav = _nav(html)
    assert 'class="subnav"' in nav and "pagetree" not in nav and 'class="branch"' not in nav
    assert nav.count("<script") == 0 and nav.count("<details") >= 5   # a toggle for each space and folder, and the "+" menus
    # the way to the open record is open, the record is the one marked, and a folder beside the path stays folded
    for ref in (sref, aref, bref):
        assert f'<details data-id="{ref}" open>' in nav, ref
    assert f'<details data-id="DocumentFolder/{other["id"]}">' in nav
    marked = re.findall(r'<div class="ot-row on">.*?</div>', nav, re.S)
    assert len(marked) == 1 and nav.count("aria-current=page") == 1   # the record in the tree
    here = marked[0]
    assert f'href="/records/Document/{doc["id"]}"' in here and "aria-current=page" in here and "Hand hygiene policy" in here
    # a row reads as the outline's: the key first and always there, then the title, whose whole words and state are in the tooltip
    key = hub.key_shown(hub.records.read("Document", doc["id"]))
    assert f'<span class="key">{key}</span> <span class="ot-title">Hand hygiene policy' in nav and "ot-key" not in nav
    assert f'title="{key} Hand hygiene policy and the long title of it that a narrow column must cut (Draft) · ' in nav   # the key too: a narrow column leaves it out
    # a draft is the same lozenge as the outline's, with its words; no kind badge on a row of another type
    assert re.search(r'<span class="loz [a-z]+">Draft</span>', nav) and "badge" not in nav
    # a folder holds one below it, and says so on the right as the outline does
    assert '<span class="ot-n" title="1 below">1</span>' in nav
    # the same pieces as the outline: its icons and row classes, so one stylesheet draws both
    assert 'class="ot-name ot-document"' in nav and 'class="ot-name ot-folder"' in nav and 'class="ot-name ot-space"' in nav
    # folders before documents in a folder, as the outline has them
    top = make_doc(hub, rana, {"title": "Aardvark policy", "parent": aref})
    code, html = call(server, "GET", f"/records/Document/{doc['id']}", tok)
    inside = _nav(html).split(f'data-id="{aref}"', 1)[1]
    assert inside.index("Infection control") < inside.index("Aardvark policy")
    # the top "+ New" menu makes a space; each row that takes something has its own "+"; links go through record_href (the prefix)
    assert nav.count('class="menu-pop nav-new"') == 1 and f'href="/records/Document/new?owned_by={sref}"' in nav
    assert f'href="/records/DocumentFolder/new?owned_by={bref}" data-modal' in nav


def test_the_way_up_from_a_folder_at_the_top_of_its_space_reaches_the_space(wiki):
    hub = wiki
    rana = M(hub, "rana")
    space = _space(hub, "Breadcrumbs")
    sref = f"DocumentSpace/{space['id']}"
    top = _folder(hub, rana, "Top", sref)
    inner = _folder(hub, rana, "Inner", f"DocumentFolder/{top['id']}", parent=f"DocumentFolder/{top['id']}")
    up = [(r["resourceType"], r["id"]) for r in hub.ancestors(rana, f"DocumentFolder/{inner['id']}")]
    assert up == [("DocumentSpace", space["id"]), ("DocumentFolder", top["id"])]

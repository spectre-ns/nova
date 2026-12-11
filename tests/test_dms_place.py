"""One Location for a record's place (the module's document control, UI 5.6): a space, or a folder shown by its path, offering only
the places the record may go; a start that would put a package where it cannot go is refused in its dialog, before anything runs,
so no failed run is left on the template; and a retried step that works clears the Stuck banner."""
import re

import pytest

from conftest import M, snapshot_onto
from dmstree import build_dms, doc, folder, lib, proposal_template, read, ref, release, space, target, template, tree_of
from test_web import call, server, token  # noqa: F401 - server is a fixture


@pytest.fixture
def dms(hub):
    snapshot_onto(hub, "dmstree:dms", build_dms, modules=["dms"])
    return hub


def options(html: str, name: str) -> dict:
    """The choices of the form's select ``name``: {value: label}."""
    sel = html.split(f'<select name="{name}"', 1)[1].split("</select>", 1)[0]
    return {v: lbl for v, lbl in re.findall(r'<option value="([^"]+)"[^>]*>([^<]*)</option>', sel)}


def released_template(h):
    t = proposal_template(h)
    release(h, t["template"])
    return t


def test_a_documents_form_asks_one_location_and_not_in_folder_and_kept_in(dms, server):
    h = dms
    rana = token(h, "rana")
    where = space(h, "Manual")
    inner = folder(h, "rana", "Procedures", where)
    d = doc(h, "rana", "Hand washing", inner)
    code, html = call(server, "GET", f"/records/Document/{d['id']}?edit=1", rana)
    assert code == 200
    assert html.count("Location") >= 1 and "In folder" not in html and "Kept in" not in html
    assert '<select name="owned_by"' in html and '<select name="parent"' not in html
    got = options(html, "owned_by")
    assert ref(inner) in got and ref(where) in got
    assert got[ref(inner)].startswith("Manual › ")   # a folder is shown by its path


def test_moving_a_document_by_its_location_moves_its_parent_with_it(dms, server):
    h = dms
    rana = token(h, "rana")
    where = space(h, "Manual")
    one, two = folder(h, "rana", "One", where), folder(h, "rana", "Two", where)
    d = doc(h, "rana", "Hand washing", one)
    version = h.records.read("Document", d["id"])["meta"]["versionId"]
    code, _ = call(server, "POST", f"/records/Document/{d['id']}/edit", rana,
                   form={"_version": str(version), "owned_by": ref(two)})
    assert code == 303
    now = read(h, ref(d))
    assert target(now["owned_by"]) == ref(two) and target(now["parent"]) == ref(two)
    version = now["meta"]["versionId"]
    call(server, "POST", f"/records/Document/{d['id']}/edit", rana, form={"_version": str(version), "owned_by": ref(where)})
    top = read(h, ref(d))
    assert target(top["owned_by"]) == ref(where) and not top.get("parent")   # at the top of the space: no folder


def test_the_location_leaves_out_the_record_itself_what_is_inside_it_and_a_released_templates_folders(dms, server):
    h = dms
    rana = token(h, "rana")
    t = released_template(h)
    where = space(h, "Work")
    top = folder(h, "rana", "Top", where)
    inside = folder(h, "rana", "Inside", top)
    side = folder(h, "rana", "Side", where)
    code, html = call(server, "GET", f"/records/DocumentFolder/{top['id']}?edit=1", rana)
    assert code == 200
    got = options(html, "owned_by")
    assert ref(top) not in got and ref(inside) not in got      # not itself, nor inside itself
    assert ref(side) in got and ref(where) in got
    # a document in the work space: a released template's folders are not places it may go (they are locked)
    d = doc(h, "rana", "A document", side)
    code, html = call(server, "GET", f"/records/Document/{d['id']}?edit=1", rana)
    got = options(html, "owned_by")
    assert t["vol1"] not in got and t["deep"] not in got and t["template"] not in got
    # a new document, from nowhere in particular: every place that takes it, still none of the locked ones
    code, html = call(server, "GET", "/records/Document/new", rana)
    got = options(html, "owned_by")
    assert ref(side) in got and ref(where) in got
    assert t["vol1"] not in got and t["vol2"] not in got and t["template"] not in got and t["where"] in got


def test_a_new_document_made_from_a_folders_plus_starts_in_that_folder(dms, server):
    h = dms
    rana = token(h, "rana")
    where = space(h, "Manual")
    inner = folder(h, "rana", "Procedures", where)
    other = folder(h, "rana", "Elsewhere", where)
    code, html = call(server, "GET", f"/records/Document/new?owned_by={ref(inner)}", rana)
    assert code == 200
    got = options(html, "owned_by")
    assert ref(inner) in got and ref(other) not in got and ref(where) not in got      # that folder, and what is inside it
    assert re.search(rf'<option value="{re.escape(ref(inner))}" selected', html)
    assert '<select name="parent"' not in html


def test_use_this_template_offers_only_places_the_package_may_go(dms, server):
    h = dms
    sam = token(h, "sam")
    t = released_template(h)
    work = space(h, "Work")
    mine = folder(h, "sam", "Mine", work)
    code, html = call(server, "GET", f"/start/dms-use-template?record={t['template']}", sam)
    assert code == 200
    assert ">Location" in html or "Location<" in html or "Location " in html
    got = options(html, "where")
    assert ref(mine) in got and ref(work) in got
    assert t["vol1"] not in got and t["vol2"] not in got and t["deep"] not in got   # the template's own folders are locked
    assert t["template"] not in got                                                 # nor the source itself


def test_use_this_template_into_a_locked_folder_is_refused_in_the_dialog_and_makes_no_run(dms, server):
    h = dms
    sam = token(h, "sam")
    t = released_template(h)
    other = released_template(h)   # another released template: its folders are locked, and none of this one's own
    runs = len(h.engine.runs(record=t["template"], limit=100))
    packages = len(h.records.search("DocumentPackage", limit=None))
    code, html = call(server, "POST", "/start", sam, form={
        "_workflow": "dms-use-template", "_record": t["template"], "_fixed": "1",
        "where": other["vol1"], "title": "Into a locked folder", "keeper": "sam"})
    assert code == 422 and 'role="alert"' in html
    assert "Locked: part of released template" in html and "Pick another location" in html
    assert 'value="Into a locked folder"' in html                      # what was typed is kept
    assert len(h.engine.runs(record=t["template"], limit=100)) == runs   # no run, so nothing Stuck on the template
    assert len(h.records.search("DocumentPackage", limit=None)) == packages
    # nor its own folders
    code, html = call(server, "POST", "/start", sam, form={
        "_workflow": "dms-use-template", "_record": t["template"], "_fixed": "1",
        "where": t["vol1"], "title": "Inside itself", "keeper": "sam"})
    assert code == 422 and "cannot be kept in" in html and "inside it" in html
    # a place it may go still works
    work = space(h, "Work")
    code, _ = call(server, "POST", "/start", sam, form={
        "_workflow": "dms-use-template", "_record": t["template"], "_fixed": "1",
        "where": ref(work), "title": "Into a space", "keeper": "sam"})
    assert code == 303


def test_a_template_made_from_a_folder_is_refused_a_locked_place_in_words(dms):
    from nova.hub import Invalid
    h = dms
    t = released_template(h)
    src = folder(h, "rana", "Past proposal", space(h, "Past"))
    made = len(h.records.search("Template", limit=None))
    with pytest.raises(Invalid) as e:
        h.engine.start(M(h, "rana"), "dms-folder-to-template", record=ref(src),
                       inputs={"where": t["vol1"], "title": "Into a locked folder"})
    assert "Locked: part of released template" in " ".join(e.value.problems)
    assert len(h.records.search("Template", limit=None)) == made   # none made


def test_a_retried_step_that_works_clears_the_stuck_banner(dms, server, monkeypatch):
    h = dms
    t = released_template(h)
    work = space(h, "Work")
    real = lib(h).copy_tree
    calls = []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the store was busy")
        return real(*args, **kwargs)
    monkeypatch.setattr(lib(h), "copy_tree", flaky)
    run = h.engine.start(M(h, "sam"), "dms-use-template", record=t["template"],
                         inputs={"where": ref(work), "title": "Flaky", "keeper": "sam"})
    owner = next(m["id"] for m in h.members("person") if h.is_policy_owner(h.member(m["id"])))
    page = call(server, "GET", f"/records/{t['template']}", token(h, owner))[1]
    assert "Stuck:" in page and "Try it again" in page
    h.engine.retry(h.member(owner), run["id"], "make", "it was the store")
    assert h.engine.run(run["id"])["status"] == "completed"
    page = call(server, "GET", f"/records/{t['template']}", token(h, owner))[1]
    assert "Stuck:" not in page


def test_use_this_template_lands_on_the_new_package_and_asks_little(dms, server):
    from nova.web.server import App
    from dmstree import output_of
    h = dms
    t = released_template(h)
    work = space(h, "Work")
    sam = M(h, "sam")
    html = call(server, "GET", f"/start/dms-use-template?record={t['template']}", token(h, "sam"))[1]
    form = html.split('<form method="post" action="/start"', 1)[1]
    assert 'name="title"' in form and 'value="Proposal pack"' in form            # named for the template, to change
    assert re.search(r'<select name="keeper"[^>]*>', form) and "required" not in re.search(r'<select name="keeper"[^>]*>', form).group(0)
    # started with only the place and the name: the package is held by whoever started it, and they land on it
    run = h.engine.start(sam, "dms-use-template", record=t["template"], inputs={"where": ref(work), "title": "Mine"})
    package = output_of(h, run)["package"]
    assert read(h, package)["keeper"] == "sam"
    app = App(h, dev=False)
    wf = h.workflow("dms-use-template")[0]
    assert app._opened_href(sam, wf, run) == app.record_href(package)
    assert app._opened_href(sam, wf, run) != app.record_href(t["template"])

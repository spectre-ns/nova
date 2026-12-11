"""dms 28: a document being revised is the revision in force to everyone who reads it (core 1.x ``in_use``). Its page, its
status in the Documents board's counts, its file for readers and its dates are those of the released revision; the draft
is beside it, named "Revision 1 (draft, not in force)", with its own file for the people who write it. Revise clears the
draft's dates and its release sets them again. Everything is invented and built in code (tests/dmstree.py)."""
import re

import pytest

from conftest import M, snapshot_onto
from dmstree import build_dms, decide, doc, pdf, read, ref, space
from test_web import call, server, token  # noqa: F401 - server is a fixture


@pytest.fixture
def dms(hub):
    snapshot_onto(hub, "dmstree:dms", build_dms, modules=["dms"])
    return hub


def _counts(h, who: str) -> dict:
    from nova import views as viewmod
    board = next(w for w in viewmod.compute(h, M(h, who), h.view("dms-documents")) if w["kind"] == "board")
    return dict(board["counts"])


def _released_then_revised(h, title: str = "Sharps"):
    """Sharps, released with its first file, then revised: a draft with a file of its own. Returns (ref, the two blobs)."""
    sam, amara = M(h, "sam"), M(h, "dr-amara")
    d = ref(doc(h, "sam", title, space(h, "Policies"), ("Sharps.pdf", pdf("sharps one")), keeper="sam"))
    first = read(h, d)["file"]["blob"]
    h.update_record(sam, d, {"status": "review"})
    decide(h, d, "approve", "dr-amara", workflow="dms-document")
    assert read(h, d)["status"] == "released" and read(h, d)["effective"] and read(h, d)["review_by"]
    h.update_record(sam, d, {"status": "draft"})   # Revise
    draft = h.add_file(sam, "Document", pdf("sharps two"), "Sharps v2.pdf", "application/pdf")
    h.update_record(sam, d, {"file": draft, "change_summary": "Gloves are now required"})
    return d, first, draft["blob"]


def test_revising_a_released_document_clears_the_draft_s_dates_and_its_release_sets_them_again(dms):
    h = dms
    d, _first, _draft = _released_then_revised(h)
    rec = read(h, d)
    assert rec["status"] == "draft" and rec["revision"] == 1
    assert not rec.get("effective") and not rec.get("review_by")        # the draft has none
    used = h.in_use_version(M(h, "dr-liam"), d)["data"]
    assert used["revision"] == 0 and used["effective"] and used["review_by"]   # the one in force keeps its own
    h.update_record(M(h, "sam"), d, {"status": "review"})
    decide(h, d, "approve", "dr-amara", workflow="dms-document")
    rec = read(h, d)
    assert rec["status"] == "released" and rec["effective"] and rec["review_by"]   # set again by its release


def test_a_document_being_revised_is_counted_as_released_in_the_documents_view(dms):
    h = dms
    sam, amara = M(h, "sam"), M(h, "dr-amara")
    before = _counts(h, "dr-liam")
    d = ref(doc(h, "sam", "Sharps", space(h, "Policies"), ("Sharps.pdf", pdf("sharps")), keeper="sam"))
    h.update_record(sam, d, {"status": "review"})
    decide(h, d, "approve", "dr-amara", workflow="dms-document")
    released = _counts(h, "dr-liam")
    assert released.get("released", 0) == before.get("released", 0) + 1
    h.update_record(sam, d, {"status": "draft"})   # Revise
    assert read(h, d)["status"] == "draft"
    for who in ("dr-liam", "sam", "dr-amara"):
        assert _counts(h, who) == released          # still Released for everyone, and no draft is counted
    h.update_record(sam, d, {"status": "review"})   # the draft in review is not in force either
    assert _counts(h, "dr-liam") == released


def test_the_page_of_a_document_being_revised_shows_the_revision_in_force_with_the_draft_beside_it(dms, server):
    h = dms
    d, first, draft = _released_then_revised(h)
    code, page = call(server, "GET", f"/records/{d}", token(h, "dr-liam"))
    assert code == 200
    strip = page.split('class="wf-strip"', 1)[1].split("</section>", 1)[0]
    assert "Released" in strip.split('class="wfs-also', 1)[1] and "Revision 1 (draft, not in force)" in strip   # its face, and the draft named beside it
    assert "In force:" in strip and 'class="loz' not in page.split('<div class="pagehead">', 1)[1].split('id="content"', 1)[0].split('class="wf-strip"', 1)[0]
    assert "Revision 1 (draft, not in force)" in page
    assert "Draft" not in re.search(r'<table class=.kv.>.*?</table>', page, re.S).group(0)
    assert re.search(r"Effective from</th><td[^>]*>\d{4}-\d\d-\d\d", page)           # the date of the revision in force
    assert "Review by" in page
    assert f"/files/{first}" in page and f"/files/{draft}" not in page              # a reader is shown the released file
    assert "Gloves are now required" in page                                          # what the draft changes
    code, page = call(server, "GET", f"/records/{d}", token(h, "sam"))
    assert f"/files/{first}" in page and f"/files/{draft}" in page                    # who writes it has the draft's file too
    assert "Revision 1 (draft, not in force)" in page


def test_a_reader_is_given_the_released_file_of_a_document_being_revised_and_not_the_draft_s(dms, server):
    h = dms
    d, first, draft = _released_then_revised(h)
    code, got = call(server, "GET", f"/records/{d}/files/{first}", token(h, "dr-liam"))
    assert code == 200 and "sharps one" in got
    code, _ = call(server, "GET", f"/records/{d}/files/{draft}", token(h, "dr-liam"))
    assert code == 404                                                                # no such file, for a reader
    code, got = call(server, "GET", f"/records/{d}/files/{draft}", token(h, "sam"))
    assert code == 200 and "sharps two" in got                                        # who writes it works on it
    h.update_record(M(h, "sam"), d, {"status": "review"})
    decide(h, d, "approve", "dr-amara", workflow="dms-document")
    code, got = call(server, "GET", f"/records/{d}/files/{draft}", token(h, "dr-liam"))
    assert code == 200 and "sharps two" in got                                        # released: now the one in force


# ----------------------------------------------------------------------------- the draft is not a reader's, in the office suite too
def test_a_reader_cannot_open_the_draft_of_a_document_being_revised_in_the_office_suite(dms):
    from nova.hub import Denied, NotFound
    from nova.integrations.wopi import Wopi
    h = dms
    d, first, draft = _released_then_revised(h)
    w = Wopi(h, None)
    liam, sam = M(h, "dr-liam"), M(h, "sam")
    with pytest.raises(NotFound):                                    # the draft's file, by its blob, as a download refuses it
        w.open(liam, d, "file", draft)
    released = w.open(liam, d, "file", first)                        # the released file opens to read
    assert released["base"] == first
    mine = w.open(sam, d, "file", draft)                             # who writes it works on the draft's
    token, _ = w.issue(sam, mine["_id"], write=False, origin="")
    claims = w.verify(token, mine["_id"])
    assert w.check_file_info(sam, claims, mine)["Version"] == draft
    with pytest.raises(Denied, match="draft of a document being revised"):    # a session the author has open is not theirs
        w.check_file_info(liam, claims, mine)
    with pytest.raises(Denied, match="draft of a document being revised"):
        w.get_file(liam, mine)
    w.db.set(released["_id"], {"working": draft})                   # an autosave in the released file's session: a draft too
    with pytest.raises(Denied):
        w.get_file(liam, w.db.get(released["_id"]))
    assert w.get_file(sam, mine)[0] == 200
    h.update_record(sam, d, {"status": "review"})
    decide(h, d, "approve", "dr-amara", workflow="dms-document")     # released: the draft is the one in force now
    assert w.open(liam, d, "file", draft)["base"] == draft


# ----------------------------------------------------------------------------- what the draft changes
def test_the_draft_card_lists_what_it_changes_for_who_writes_it_and_who_has_work_on_it_not_for_a_reader(dms, server):
    h = dms
    d, first, draft = _released_then_revised(h)
    sam = M(h, "sam")
    h.update_record(sam, d, {"title": "Sharps and gloves"})
    h.update_record(sam, d, {"status": "review"})                    # in review: the approval is dr-amara's to do
    changed = r"Was</span>\s*Sharps\b.*?Now</span>\s*Sharps and gloves"
    for who in ("sam", "dr-amara"):
        code, page = call(server, "GET", f"/records/{d}", token(h, who))
        card = re.search(r'<section class="card draft-beside".*?</section>', page, re.S).group(0)
        assert re.search(changed, card, re.S), who                   # the old value, then the new one
        assert "Gloves are now required" in card                     # and the summary, as before
    code, page = call(server, "GET", f"/records/{d}", token(h, "dr-liam"))
    card = re.search(r'<section class="card draft-beside".*?</section>', page, re.S).group(0)
    assert "Sharps and gloves" not in card and "Was</span>" not in card   # a reader sees the revision in force only


# ----------------------------------------------------------------------------- one question for a whole list
def test_a_list_asks_for_the_revisions_in_force_with_one_query_not_one_for_each_row(dms, monkeypatch):
    from nova import store
    h = dms
    docs = [_released_then_revised(h, f"Policy {n}")[0] for n in range(3)]
    rows = [read(h, d) for d in docs]
    asked = []
    real = store.Collection.find
    monkeypatch.setattr(store.Collection, "find", lambda self, *a, **k: (asked.append(self.name), real(self, *a, **k))[1])
    held = h.in_force_states(rows)
    assert held == {d: "released" for d in docs}
    assert asked.count("record_versions") == 1


# ----------------------------------------------------------------------------- a list says where it is in force
def test_lists_tables_and_filters_say_a_document_being_revised_is_released(dms, server):
    from nova import views as viewmod
    from nova.web.server import App
    h = dms
    d, _first, _draft = _released_then_revised(h)
    assert read(h, d)["status"] == "draft"
    code, page = call(server, "GET", "/records/Document?as=list", token(h, "dr-liam"))
    row = next(r for r in page.split('<div class="tablewrap">')[1].split("<tr>") if "Sharps" in r)
    assert "Released" in row and "Draft" not in row                    # the status column
    for want, shown in (("released", True), ("draft", False)):
        code, page = call(server, "GET", f"/records/Document?as=list&f.status={want}", token(h, "dr-liam"))
        listed = "Sharps" in (page.split('<div class="tablewrap">') + [""])[1]
        assert code == 200 and listed is shown, want                   # the status filter
    me = M(h, "dr-liam")
    for kind in ("table", "tree"):
        one, wrong = viewmod.widget({"kind": kind, "type": "Document", "columns": ["status"]}, 0)
        assert not wrong, wrong
        got = viewmod.compute(h, me, viewmod.View(id="t", title="T", widgets=[one]))[0]
        mine = next(r for r in got["rows"] if r["id"] == d.split("/", 1)[1])
        assert got["value"](mine, "status") == "Released"
        html = App(h, dev=False).view_widget({"me": me, "query": {}, "path": "/views/t"}, me, got)
        assert "Released" in html and "Draft" not in html


def test_the_status_of_a_document_being_written_for_the_first_time_is_its_own(dms, server):
    h = dms
    ref_ = ref(doc(h, "sam", "Visitors", space(h, "Policies"), ("Visitors.pdf", pdf("visitors")), keeper="sam"))
    code, page = call(server, "GET", "/records/Document?as=list", token(h, "dr-liam"))
    row = next(r for r in page.split('<div class="tablewrap">')[1].split("<tr>") if "Visitors" in r)
    assert "Draft" in row and "Released" not in row
    code, page = call(server, "GET", "/records/Document?as=list&f.status=draft", token(h, "dr-liam"))
    assert "Visitors" in page
    assert ref_.startswith("Document/")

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


def _released_then_revised(h):
    """Sharps, released with its first file, then revised: a draft with a file of its own. Returns (ref, the two blobs)."""
    sam, amara = M(h, "sam"), M(h, "dr-amara")
    d = ref(doc(h, "sam", "Sharps", space(h, "Policies"), ("Sharps.pdf", pdf("sharps one")), keeper="sam"))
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

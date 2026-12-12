"""A long package filled a chunk at a time (dms 53): ``next_to_fill`` (the next draft document's first fields that are empty or
still show the template's guidance, with the words around each), ``package_digest`` (what the package holds so far), ``mark`` as a
set of tags, the provider ``dms-next-to-fill``, ``next`` in ``dms.package-fields``, and ``fields`` on ``dms.make-package``. Every
file is a few invented bytes built in code."""
import pytest

from conftest import M
from dmstree import doc, package, read, ref, space
from test_dms_make_package import make, work  # noqa: F401 - work is a fixture
from test_dms_required_fields import MARK, dlib, dms, docs_of, file_of, fill, made  # noqa: F401 - dms is a fixture
from test_dms_templates import docx, document_xml, para, sdt


def pf(h):
    return dlib(h).package_fields


def run_on(pkg: str) -> dict:
    return {"id": "run-chunk", "workflow_id": "an-edge", "version": 1, "title": "An edge", "record": pkg, "started_by": "sam"}


def states(h, r: str) -> dict:
    return {f["key"]: f["state"] for f in pf(h).document_fields(h, read(h, r))}


def fillm(h, pkg: str, values: dict, mark):
    """Fill the package as the lib does, ``mark`` being a set of tags (the action's own ``mark`` is a boolean)."""
    run = run_on(pkg)
    return pf(h).fill_package(h, h.engine.automation_actor(run), pkg, values, mark=mark, run_id=run["id"], said="Filled by a model")


def long_package(h, n: int = 40, extra: bool = True) -> tuple[str, str]:
    """A package "Long pack" holding "Long form" (``n`` Word fields f01..., each after a question) and, with ``extra``, a short
    "Short form" of two: ``(package ref, the long form's ref)``."""
    pkg = package(h, "Long pack", space(h, "Work"))
    rows = []
    for i in range(1, n + 1):
        rows += [para(f"Question {i:02d}"), para(sdt(i, f"f{i:02d}", f"Field {i:02d}"))]
    long = doc(h, "sam", "Long form", pkg, ("Long.docx", docx(*rows)))
    if extra:
        doc(h, "sam", "Short form", pkg, ("Short.docx", docx(para("Name: ", sdt(1, "name", "Name")), para("Role: ", sdt(2, "role", "Role")))))
    return ref(pkg), ref(long)


def test_the_first_draft_document_with_a_field_left_gives_its_fields_with_the_words_around_each_and_the_counts_of_the_package(dms):
    h = dms
    pkg = made(h)
    cover, costs = docs_of(h, pkg)["Cover letter"][0], docs_of(h, pkg)["Costs"][0]
    order = [r for r, _ in pf(h).package_documents(h, pkg)]
    first, second = (cover, costs) if order.index(cover) < order.index(costs) else (costs, cover)
    got = pf(h).next_to_fill(h, pkg)
    assert got["document"] == first and got["key"] == h.key_of(first) and got["left"] == 6 and got["documents_left"] == 2
    words = {"Cover letter": {"client": "Client:", "theme": "Theme:", "lead": "Lead:"},
             "Costs": {"client": "Client", "rate": "Rate", "start": "Start"}}[got["title"]]
    assert [(f["key"], f["context"]) for f in got["fields"]] == list(words.items())
    assert {f["state"] for f in got["fields"]} == ({"guidance"} if got["title"] == "Cover letter" else {"empty"})
    assert got["fields"][0]["title"] == "Client"
    # the document is filled: the next one comes, and its numbers fall
    fill(h, pkg, {"client": "Acme (invented)", "theme": "Moving the depot", "lead": "Sam"})
    got = pf(h).next_to_fill(h, pkg)
    assert got["document"] == costs and got["left"] == 2 and got["documents_left"] == 1
    assert [f["key"] for f in got["fields"]] == ["rate", "start"] and got["fields"][0]["context"] == "Rate"
    fill(h, pkg, {"rate": 120, "start": "2027-01-04"})
    assert pf(h).next_to_fill(h, pkg) is None


def test_a_chunk_is_at_most_limit_fields_and_max_chars_of_titles_and_context_and_never_empty(dms):
    h = dms
    pkg, long = long_package(h)
    got = pf(h).next_to_fill(h, pkg)
    assert got["document"] == long and len(got["fields"]) == 30 and got["fields"][-1]["key"] == "f30"
    assert got["left"] == 42 and got["documents_left"] == 2                                # the whole package, not the chunk
    assert [f["key"] for f in pf(h).next_to_fill(h, pkg, limit=5)["fields"]] == ["f01", "f02", "f03", "f04", "f05"]
    each = len("Field 01") + len("Question 01")                                          # a field's title and context
    assert len(pf(h).next_to_fill(h, pkg, max_chars=3 * each)["fields"]) == 3
    assert len(pf(h).next_to_fill(h, pkg, max_chars=3 * each - 1)["fields"]) == 2
    assert [f["key"] for f in pf(h).next_to_fill(h, pkg, max_chars=1)["fields"]] == ["f01"]   # one is always given


def test_a_marked_field_is_passed_over_a_document_with_only_marked_fields_is_skipped_and_a_document_not_in_draft_does_not_count(dms):
    h = dms
    pkg, long = long_package(h)
    fillm(h, pkg, {"f02": "Two"}, {"f01", "f03"})
    got = pf(h).next_to_fill(h, pkg, limit=3)
    assert [f["key"] for f in got["fields"]] == ["f04", "f05", "f06"] and got["left"] == 42 - 3
    rows = {f["key"]: f["state"] for f in pf(h).file_fields(file_of(h, long), "docx")}
    assert (rows["f01"], rows["f02"], rows["f03"], rows["f04"]) == ("marked", "filled", "marked", "guidance")
    fill(h, pkg, {}, mark=True)                                                          # every field of the package marked
    assert pf(h).next_to_fill(h, pkg) is None
    pkg, long = long_package(h, n=2)
    short = next(r for r, d in pf(h).package_documents(h, pkg) if d["title"] == "Short form")
    h.records.update("Document", long.split("/", 1)[1], {**read(h, long), "status": "released"})
    got = pf(h).next_to_fill(h, pkg)
    assert got["document"] == short and got["left"] == 2 and got["documents_left"] == 1   # the released one is not a draft


def test_the_digest_lists_the_values_filled_so_far_by_document_leaves_out_the_rest_and_is_cut_at_its_cap(dms):
    h = dms
    pkg = made(h, values={"client": "Acme (invented)"})
    fillm(h, pkg, {"rate": 120}, {"start"})
    cover, costs = docs_of(h, pkg)["Cover letter"][0], docs_of(h, pkg)["Costs"][0]
    text = pf(h).package_digest(h, pkg)
    heads = [l for l in text.splitlines() if l.startswith("## ")]
    assert set(heads) == {f"## {h.key_of(cover)} Cover letter", f"## {h.key_of(costs)} Costs"}
    cover_part = text.split(f"## {h.key_of(cover)} Cover letter")[1].split("## ")[0]
    costs_part = text.split(f"## {h.key_of(costs)} Costs")[1].split("## ")[0]
    assert cover_part.strip() == "client: Acme (invented)"                               # guidance, empty and marked are left out
    assert set(costs_part.strip().splitlines()) == {"client: Acme (invented)", "rate: 120"}
    assert MARK not in text and "theme" not in text and "start" not in text
    short = pf(h).package_digest(h, pkg, cap=len(heads[0]) + 30)
    assert 0 < len(short) <= len(heads[0]) + 30 and text.startswith(short) and short != text
    assert pf(h).package_digest(h, pkg, cap=5) == text[:5]                               # one line longer than the cap is cut
    empty, _ = long_package(h, n=2)
    assert pf(h).package_digest(h, empty) == ""


def test_a_long_value_is_cut_in_the_digest(dms):
    h = dms
    pkg, _ = long_package(h, n=2, extra=False)
    fill(h, pkg, {"f01": "word " * 200})
    (line,) = [l for l in pf(h).package_digest(h, pkg).splitlines() if l.startswith("f01: ")]
    assert len(line) < 320 and line.endswith("…")


def test_mark_as_a_set_marks_only_the_named_tags_that_are_still_unfilled_in_word_and_in_the_workbook(dms):
    h = dms
    pkg = made(h)
    cover, costs = docs_of(h, pkg)["Cover letter"][0], docs_of(h, pkg)["Costs"][0]
    # the workbook's name may be given with its fill_: only that one is marked
    out = fillm(h, pkg, {}, ["fill_rate"])
    assert out["marked"] == 1 and states(h, costs) == {"client": "empty", "rate": "marked", "start": "empty"}
    assert set(states(h, cover).values()) == {"guidance"}
    # a tag that is named and given a value is filled, not marked; one named and left unfilled is marked; one nobody has is ignored
    out = fillm(h, pkg, {"client": "Acme (invented)"}, {"client", "lead", "start", "nobody"})
    assert out["filled"] == 2 and out["marked"] == 2
    assert states(h, cover) == {"client": "filled", "theme": "guidance", "lead": "marked"}
    assert states(h, costs) == {"client": "filled", "rate": "marked", "start": "marked"}
    xml = document_xml(file_of(h, cover))
    assert MARK in xml and xml.count(MARK) == 1                                          # one mark in the cover letter: the lead's
    # no tags marks nothing; True marks every field left
    assert fillm(h, pkg, {}, set())["marked"] == 0
    assert fill(h, pkg, {}, mark=True)["marked"] == 1 and states(h, cover)["theme"] == "marked"


def test_fill_file_takes_a_bool_or_a_set_of_tags_for_word_and_workbook(dms):
    h = dms
    from test_dms_required_fields import NAMES, book
    word = docx(para("A: ", sdt(1, "a", "A")), para("B: ", sdt(2, "b", "B")))
    sheet = book(NAMES)
    fill_file = pf(h).fill_file
    for data, ext, tags in ((word, "docx", ("a", "b")), (sheet, "xlsx", ("client", "rate", "start"))):
        _, filled, marked = fill_file(data, ext, {}, mark={tags[1]})
        assert (filled, marked) == ([], [tags[1]])
        assert fill_file(data, ext, {}, mark=False)[2] == [] and fill_file(data, ext, {}, mark=frozenset())[2] == []
        assert fill_file(data, ext, {}, mark=True)[2] == list(tags)
        _, filled, marked = fill_file(data, ext, {tags[0]: "x" if ext == "docx" else "Acme"}, mark={tags[0], tags[1]})
        assert (filled, marked) == ([tags[0]], [tags[1]])


def test_the_provider_gives_the_form_the_tags_the_digest_and_what_is_left_and_says_so_when_every_field_is_filled(dms):
    h = dms
    pkg = made(h, values={"client": "Acme (invented)"})
    provide = h.pack.providers["dms-next-to-fill"]
    got = provide(h.engine, run_on(pkg), None, M(h, "sam"))
    assert set(got) == {"found", "package", "document", "document_key", "form", "tags", "digest", "left"}
    assert got["found"] is True and got["package"] == h.key_of(pkg) and got["left"] == 4
    assert got["document"] == pf(h).next_to_fill(h, pkg)["document"] and got["document_key"] == h.key_of(got["document"])
    title = read(h, got["document"])["title"]
    head, *lines = got["form"].splitlines()
    assert head.startswith(f"Document {got['document_key']} {title}")
    assert len(lines) == len(got["tags"]) and all(l.startswith("- ") for l in lines)
    if title == "Cover letter":
        assert got["tags"] == ["theme", "lead"]
        assert lines == ['- theme: Theme (shows the template\'s guidance) — near: "Theme:"',
                         '- lead: Lead (shows the template\'s guidance) — near: "Lead:"']
    else:
        assert lines == ['- rate: Rate (empty) — near: "Rate"', '- start: Start (empty) — near: "Start"']
    assert "client: Acme (invented)" in got["digest"]
    fill(h, pkg, {"theme": "Moving the depot", "lead": "Sam", "rate": 120, "start": "2027-01-04"})
    done = provide(h.engine, run_on(pkg), None, M(h, "sam"))
    assert done["found"] is False and done["tags"] == [] and done["document"] == "" and done["left"] == 0
    assert "filled" in done["form"] and h.key_of(pkg) in done["form"]
    other = provide(h.engine, run_on(docs_of(h, pkg)["Cover letter"][0]), None, M(h, "sam"))   # a document is not a package
    assert other["found"] is False and "not a document package" in other["form"]


def test_package_fields_says_next_while_a_chunk_is_left_and_still_lists_the_documents(dms):
    h = dms
    pkg = made(h)
    action = h.pack.actions["dms.package-fields"]
    out = action(h.engine, run_on(pkg), None, {}, M(h, "sam"))
    assert out["next"] is True and sum(len(d["fields"]) for d in out["documents"]) == 6 and out["package"] == pkg
    fill(h, pkg, {"client": "A", "theme": "B", "lead": "C", "rate": 1, "start": "2027-01-04"})
    out = action(h.engine, run_on(pkg), None, {}, M(h, "sam"))
    assert out["next"] is False and out["documents"] == [] and "is filled" in out["summary"]
    pkg, _ = long_package(h, n=2, extra=False)
    fill(h, pkg, {}, mark=True)                                                          # all marked: listed, but nothing to fill next
    out = action(h.engine, run_on(pkg), None, {}, M(h, "sam"))
    assert out["next"] is False and sum(len(d["fields"]) for d in out["documents"]) == 2


# --------------------------------------------------------------------------------------------------- dms.make-package: fields
def test_make_package_fields_are_written_when_the_package_is_made_and_may_name_the_record(work):
    h, _, _, rec = work
    from test_dms_make_package import PARAMS
    out = make(h, rec, {**PARAMS, "fields": {"approver": "{{record.keeper}}"}})
    assert out["made"] is True, out["summary"]
    assert read(h, out["package"])["approver"] == "rana"                                  # {{record.keeper}}, written as it was made
    out = make(h, rec, {**PARAMS, "title": "Second", "fields": '{"approver": "sam", "withdrawn_because": "Kept for the record"}'})   # JSON text, as an overlay passes it
    assert out["made"] is True, out["summary"]
    assert read(h, out["package"])["approver"] == "sam" and read(h, out["package"])["withdrawn_because"] == "Kept for the record"
    out = make(h, rec, {**PARAMS, "title": "Third", "fields": {"approver": ""}})        # a blank value is no value
    assert out["made"] is True and not read(h, out["package"]).get("approver")


def test_make_package_refuses_a_field_the_kind_has_not_and_one_that_making_sets_and_the_type_checks_the_values(work):
    h, _, _, rec = work
    from test_dms_make_package import PARAMS
    out = make(h, rec, {**PARAMS, "fields": {"colour": "red"}})
    assert out["made"] is False and out["package"] is None
    said = read(h, ref(rec))["change_summary"]
    assert said == "No document package was made: DocumentPackage has no field called colour, so fields cannot give it a value."
    out = make(h, rec, {**PARAMS, "fields": {"title": "Another"}})
    assert out["made"] is False and "fields may not give title" in out["summary"]
    out = make(h, rec, {**PARAMS, "fields": "not json"})
    assert out["made"] is False and "fields is a JSON object" in out["summary"]
    out = make(h, rec, {**PARAMS, "fields": {"approver": "nobody-at-all"}})              # the type says what a value may be
    assert out["made"] is False and "there is no member 'nobody-at-all'" in out["summary"]
    assert not h.records.search("DocumentPackage", limit=None)                            # nothing was made halfway

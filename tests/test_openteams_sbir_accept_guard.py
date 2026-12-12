"""The batch's accept, before the lead's decision is taken (the walk-fix lane W3): a missing template is said in the dialog."""

from test_openteams_sbir import (  # noqa: F401  (fixtures and helpers shared with the batch tests)
    accept, assign_topics, firm, kept, read, refused, released_submission_template, web,
)


def test_accepting_with_no_released_template_is_refused_in_words_before_anything_is_made(firm):
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    said = " ".join(refused(lambda: accept(firm, ref)))
    assert "Not accepted, the batch is still open." in said
    assert "“SBIR submission template”" in said and "there is no template called" in said and "release" in said
    assert read(firm, ref)["status"] != "released" and not firm.records.search("SbirPackage", limit=None)


def test_accepting_with_a_template_that_is_not_released_yet_says_so(firm):
    from dmstree import doc, ref as ref_of_record, template
    from test_openteams_sbir import ref_of, space_page
    t = template(firm, "priya", "SBIR submission template", ref_of("DocumentSpace", space_page(firm, "SBIR Documents")))
    doc(firm, "priya", "Technical volume", t, body="Technical objectives.")
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    said = " ".join(refused(lambda: accept(firm, ref)))
    assert "Not accepted, the batch is still open." in said and "has no released revision yet" in said


def test_accepting_with_a_released_template_goes_through(firm):
    released_submission_template(firm)
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    assert len(firm.records.search("SbirPackage", limit=None)) == 1

"""Making a record takes one path (UI 5.7): a type a workflow makes (the SBIR batch and proposal, ``made_by``) is started only by that
workflow, so Start and a folder's "+" never offer it bare; Start lists only what can be started from there, with whole descriptions,
and is hidden when there is nothing; and the quality manual is never offered an SBIR batch. Built on the OpenTeams overlay."""
import re

import pytest

from conftest import M
from nova import schema
from nova.hub import Denied
from nova.web.outline import adder
from nova.web.server import App
from test_openteams_sbir import firm, opened, web  # noqa: F401 - fixtures and a helper
from test_web import call, token


def test_the_sbir_types_name_the_workflow_that_makes_them(firm):
    assert firm.record_type("SbirBatch").made_by["workflow"] == "openteams-sbir-monthly"
    assert firm.record_type("SbirProposal").made_by["workflow"] == "openteams-sbir-batch"
    assert schema.made_only_by_workflow(firm.record_type("SbirBatch")) == firm.record_type("SbirBatch").made_by["says"]
    assert firm.workflow("openteams-sbir-monthly") and firm.workflow("openteams-sbir-batch")   # each names a workflow that is there
    assert firm.record_type("Document").made_by is None                                         # a document is made by hand


def test_a_made_by_that_is_not_a_workflow_and_some_words_is_refused():
    base = {"id": "Handout", "label": "Handout", "data_class": "documents", "field": [{"name": "note"}]}
    import json
    ok = schema.parse(json.dumps({**base, "made_by": {"workflow": "intake", "says": "the intake workflow makes one"}}))
    assert ok.made_by == {"workflow": "intake", "says": "the intake workflow makes one"}
    for bad in ("intake", {"workflow": "intake"}, {"says": "words"}, {"workflow": "", "says": "words"},
                {"workflow": "intake", "says": "words", "when": "never"}):
        with pytest.raises(schema.DefinitionError) as e:
            schema.parse(json.dumps({**base, "made_by": bad}))
        assert "made_by" in e.value.problems[0]


def test_start_offers_no_bare_sbir_batch_or_proposal_and_nothing_made_by_hand_is_lost(firm, web):
    tok = token(firm, "priya")
    code, page = call(web, "GET", "/start", tok)
    assert code == 200
    assert "/records/SbirBatch/new" not in page and "/records/SbirProposal/new" not in page
    assert "/records/Document/new?from=start" in page and "/records/DocumentSpace/new?from=start" in page
    priya = firm.member("priya")
    assert not firm.may_create(priya, "SbirBatch") and not firm.may_create(priya, "SbirProposal")
    assert firm.may_create(priya, "Document")
    # the form of one says who makes it, instead of an empty form
    code, page = call(web, "GET", "/records/SbirBatch/new", tok)
    assert code == 403 and "made by a workflow" in page and "Check for new topics" in page
    # and nobody makes one by hand any other way
    space = firm.records.search("DocumentSpace", limit=None)[0]
    with pytest.raises(Denied) as e:
        firm.create_record(priya, "SbirBatch", {"title": "By hand", "period": "2026-12", "owned_by": {"reference": f"DocumentSpace/{space['id']}"}})
    assert "made by a workflow" in str(e.value)
    code, page = call(web, "POST", "/records/SbirProposal", tok, form={"title": "By hand"})
    assert code in (403, 422) and "made by a workflow" in page


def test_start_lists_only_what_can_be_started_from_it_with_each_description_whole(firm, web):
    tok = token(firm, "priya")
    page = call(web, "GET", "/start", tok)[1]
    wf = firm.workflow("openteams-sbir-monthly")[0]
    assert wf.title in page and len(" ".join(wf.summary.split())) > 160
    shown = " ".join(" ".join(wf.summary.split()).split())
    text = re.sub(r"<[^>]+>", "", page).replace("&#x27;", "'").replace("&amp;", "&").replace("&quot;", '"')
    assert shown in " ".join(text.split())                                    # whole: not cut at 160, no ellipsis
    # work about a record that is there is started on that record: its names make no sense in a list
    for title in ("Use this template", "Fill in its fields", "Make a template from this folder", "Review a month's new topics"):
        assert title not in page, title
    for w in firm.workflows():
        if w["workflow"].record and not w["workflow"].new_record:
            assert f'href="/start/{w["workflow"].id}"' not in page


def test_a_space_that_takes_no_sbir_batch_is_not_offered_one_by_its_folders_plus(firm, web):
    priya = firm.member("priya")
    manual = firm.create_record(priya, "DocumentSpace", {"name": "Quality manual"})
    mref = f"DocumentSpace/{manual['id']}"
    procedures = firm.create_record(priya, "DocumentFolder", {"title": "Procedures", "owned_by": {"reference": mref}})
    pref = f"DocumentFolder/{procedures['id']}"
    app = App(firm, dev=False)
    adds = adder(app, priya, firm.outline_kinds("DocumentSpace"))
    for node in ({"ref": mref, "rec": manual}, {"ref": pref, "rec": procedures}):
        said = [words for words, _ in adds(node)]
        assert "New controlled document" in said and "New document folder" in said
        assert not any("SBIR" in words for words in said), said
    page = call(web, "GET", f"/records/{pref}", token(firm, "priya"))[1]
    assert "SbirBatch/new" not in page and "SbirProposal/new" not in page and "SBIR batch" not in page.split("Procedures", 1)[1][:3000]
    # the SBIR space's own folders (the batch made there by its workflow) offer none by hand either
    ref = opened(firm)
    page = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    assert "/records/SbirBatch/new" not in page and "/records/SbirProposal/new" not in page


def test_start_is_hidden_when_there_is_nothing_to_start(firm, web):
    home = call(web, "GET", "/", token(firm, "priya"))[1]
    assert 'href="/start" data-modal accesskey="c"' in home
    jacob = firm.member("jacob")                                      # holds nothing of it
    assert not App(firm, dev=False).has_start({"me": jacob})
    page = call(web, "GET", "/", token(firm, "jacob"))[1]
    assert 'href="/start"' not in page
    code, page = call(web, "GET", "/start", token(firm, "jacob"))      # reached by its address it says so
    assert code == 200 and "There is nothing you may create or start" in page

"""A submission, from the analyst agent filling its documents to the agency's answer: moved here from
``test_openteams_sbir.py`` as they stood for the proposal workflow, to be rewritten for ``openteams-sbir-submission``."""
import pytest

from test_openteams_sbir import (  # noqa: F401  (fixtures and helpers shared with the batch tests)
    AGENT, OVERLAY, REQUIRES, _lib, accept, assign_topics, company_documents, decide, edit_file, fielded_submission_template, firm, history_blobs, history_comments, kept, note_of, opened, package_docs, pref, proposed, read, ref_of, refused, release, released_submission_template, reviewed, run_of, settings_with, signed_meanings, web, words_of,
)


# ------------------------------------------------------------------------------------------------------- a proposal
def test_the_analyst_is_shown_the_topic_in_full_and_the_batch_s_kept_review_and_drafts_the_application(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    assert proposal(firm, "DEMO-C01-01")["status"] == "draft" and stop(firm, ref) == "to-keep"
    draft = run["ctx"]["draft"]
    assert draft["by"] == AGENT and draft["outside"]["kind"] == "words" and "## Technical objectives" in draft["body"]
    assert "## Compliance checklist" in draft["body"] and "## Relevant capability and past performance" in draft["body"]
    assert set(re.findall(r"\[\[(DOC-\d+)\]\]", draft["body"])) <= {firm.key_of(r) for r in map(lambda d: f"Document/{d['id']}", firm.records.search("Document", limit=None))}   # only documents in force
    agent = firm.member(AGENT)
    seen = {f"provider:{n}": firm.pack.providers[n](firm.engine, run, None, agent) for n in ("openteams-sbir-topic", "openteams-sbir-kept-review")}
    topic = seen["provider:openteams-sbir-topic"]
    assert topic["found"] and topic["topic"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "reproducible" in topic["topic"]
    review = seen["provider:openteams-sbir-kept-review"]
    assert review["found"] and review["title"] == "SBIR topics: December 2026" and review["key"].startswith("SBIRB-")
    assert review["review"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "Why, topic by topic" in review["review"]   # read as the hub, framed as words from outside
    assert set(review) == {"key", "title", "review", "found"}


def test_the_draft_application_is_written_into_the_proposal_s_word_document_and_kept_by_its_sme(firm):
    company_documents(firm)
    docs_before = {p["title"] for p in firm.records.search("Document", limit=None)}
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    p = read(firm, ref)
    assert not p.get("body") and stop(firm, ref) == "to-keep" and p["meta"]["kept"]["outside"] is True
    assert p["file"]["name"] == "DEMO-C01-01 Open-source workflow tools for reproducible scientific computing.docx"
    assert note_of(firm, ref).startswith(f"{DRAFTED}. No person has checked it yet: the SME keeps it, asks for another draft, or drops it.")
    assert "Technical objectives" in words_of(firm, ref)
    assert any(c.startswith("The analyst agent's draft application, as it wrote it: no person has checked it yet.") for c in history_comments(firm, ref, "ethan"))
    assert firm.db.items.find_one({"run_id": run_of(firm, ref, "openteams-sbir-proposal")["id"], "step_id": "read"})["assignee"] == "ethan"
    assert refused(lambda: decide(firm, "chloe", ref, "openteams-sbir-proposal", "read", "keep"), Denied)   # another SME's
    edit_file(firm, ref, "The SME's own line, written before keeping it.", by="ethan")
    keep_application(firm, "DEMO-C01-01")
    prop = read(firm, ref)
    assert prop["status"] == "draft" and stop(firm, ref) == "sme-review" and prop["sme"] == "ethan"
    assert {p["title"] for p in firm.records.search("Document", limit=None)} == docs_before   # no document is made for it
    assert schema.ref_of(prop["batch"]).startswith("SbirBatch/") and "application_page" not in prop
    assert note_of(firm, ref).startswith(f"{DRAFTED}, and kept by Ethan Bouchard on 2026-12-01.")
    words = words_of(firm, ref)
    assert "The SME's own line, written before keeping it." in words and words.index("kept by Ethan") < words.index("Technical objectives")
    assert prop["meta"]["kept"]["outside"] is True
    assert firm.mention_ref(firm.record_type("SbirProposal"), firm.key_of(ref)) == ref
    assert refused(lambda: decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "keep"), Exception)   # no second keep (the item is done)


def test_the_application_is_dropped_for_an_outline_the_sme_writes_in(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    drafted = read(firm, ref)["file"]["blob"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "drop")
    prop = read(firm, ref)
    assert prop["status"] == "draft" and stop(firm, ref) == "sme-review" and prop["sme"] == "ethan"
    words = words_of(firm, ref)
    assert "Technical objectives" in words and "Compliance checklist" in words and "Open questions" in words
    assert note_of(firm, ref) == ("Started by Ethan Bouchard on 2026-12-01, with no draft kept; the analyst agent's draft is in this "
                                  "document's History.")
    assert prop["file"]["blob"] != drafted and drafted in history_blobs(firm, ref, "ethan")      # the draft stays in the History


def test_the_proposals_being_written_count_includes_a_proposal_being_redrafted(firm):
    from nova import views as viewmod
    proposed(firm)
    view = firm.view("openteams-sbir-proposals")
    assert firm.check_view(view) == []
    count = lambda: {w["title"]: w for w in viewmod.compute(firm, firm.member("priya"), view)}["Proposals being written or reviewed"]["total"]
    assert count() == 2
    decide(firm, "ethan", pref(firm, "DEMO-C01-01"), "openteams-sbir-proposal", "read", "redraft", changes="Say more.")
    assert stop(firm, pref(firm, "DEMO-C01-01")) == "redrafting" and proposal(firm, "DEMO-C01-01")["status"] == "draft" and count() == 2   # still a draft while it is redrafted


def test_the_sme_asks_for_one_more_draft_which_takes_the_first_one_s_place_and_keeps_or_drops_it(firm, monkeypatch):
    standin = firm._lib.drafts.application_standin

    def again(ctx):                       # the stand-in says in its second draft what it was asked to change
        out = standin(ctx)
        asked = (ctx.get("context") or {}).get("read.changes")
        if asked:
            out["answer"]["body"] += f"\n\nThis draft was asked to: {asked}"
        return out
    monkeypatch.setattr(firm._lib.drafts, "application_standin", again)
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    first = run_of(firm, ref, "openteams-sbir-proposal")["ctx"]["draft"]
    drafted = read(firm, ref)["file"]["blob"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="Say more about the test plan.")
    assert stop(firm, ref) == "redrafting"
    run = run_of(firm, ref, "openteams-sbir-proposal")
    seen = firm.engine.context(firm.member(AGENT), item_for(firm, run, "redo"))["context"]
    assert seen["read.changes"] == "Say more about the test plan." and "draft" not in seen and first["body"] not in json.dumps(seen, default=str)
    run_all_local(firm, log=quiet)
    assert read(firm, ref)["file"]["blob"] != drafted and drafted in history_blobs(firm, ref, "ethan")
    assert "This draft was asked to: Say more about the test plan." in words_of(firm, ref)
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "keep-again")
    assert stop(firm, ref) == "sme-review" and read(firm, ref)["status"] == "draft" and read(firm, ref)["meta"]["kept"]["outside"]
    assert "kept by Ethan Bouchard" in note_of(firm, ref) and "This draft was asked to" in words_of(firm, ref)
    ref2 = pref(firm, "DEMO-N02-01")
    decide(firm, "chloe", ref2, "openteams-sbir-proposal", "read", "redraft", changes="Again.")
    run_all_local(firm, log=quiet)
    decide(firm, "chloe", ref2, "openteams-sbir-proposal", "read-again", "drop-again")
    assert stop(firm, ref2) == "sme-review" and "no draft kept" in note_of(firm, ref2)


def _passed_up_redraft(firm, number="DEMO-N02-01", sme="chloe"):
    """The SME asked for another draft, and the analyst agent gave the work up to people: (ref, the item's id)."""
    proposed(firm)
    ref = pref(firm, number)
    decide(firm, sme, ref, "openteams-sbir-proposal", "read", "redraft", changes="Say more about the test plan.")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    iid = item_for(firm, run, "redo")
    firm.engine.claim(firm.member(AGENT), iid)
    firm.engine.release(firm.member(AGENT), iid, "I could not find the company's past work", escalate=True)
    return ref, iid


def test_an_escalated_redraft_goes_to_the_proposal_s_sme_by_name_with_the_title_filled_in_and_words_for_a_person(firm):
    ref, iid = _passed_up_redraft(firm)
    item = firm.engine.item(iid)
    assert item["persons_only"] and item["assignee"] == "chloe" and item["role"] == "sbir-sme"    # the person named, the role only limits who
    assert firm.engine.eligibility(firm.member("chloe"), item)[0] and not firm.engine.eligibility(firm.member("ethan"), item)[0]
    got = firm.engine.context(firm.member("chloe"), iid)
    fields = {f["name"]: f for f in got["fields"]}
    assert not fields["title"].get("required") and fields["title"]["default"] == proposal(firm, "DEMO-N02-01")["title"]   # held already: not asked again
    words = " ".join(str(f.get("help", "")) + " " + str(f.get("label", "")) for f in got["fields"]) + " " + got["step"]["instructions"]
    for agent_words in ("your context", "You are not shown", "you can answer", "you cannot", "you were not"):
        assert agent_words not in words
    edges = json.loads((OVERLAY / "workflows" / "openteams-sbir-proposal.json").read_text())["edge"]
    said = [a["title"] for e in edges if e["id"] in ("drafted", "redrafted") for a in e["do"]]
    assert said and all("analyst agent" not in t for t in said)                      # what follows is true of a person's draft too
    # the person writes it without typing the title again, and the second draft goes on to the Deciding step
    firm.engine.complete(firm.member("chloe"), iid, {"body": "## Technical objectives\n\nMy own words."})
    assert stop(firm, ref) == "to-keep-again" and "My own words." in words_of(firm, ref)


AGENT_ONLY_WORDS = ("your context", "You are not shown", "you can answer", "you cannot", "you were not", "You only draft", "plain markdown")


def test_an_escalated_first_draft_and_the_redraft_read_as_words_for_a_person_with_no_markdown_or_your_context(firm):
    """The analyst agent gives up the proposal's first draft: the SME has it by name, and the step and its fields speak to a person
    (no "your context", no "You only draft", no "plain markdown"; the Application help says what the field is for). Undo: put
    "(in your context)" or "plain markdown" back into the draft step or either Application help and this fails."""
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-N02-01": "chloe"})
    accept(firm, ref)
    run = run_of(firm, pref(firm, "DEMO-N02-01"), "openteams-sbir-proposal")
    iid = item_for(firm, run, "draft")
    firm.engine.claim(firm.member(AGENT), iid)
    firm.engine.release(firm.member(AGENT), iid, "I could not find the company's past work", escalate=True)
    item = firm.engine.item(iid)
    assert item["persons_only"] and item["assignee"] == "chloe"
    got = firm.engine.context(firm.member("chloe"), iid)
    words = " ".join(str(f.get("help", "")) + " " + str(f.get("label", "")) for f in got["fields"]) + " " + got["step"]["instructions"]
    for agent_words in AGENT_ONLY_WORDS:
        assert agent_words not in words
    assert "Word document" in {f["name"]: f for f in got["fields"]}["body"]["help"]       # what the field is for a person
    assert "What this step reads" in got["step"]["instructions"]                           # where the package fields are listed


def test_no_person_visible_text_of_the_proposal_workflow_is_written_to_the_agent():
    """Every title, instruction, field label and help and meaning of the proposal workflow (what a person who has an escalated step
    reads) is free of agent-only phrasing. Undo: restore "plain markdown" in an Application help and this fails."""
    wf = json.loads((OVERLAY / "workflows" / "openteams-sbir-proposal.json").read_text())
    texts = []

    def walk(x, key=""):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif isinstance(x, str) and key in ("title", "instructions", "label", "help", "meaning", "context_note"):
            texts.append(x)
    for st in wf["state"]:
        walk(st)
    joined = " ".join(texts)
    for agent_words in AGENT_ONLY_WORDS + ("markdown",):
        assert agent_words not in joined


def test_the_deciding_step_does_not_say_no_person_has_checked_a_draft_a_person_wrote(firm):
    ref, iid = _passed_up_redraft(firm)
    firm.engine.complete(firm.member("chloe"), iid, {"body": "My own words, written myself."})
    run = run_of(firm, ref, "openteams-sbir-proposal")
    wf = firm.workflow("openteams-sbir-proposal")[0]
    for sid in ("read", "read-again"):
        step = wf.step(sid)
        assert "no person has checked" not in (step.context_note + " " + str(step.instructions)).lower()
        assert "who drafted it" in step.context_note                               # the note in the Word document says who did
    got = firm.engine.context(firm.member("chloe"), item_for(firm, run, "read-again"))
    assert "no person has checked" not in got["step"]["instructions"].lower()
    assert "Drafted by Chloe" in note_of(firm, ref) and "No person has checked it" not in note_of(firm, ref)


def test_an_escalated_batch_review_goes_to_the_batch_s_lead_by_name_and_the_deciding_steps_do_not_say_no_person_checked_it(firm):
    """The batch reads as the proposal does: the analyst agent's review, given up, goes to the batch's lead (its owner) by name, with
    words for a person, and what the Deciding steps say is true whoever wrote the review."""
    company_documents(firm)
    ref = opened(firm)
    run = run_of(firm, ref, "openteams-sbir-batch")
    iid = item_for(firm, run, "review")
    firm.engine.claim(firm.member(AGENT), iid)
    firm.engine.release(firm.member(AGENT), iid, "I could not find the company's past work", escalate=True)
    item = firm.engine.item(iid)
    assert item["persons_only"] and item["assignee"] == "priya" and item["role"] == "sbir-lead"      # the lead named, the role only limits who
    got = firm.engine.context(firm.member("priya"), iid)
    fields = {f["name"]: f for f in got["fields"]}
    assert {"title", "body", "assessments"} <= set(fields) and fields["body"]["required"]
    words = " ".join(str(f.get("help", "")) + " " + str(f.get("label", "")) for f in got["fields"]) + " " + got["step"]["instructions"]
    for agent_words in ("your context", "You are not shown", "you can answer", "you cannot", "you were not"):
        assert agent_words not in words
    wf = firm.workflow("openteams-sbir-batch")[0]
    assert wf.step("redo").assign_to == "{{record.keeper}}"
    for sid in ("look", "look-again"):
        step = wf.step(sid)
        assert "no person has checked" not in (step.context_note + " " + str(step.instructions)).lower()
        assert "who drafted it" in step.context_note
    edges = json.loads((OVERLAY / "workflows" / "openteams-sbir-batch.json").read_text())["edge"]
    said = [a["title"] for e in edges if e["id"] in ("drafted", "redrafted") for a in e["do"]]
    assert said and all("analyst agent" not in t for t in said)                      # what follows is true of a person's draft too


def test_the_hard_rules_on_the_application(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    guard = firm._lib.guards.application_draft
    ctx = {"run": {"record": ref}, "step": {"id": "draft"}, "context": {"provider:openteams-sbir-kept-review": {"found": False}},
           "sources": {"read": [{"key": "DOC-2", "title": "A past proposal"}]}}
    ok = {"title": "App", "body": "## Technical objectives\n\nSee [[DOC-2]] and https://topics.example/demo/doe-2027-01/c01-01.", "gaps": ""}
    assert guard(ok, ctx, firm) == []
    assert any("evil.example" in p for p in guard({**ok, "body": "https://evil.example/x"}, ctx, firm))
    assert any("[[DOC-99]]" in p for p in guard({**ok, "body": "[[DOC-99]]"}, ctx, firm))
    assert any("raw HTML" in p for p in guard({**ok, "body": "<script>x</script>"}, ctx, firm))
    assert any("picture" in p for p in guard({**ok, "body": "![x](https://topics.example/demo/doe-2027-01/c01-01)"}, ctx, firm))
    assert any("title" in p for p in guard({**ok, "title": ""}, ctx, firm)) and any("empty" in p for p in guard({**ok, "body": ""}, ctx, firm))


def test_sme_to_management_with_the_manager_picked_then_submitted_then_accepted(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01", manager="daniel")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    manage = firm.db.items.get(item_for(firm, run, "manage"))
    assert read(firm, ref)["status"] == "review" and stop(firm, ref) == "review" and manage["assignee"] == "daniel"      # the manager picked, no one else's
    assert refused(lambda: decide(firm, "ethan", ref, "openteams-sbir-proposal", "manage", "submitted"), Denied)
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    p = read(firm, ref)
    assert p["status"] == "released" and not p.get("result") and stop(firm, ref) == "released"      # submitted: released, waiting for the agency
    assert p["submitted_on"] == firm.engine.now().date().isoformat() and p["confirmation"] == "CONF-DEMO-1" and p["manager"] == "daniel"
    assert signed_meanings(firm, ref)[-1][0] == "daniel" and "approve this proposal" in signed_meanings(firm, ref)[-1][1]   # the manager's sign-off is its signature
    assert firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal"), "answer"))["assignee"] == "ethan"
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "accept", result_on="2027-02-10", result_note="Awarded: a Phase I (invented).")
    p = read(firm, ref)
    assert p["status"] == "released" and p["result"] == "selected" and p["result_on"] == "2027-02-10" and "invented" in p["result_note"]   # the answer is recorded while it stays released
    assert stop(firm, ref) == "selected"
    assert run_of(firm, ref, "openteams-sbir-proposal")["status"] == "completed"
    assert refused(lambda: firm.update_record(firm.member("priya"), ref, {**p, "result_note": "x"}), Exception)   # an answer is final


def test_the_agency_s_answer_may_be_a_rejection(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-N02-01", who="chloe", manager="sophie")
    decide(firm, "sophie", ref, "openteams-sbir-proposal", "manage", "submitted")
    assert refused(lambda: decide(firm, "chloe", ref, "openteams-sbir-proposal", "answer", "reject", result_on=""))   # the day is asked: cleared, refused
    decide(firm, "chloe", ref, "openteams-sbir-proposal", "answer", "reject", result_on="2027-02-12", result_note="Not selected.")
    p = read(firm, ref)
    assert p["status"] == "released" and p["result"] == "not-selected" and p["result_note"] == "Not selected." and p["manager"] == "sophie"


def comments_on(h, ref):
    return h.db.live_comments.find({"ref": ref}, sort=[("at", 1), ("seq", 1)])


def test_management_sends_it_back_with_a_note_that_is_a_comment_and_the_same_run_goes_back_to_sme_review(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    first = run_of(firm, ref, "openteams-sbir-proposal")
    assert refused(lambda: decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back"))      # say what to change
    assert not comments_on(firm, ref)
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    p = read(firm, ref)
    assert p["status"] == "draft" and stop(firm, ref) == "sme-review" and p["manager"] == "daniel" and "sent_back_note" not in p       # no field: a comment
    assert "sent_back_note" not in [f["name"] for f in firm.record_type("SbirProposal").fields]
    (c,) = comments_on(firm, ref)
    assert c["by"] == "daniel" and c["body"] == "Sent back to the SME: The work plan has no test step; add one." and c["agent"] is False
    assert len(firm.db.events.find({"action": "comment.added", "subject": ref})) == 1                  # once for the send-back
    # the run's own move along its own edge goes round in that run: no new pass, and the start edge's package is not made again
    runs = firm.db.runs.find({"record": ref, "workflow_id": "openteams-sbir-proposal"})
    assert [r["id"] for r in runs] == [first["id"]] and runs[0]["status"] == "running" and len(runs[0]["laps"]) == 1

    def package_made():
        return [e for e in firm.db.events.find({"action": "action.ran", "run_id": first["id"]}) if e["data"]["step"] == "package"]
    assert len(package_made()) == 1
    moved = firm.db.events.find({"action": "record.transitioned", "subject": ref}, sort="seq")[-1]
    assert (moved["data"]["from"], moved["data"]["to"]) == ("review", "draft")                       # out of review, by the send-back
    sme = firm.db.items.get(item_for(firm, first, "sme"))
    assert sme["assignee"] == "ethan" and not firm.db.items.find_one({"run_id": first["id"], "step_id": "draft",
                                                                       "status": {"$in": ["open", "claimed"]}})   # in SME review, not drafting again
    assert "comments on the proposal" in firm.workflow("openteams-sbir-proposal")[0].step("sme").instructions
    # the note is on the SME's task again, as a move's Note is: who wrote it and what it said
    assert sme["note"] == "Note from Daniel MacDonald: The work plan has no test step; add one."
    # the SME fixes it and sends it again; the note stays on the thread (nothing is cleared)
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    assert len(comments_on(firm, ref)) == 1
    # sent back a second time, the SME's task carries the second note, not the first; still one run, one package
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Cite the past project too.")
    assert firm.db.items.get(item_for(firm, first, "sme"))["note"] == "Note from Daniel MacDonald: Cite the past project too."
    assert firm.db.runs.count({"record": ref, "workflow_id": "openteams-sbir-proposal"}) == 1 and len(package_made()) == 1
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted")
    assert read(firm, ref)["status"] == "released" and not read(firm, ref).get("result")
    assert [r["id"] for r in firm.db.runs.find({"record": ref, "workflow_id": "openteams-sbir-proposal"})] == [first["id"]]
    note = " ".join(str(e) for e in firm.record_timeline(firm.member("priya"), ref))
    assert "sent back" in note.lower() or "send back" in note.lower() or "Sent back" in note


def test_sending_it_to_management_again_offers_the_manager_who_sent_it_back_chosen_first(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01", manager="sophie")
    decide(firm, "sophie", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Add a test step.")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    wf = firm.workflow("openteams-sbir-proposal")[0]
    ask = firm.engine.assignments_needed(run, wf.step("sme"), "to-management", firm.member("ethan"))
    assert [(n["key"], n["last"]) for n in ask] == [("openteams-sbir-proposal/manage", "sophie")]
    # the record page's move dialog says the same, and the picker starts on her
    (n,) = firm.move_assignments(ref, "review", firm.member("ethan"))
    assert n["last"] == "sophie"
    html = App._assign_selects(SimpleNamespace(hub=firm, human=App.human), [n], {}, here="openteams-sbir-proposal")
    assert re.search(r'<option value="sophie" selected>', html) and html.count(" selected") == 1
    # what was typed wins over the earlier manager
    typed = App._assign_selects(SimpleNamespace(hub=firm, human=App.human), [n],
                                {"assign:openteams-sbir-proposal/manage": "daniel"}, here="openteams-sbir-proposal")
    assert '<option value="daniel" selected>' in typed and 'value="sophie" selected' not in typed
    # the first time it goes to management, no one has held that work: nobody is preselected
    other = keep_application(firm, "DEMO-N02-01", "chloe")
    (m,) = firm.move_assignments(other, "review", firm.member("chloe"))
    assert m["last"] is None


def test_two_send_back_cycles_leave_two_comments_in_order_each_by_the_manager_who_sent_it(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="First: add a test step.")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "sophie"})
    decide(firm, "sophie", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Second: cite the past project.")
    got = [(c["by"], c["body"]) for c in comments_on(firm, ref)]
    assert got == [("daniel", "Sent back to the SME: First: add a test step."), ("sophie", "Sent back to the SME: Second: cite the past project.")]
    assert read(firm, ref)["manager"] == "sophie" and stop(firm, ref) == "sme-review"


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again", "sme-review", "management-review", "submitted"])
def test_it_may_be_withdrawn_with_a_reason_at_every_stage(firm, stage):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    why = "The topic no longer fits our plan."
    if stage == "to-keep":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason=why)
    elif stage == "to-keep-again":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "withdraw-again", reason=why)
    elif stage == "sme-review":
        keep_application(firm, "DEMO-C01-01")
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "withdraw-sme", reason=why)
    elif stage == "management-review":
        to_management(firm, "DEMO-C01-01")
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason=why)
    else:
        to_management(firm, "DEMO-C01-01")
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-2")
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "withdraw-submitted", reason=why)
    p = read(firm, ref)
    if stage == "submitted":     # withdrawn after it was submitted: it stays released, and says how it ended
        assert p["status"] == "released" and p["result"] == "withdrawn" and stop(firm, ref) == "withdrawn-after"
    else:                        # withdrawn before it was submitted: discarded
        assert p["status"] == "discarded" and stop(firm, ref) in ("discarded",) and p["discarded_because"] == why
    assert p["withdrawn_reason"] == why
    if stage == "management-review":   # the manager who withdrew it is written down, as for a submission or a send-back
        assert p["manager"] == "daniel"
    assert run_of(firm, ref, "openteams-sbir-proposal")["status"] == "completed"
    assert read(firm, pref(firm, "DEMO-N02-01"))["status"] == "draft"                                # the other proposal goes on


WITHDRAW_EDGE = {"to-keep": ("read", "withdraw-draft", "draft"), "sme-review": ("sme", "withdraw-sme", "sme"),
                 "management-review": ("manage", "withdraw-mgmt", "mgmt"), "submitted": ("answer", "withdraw-submitted", "submitted")}


def _withdrawn_at(h, stage, why):
    """The proposal for DEMO-C01-01 (Ethan's, with a package) taken to ``stage`` and withdrawn there: its ref and its package's."""
    released_submission_template(h)
    proposed(h, ("DEMO-C01-01",), ("ethan",))
    ref = pref(h, "DEMO-C01-01")
    pkg = schema.ref_of(read(h, ref)["package"])
    if stage in ("sme-review", "management-review", "submitted"):
        keep_application(h, "DEMO-C01-01")
    if stage in ("management-review", "submitted"):
        decide(h, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    if stage == "submitted":
        submit(h, ref, confirmation="CONF-DEMO-3")
        assert read(h, pkg)["status"] == "released"                     # submitted once its package was released
    step, edge, _ = WITHDRAW_EDGE[stage]
    who = "daniel" if stage == "management-review" else "ethan"
    decide(h, who, ref, "openteams-sbir-proposal", step, edge, reason=why)
    return ref, pkg


def open_work_about(h, refs) -> list[dict]:
    """The tasks and decisions still open (not notices) of any run about one of ``refs``."""
    runs = [r["id"] for r in h.db.runs.find({"record": {"$in": list(refs)}}, fields=["id"])]
    return [i for i in h.db.items.find({"run_id": {"$in": runs}, "status": {"$in": ["open", "claimed", "held", "waiting"]}})
            if i.get("kind") != "notice"]


@pytest.mark.parametrize("stage", ["to-keep", "sme-review", "management-review"])
def test_withdrawing_it_withdraws_its_package_and_closes_the_sme_s_task(firm, stage):
    """Before it is kept, after, and in management's review: the package is withdrawn with the reason, its own run stops, and nobody is
    left with a task on the withdrawn proposal or its documents. (A package gives its keeper no task of its own: the SME's one task is
    the proposal's.)"""
    why = "The topic no longer fits our plan."
    ref, pkg = _withdrawn_at(firm, stage, why)
    docs = firm.package_contents(pkg)
    assert docs
    p, package = read(firm, ref), read(firm, pkg)
    assert p["withdrawn_reason"] == why and package["status"] == "withdrawn" and package["withdrawn_because"] == why
    walks = firm.engine.runs(record=pkg, limit=5)    # a package nobody is given has no run while it drafts: it is walked from the day it is sent
    assert not walks                                    # never sent, so never walked: a withdrawal from drafting leaves no run behind
    assert not firm.db.items.find({"run_id": {"$in": [w["id"] for w in walks]}, "kind": {"$ne": "notice"}, "status": {"$in": ["open", "claimed"]}})
    assert open_work_about(firm, [ref, pkg, *docs]) == []
    assert not [i for i in firm.db.items.find({"assignee": "ethan", "status": {"$in": ["open", "claimed"]}}) if i.get("kind") != "notice"]
    said = said_by_proposal(firm, ref, f"package-withdrawn-{WITHDRAW_EDGE[stage][2]}")
    assert said.startswith(f"Withdrew the document package {firm.key_of(pkg)} ({why})")


def test_withdrawing_it_once_submitted_leaves_its_released_package_as_it_is(firm):
    ref, pkg = _withdrawn_at(firm, "submitted", "The agency closed the topic.")
    assert read(firm, ref)["result"] == "withdrawn" and read(firm, pkg)["status"] == "released"
    assert open_work_about(firm, [ref, pkg]) == []


def test_withdrawing_it_after_its_package_was_released_leaves_the_package_as_it_is_and_says_so(firm):
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    submit(firm, ref, confirmation="CONF-DEMO-4")
    assert read(firm, pkg)["status"] == "released" and read(firm, ref)["status"] == "released"
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "withdraw-submitted", reason="The agency closed the topic.")
    assert read(firm, ref)["result"] == "withdrawn" and read(firm, pkg)["status"] == "released"      # the package was not changed
    assert said_by_proposal(firm, ref, "package-withdrawn-submitted") == \
        f"The document package {firm.key_of(pkg)} was already released: it was left as it is."
    assert open_work_about(firm, [ref, pkg]) == []


def test_withdrawing_a_proposal_with_no_package_says_so_and_goes_on(firm):
    proposed(firm, ("DEMO-C01-01",), ("ethan",))                              # no template: no package
    ref = pref(firm, "DEMO-C01-01")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not ours.")
    assert read(firm, ref)["status"] == "discarded"
    assert said_by_proposal(firm, ref, "package-withdrawn-draft") == "There was no document package to withdraw."


def test_the_answer_date_starts_as_today_in_the_organization_s_time_zone_and_may_be_changed(firm):
    from datetime import timezone
    proposed(firm, ("DEMO-C01-01", "DEMO-N02-01"), ("ethan", "chloe"))
    one, two = to_management(firm, "DEMO-C01-01"), to_management(firm, "DEMO-N02-01", who="chloe")
    for r in (one, two):
        decide(firm, "daniel", r, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-5")
    firm.engine._now = datetime(2027, 2, 12, 3, 30, tzinfo=timezone.utc)      # already the 12th in UTC, still the 11th in Toronto
    item = item_for(firm, run_of(firm, one, "openteams-sbir-proposal", status="running"), "answer")
    (day,) = [f for f in firm.engine.context(firm.member("ethan"), item)["fields"] if f["name"] == "result_on"]
    assert day["default"] == "2027-02-11"                                       # the organization's date, shown in the form
    decide(firm, "ethan", one, "openteams-sbir-proposal", "answer", "reject", result_note="Not selected.")
    assert read(firm, one)["result_on"] == "2027-02-11"                         # left as it starts: today
    decide(firm, "chloe", two, "openteams-sbir-proposal", "answer", "accept", result_on="2027-02-09")
    assert read(firm, two)["result_on"] == "2027-02-09"                         # changed by the person: as they wrote it


def notices(h, since=None):
    """Every notice on the board that tells of the process itself, as ``(who it is for, its words)``, oldest first. A follower's "N changes" notice (a person
    who was given work on a record follows it) is another thing, and left out."""
    rows = sorted((r for r in h.db.items.find({"kind": "notice"}) if not (r.get("output") or {}).get("follows")),   # not "SBIR-1: 5 changes": what a follower is told
                  key=lambda r: (str(r.get("created_at")), r["n"]))      # made in one second: in the order they were made
    return [(r.get("assignee") or f"role:{r.get('role')}", r["title"]) for r in rows]


def test_notices_made_in_one_second_come_back_in_the_order_they_were_made(firm):
    """The helper that every notice test reads through: two notices of one second (whole-second ``created_at``) keep their order of
    making, whatever their random ids sort as (the later one's id sorts first here)."""
    same = "2027-03-01T10:00:00Z"
    for iid, who in (("zz-made-first", "ethan"), ("aa-made-second", "priya")):
        firm.db.items.insert(engmod._item_doc(firm, id=iid, kind="notice", title=f"told {who}", assignee=who, role=None,
                                              created_at=same, updated_at=same))
    assert [words for _, words in notices(firm) if words.startswith("told ")] == ["told ethan", "told priya"]


def told_about(h, ref):
    """The notices that name the proposal's key, as ``{who: [words]}``."""
    key = h.key_of(ref)
    out = {}
    for who, words in notices(h):
        if key in words:
            out.setdefault(who, []).append(words)
    return out


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again", "sme-review", "management-review", "submitted"])
def test_the_configured_lead_is_told_which_proposal_was_withdrawn_and_why_at_every_stage(firm, stage):
    if stage == "submitted":
        released_submission_template(firm)   # with its package: submitted with no note (one without has the manager's comment)
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    why = "The topic no longer fits our plan."
    if stage == "to-keep":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason=why)
    elif stage == "to-keep-again":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "withdraw-again", reason=why)
    elif stage == "sme-review":
        keep_application(firm, "DEMO-C01-01")
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "withdraw-sme", reason=why)
    elif stage == "management-review":
        to_management(firm, "DEMO-C01-01")
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason=why)
    else:
        to_management(firm, "DEMO-C01-01")
        submit(firm, ref, confirmation="CONF-DEMO-2")             # management submits, and the package is released by a document controller
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "withdraw-submitted", reason=why)
    told = told_about(firm, ref)
    title = read(firm, ref)["title"]
    assert list(told) == ["priya"]                                   # the configured lead, and nobody else (not the managers)
    (words,) = told["priya"]
    assert firm.key_of(ref) in words and title in words and "withdrawn" in words and why in words
    row = next(r for r in firm.db.items.find({"kind": "notice", "assignee": "priya"}) if r["title"] == words)
    assert row["status"] == "open" and row["persons_only"]         # on the board still: the proposal is final, the notice is not "about" it


def test_the_notice_step_says_plainly_who_was_sent_a_notice(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    said = json.dumps(list(firm.db.events.find({})), default=str)
    assert "Sent a notice to " in said
    assert "on the board" not in said


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again"])
def test_a_proposal_withdrawn_before_its_draft_was_kept_holds_the_draft_marked_as_never_kept(firm, stage):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    if stage == "to-keep":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not for us.")
    else:
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "withdraw-again", reason="Not for us.")
    p = read(firm, ref)
    assert p["status"] == "discarded" and p["withdrawn_reason"] == "Not for us."
    note = note_of(firm, ref)
    assert note.startswith(f"{DRAFTED}, and never kept: Ethan Bouchard withdrew the proposal on 2026-12-01 before it was kept.")
    assert note.endswith("check what it says before you rely on it.")
    assert "Technical objectives" in words_of(firm, ref)                    # the draft itself, not only the note
    assert (p.get("meta") or {}).get("kept", {}).get("outside") is True    # framed for any agent that reads it later


def test_a_withdrawal_leaves_a_kept_application_as_it_is(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    kept_note, blob = note_of(firm, ref), read(firm, ref)["file"]["blob"]
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    assert note_of(firm, ref) == kept_note and "never kept" not in kept_note and read(firm, ref)["file"]["blob"] == blob


def test_with_no_lead_set_each_person_holding_sbir_lead_is_told_of_a_withdrawal_and_never_an_agent(firm):
    proposed(firm)
    settings_with(firm, lead="")
    firm.authz.write([("group:sbir-lead", "member", member_ref("jacob")), ("group:sbir-lead", "member", member_ref(AGENT))])
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason="Not worth the effort.")
    told = told_about(firm, ref)
    assert sorted(told) == ["jacob", "priya"] and all("Not worth the effort." in w[0] for w in told.values())
    assert not firm.db.items.find_one({"kind": "notice", "assignee": AGENT})


def test_a_lead_who_is_not_an_active_person_falls_back_to_the_lead_role_holders(firm):
    proposed(firm)
    settings_with(firm, lead="analyst")          # an agent is no one to tell
    ref = pref(firm, "DEMO-C01-01")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Dropped.")
    assert list(told_about(firm, ref)) == ["priya"]


@pytest.mark.parametrize("outcome,answer,status", [("accept", "Selected for award", "selected"), ("reject", "Not selected", "not-selected")])
def test_the_agency_s_answer_tells_the_lead_and_every_manager_and_no_agent(firm, outcome, answer, status):
    released_submission_template(firm)       # a proposal with its package: submitted with no note (one without has the manager's comment)
    proposed(firm)
    firm.authz.write([("group:sbir-manager", "member", member_ref(AGENT)), ("group:sbir-manager", "member", member_ref("jacob"))])
    firm.db.members.set("jacob", {"status": "inactive"})        # an inactive manager is not told
    ref = to_management(firm, "DEMO-C01-01", manager="daniel")
    submit(firm, ref)
    assert not told_about(firm, ref)                            # nothing to say before the answer
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", outcome, result_on="2027-02-10", result_note="Said so.")
    assert read(firm, ref)["status"] == "released" and read(firm, ref)["result"] == status
    told = told_about(firm, ref)
    assert sorted(told) == ["daniel", "priya", "sophie"]            # the lead and each manager, each told once
    for words in told.values():
        assert len(words) == 1 and read(firm, ref)["title"] in words[0] and answer in words[0]
    assert not firm.db.items.find_one({"kind": "notice", "assignee": AGENT})


def test_the_outcome_words_are_the_agencies_and_the_ids_stay(firm):
    rt = firm.record_type("SbirProposal")
    assert rt.field("result")["choices"] == ["selected", "not-selected", "withdrawn"]
    assert rt.state_label("released") == "Submitted"       # the document's released is a submitted proposal
    src = defs.meaning(OVERLAY / "workflows" / "openteams-sbir-proposal")
    edges = {e["id"]: e for e in src["edge"]}
    assert edges["accept"]["label"] == "Selected for award" and edges["accept"]["to"] == "selected"
    assert edges["reject"]["label"] == "Not selected" and edges["reject"]["to"] == "not-selected"
    states = {s["id"]: s["label"] for s in src["state"]}
    assert states["selected"] == "Selected for award" and states["not-selected"] == "Not selected" and states["released"] == "Submitted"
    assert states["discarded"] == "Withdrawn" and states["withdrawn-after"] == "Withdrawn after it was submitted"
    # the move dialog reads each automation's title before the person confirms
    titles = {e["id"]: [d["title"] for d in e.get("do", [])] for e in edges.values()}
    for eid in ("withdraw-draft", "withdraw-again", "withdraw-sme", "withdraw-mgmt", "withdraw-submitted"):
        assert "Tell the lead it was withdrawn" in titles[eid]
    for eid in ("accept", "reject"):
        assert "Tell the lead and managers the answer" in titles[eid]
    view = defs.meaning(OVERLAY / "views" / "openteams-sbir-proposals")
    assert "Selected for award" in [w["title"] for w in view["widget"]] and "Accepted" not in [w["title"] for w in view["widget"]]


def test_a_withdrawal_is_asked_for_its_reason(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    assert refused(lambda: decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt"))


def test_a_withdrawal_asks_its_reason_alone_and_the_other_ways_on_keep_their_note(firm, web):
    """Walk 4: the withdraw dialog asked "Why it is withdrawn *" and a "Note" below it; a person who wrote the reason
    in the Note was stopped by the empty required box. A withdrawal asks one box, its reason."""
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    tok = token(firm, "ethan")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "read")
    page = lambda o: call(web, "GET", f"/items/{iid}/answer?outcome={o}", tok)[1]   # noqa: E731
    withdraw = page("withdraw-draft")
    assert 'name="reason"' in withdraw and 'name="comment"' not in withdraw, withdraw
    assert 'name="comment"' in page("keep") and 'name="comment"' in page("drop")
    keep_application(firm, "DEMO-C01-01")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "sme")
    assert 'name="comment"' not in page("withdraw-sme") and 'name="comment"' in page("to-management")


def test_the_sbir_steps_offer_every_way_on_though_the_record_refuses_the_type_s_own_moves_to_a_person(firm):
    """Walk 2 blockers: the type's own moves to Released, Review and Discarded are only its workflow's (Release with its package,
    Send for review, Discard draft), so the record's list refuses them for a person; that refusal hid the workflow's own edges to
    the same states and was printed into the step's words. The edge's own move is asked, not another move to the same state:
    the SME's draft decision (Keep, Ask for another draft, Drop, Withdraw), the lead's Accept and Reject at Assigning topics,
    and the SME's Send to management and Withdraw at SME review are all there, and the strip says nothing of "only its workflow"."""
    from nova.web.server import App
    app = App(firm, dev=False)

    def strip(ref, who):
        page = str(app.page_record({"me": firm.member(who), "query": {}, "path": f"/records/{ref}"}, *ref.split("/", 1)))
        return page.split('class="wf-strip"', 1)[1].split("</section>", 1)[0]

    def offered(ref, who, wf, step, outcomes):
        iid = item_for(firm, run_of(firm, ref, wf, status="running"), step)
        text = strip(ref, who)
        for outcome in outcomes:
            assert f'href="/items/{iid}/answer?outcome={outcome}' in text or f'href="/items/{iid}/decide?outcome={outcome}' in text, \
                (outcome, text)
        assert "only its workflow moves" not in text and "Discard draft" not in text and "Release with its package" not in text, text

    batch = kept(firm)                                                       # the lead at Assigning topics
    offered(batch, "priya", "openteams-sbir-batch", "assign", ("accept", "reject-all"))
    assign_topics(firm, batch, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    accept(firm, batch)
    run_all_local(firm, log=quiet)
    ref = pref(firm, "DEMO-C01-01")                                          # the SME deciding on the draft
    offered(ref, "ethan", "openteams-sbir-proposal", "read", ("keep", "redraft", "drop", "withdraw-draft"))
    keep_application(firm, "DEMO-C01-01")                                    # and at SME review
    offered(ref, "ethan", "openteams-sbir-proposal", "sme", ("to-management", "withdraw-sme"))


def test_work_given_and_not_yet_taken_offers_no_give_it_back_until_it_is_taken(firm, web):
    """Walk 4: under the analyst agent's draft, the SME's step given to them ("given, not yet taken") offered "Give it
    back", which only a taken step can be (``Engine.release``): pressing it failed. It is offered once they take it."""
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "read")
    tok = token(firm, "ethan")
    assert firm.engine.item(iid)["status"] == "open"
    assert f'action="/items/{iid}/release"' not in call(web, "GET", f"/records/{ref}", tok)[1]
    firm.engine.claim(firm.member("ethan"), iid)
    assert f'action="/items/{iid}/release"' in call(web, "GET", f"/records/{ref}", tok)[1]


def test_the_due_dates_come_from_the_topic_s_closing_date(firm):
    proposed(firm)
    ref = keep_application(firm, "DEMO-C01-01")
    close = date.fromisoformat(read(firm, ref)["close_date"])
    local = lambda stamp: datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(firm.engine.zone()).date()   # noqa: E731
    sme = firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal"), "sme"))
    assert local(sme["due_at"]) == close - timedelta(days=10)
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    manage = firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal"), "manage"))
    assert local(manage["due_at"]) == close - timedelta(days=3)


# --------------------------------------------------------------------------------- an agent that is not a web agent
def test_an_agent_not_listed_in_internet_agents_is_refused_the_steps_and_not_routed_them(firm, monkeypatch):
    ref = opened(firm)
    monkeypatch.setattr(firm.pack, "internet", {**firm.pack.internet, "agents": []})
    agent = firm.member(AGENT)
    assert not firm.is_web_agent(agent)
    run = run_of(firm, ref, "openteams-sbir-batch")
    item = firm.db.items.find_one({"run_id": run["id"], "step_id": "review"})
    ok, why = firm.engine.eligibility(agent, item)
    assert not ok and "reads words written outside the organization" in why and "only one with internet access" in why
    step = firm.workflow(run["workflow_id"], run["version"])[0].step("review")
    assert not firm.engine.agents_could(step) and web_access.plain_barred(firm, agent, step)
    with pytest.raises(Denied, match="reads words written outside the organization"):
        firm.engine.claim(agent, item["id"])
    assert web_access.plain_barred(firm, firm.member("priya"), step) is None                        # people are not affected
    assert run_all_local(firm, log=quiet) == 0 and firm.db.items.get(item["id"])["status"] == "open"


def test_a_workflow_that_lets_the_agent_s_draft_write_before_a_person_decides_is_refused(firm):
    data = defs.meaning(OVERLAY / "workflows" / "openteams-sbir-batch")
    firm.check_workflow(remarks.dumps(data))

    def refused_after(change):
        changed = json.loads(json.dumps(data))
        change(changed)
        return refused(lambda: firm.check_workflow(remarks.dumps(changed)), workflows.DefinitionError)

    def agent_decides(d):    # the person's decision is no longer a person's alone
        look = next(w for st in d["state"] for w in st.get("work", []) if w.get("persons_only") and w.get("skill") == "openteams-sbir-review")
        look.pop("persons_only"), look.pop("assign_to")
        # who takes its work is who may take the exits out of its state: the analyst agent is given those three
        firm.authz.write([(f"exit:openteams-sbir-batch/{e}", "taker", "group:sbir-analyst#member") for e in ("keep", "redraft", "drop")])
        firm._defs.pop(("exit takers",), None)

    def agent_edge_saves(d):    # the agent's edge saves something
        edge = next(e for e in d["edge"] if e["id"] == "drafted")
        edge["do"] = [{"id": "w", "action": "record.update", "params": {"ref": "{{run.record}}", "set": {"outcome": "{{review.title}}"}}}]

    def leads_to_a_status(d):    # the state it leads to is a status of the batch: finishing the agent's work would move the record
        next(e for e in d["edge"] if e["from"] == "drafting" and e["to"] == "to-keep")["to"] = "under-review"

    assert refused_after(agent_decides)
    assert refused_after(agent_edge_saves)
    assert refused_after(leads_to_a_status)


def test_a_decision_s_dialog_tells_what_follows_from_where_the_record_is_and_no_further_back(firm, web):
    """Management review's dialogs say the edge out of it: the note and the move to SME review, then the SME's work there,
    or the submission and the move to Submitted, then the SME's recording the answer. Not the move into management review
    (the SME's edge, whose outcome the run still holds) and not management's own step again, and no one is asked to pick
    themselves for it."""
    released_submission_template(firm)       # with its package: the submission goes to a document controller
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    iid = item_for(firm, run, "manage")
    tok = token(firm, "daniel")
    asked = lambda dlg: re.findall(r"Who does [^<*]*", dlg)
    code, dlg = call(web, "GET", f"/items/{iid}/decide?outcome=send-back", tok)
    assert code == 200
    assert re.findall(r"<li>(.*?)</li>", dlg) == ["Write the note as a comment on the proposal", "Write who sent it back", "Move to SME review",
                                                  "Write the proposal&#x27;s package, then send it to management"]
    assert asked(dlg) == []                                  # the SME is given it (assign_to), management picks no one
    code, dlg = call(web, "GET", f"/items/{iid}/decide?outcome=submitted", tok)
    steps = re.findall(r"<li>(.*?)</li>", dlg)      # the confirmation is written down, the package goes to a controller picked by name
    assert steps[0] == "Write down the portal&#x27;s confirmation and who submitted it"
    assert steps[-1] == "Take the proposal&#x27;s package of documents for review"
    assert len(asked(dlg)) == 1
    # N6: the confirmation is the comment, so the dialog marks it required and says what it is for, as the step's own say_why does
    assert re.search(r"<label>Comment <span class=\"req\"[^>]*>\*</span><textarea name=\"comment\" rows=\"3\" required>", dlg), dlg
    assert "Required: give the confirmation the agency&#x27;s portal showed." in dlg
    assert "Required: say why." in call(web, "GET", f"/items/{iid}/decide?outcome=send-back", tok)[1]   # a send-back still says why
    follows = lambda o: [s.id for s in firm.engine.outcome_follows(run, firm.workflow("openteams-sbir-proposal")[0].step("manage"), o)]
    assert "send-back--to" not in follows("submitted") and "to-management--to" not in follows("send-back")


def test_the_dialogs_of_the_answer_and_of_a_withdrawal_list_the_telling_in_the_agency_s_words(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "answer")
    tok = token(firm, "ethan")
    lis = lambda o: re.findall(r"<li>(.*?)</li>", call(web, "GET", f"/items/{iid}/answer?outcome={o}", tok)[1])
    assert lis("accept") == ["Write down the answer", "Tell the lead and managers the answer", "Move to Selected for award"]
    assert lis("reject") == ["Write down the answer", "Tell the lead and managers the answer", "Move to Not selected"]
    assert lis("withdraw-submitted") == ["Say why it was withdrawn", "Withdraw its document package and close the work on it",
                                         "Tell the lead it was withdrawn", "Move to Withdrawn after it was submitted"]


def test_a_send_back_starts_no_new_pass_so_the_proposal_is_picked_from_its_batch_once(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    moves = firm.record_activity(firm.member("priya"), ref)
    assert [(m["label"], m["to"]) for m in moves if m["edge"] == "start"] == [("Picked from a batch", "open")]   # entered once
    assert len({m["run"] for m in moves}) == 1                                                  # one run, gone back round
    assert [(m["label"], m["to"]) for m in moves if m["edge"] == "send-back"] == [("Send back to the SME", "sme-review")]
    page = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    assert "Picked from a batch" not in page.split('id="activity"', 1)[-1].split("</section>", 1)[0]   # "After ..."
    labels = [m["label"] for st in firm.record_journey(firm.member("priya"), ref)["stages"] for m in st["moves"]]
    assert labels.count("Picked from a batch") == 1 and "Send back to the SME" in labels and "Sent back to the SME" not in labels


def test_a_send_back_note_is_a_comment_on_the_proposal(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    assert "Sent back to the SME: The work plan has no test step; add one." in call(web, "GET", f"/records/{ref}", token(firm, "ethan"))[1]


def test_history_tells_a_send_back_as_the_move_to_sme_review_and_the_work_done_there_after_it(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    stages = firm.record_journey(firm.member("priya"), ref)["stages"]
    labels = [m["label"] for st in stages for m in st["moves"] if m["label"]]
    assert labels == ["Picked from a batch", "Drafted", "Keep it", "Send to management", "Send back to the SME", "Send to management"]
    assert [st["state"] for st in stages][-3:] == ["review", "sme-review", "review"]    # back to SME review, no draft between
    page = call(web, "GET", f"/records/{ref}/journey", token(firm, "priya"))[1]
    last = page.split("Send back to the SME", 1)[1]
    assert last.index("Write the proposal&#x27;s package, then send it to management") < last.index("Send to management")


def test_a_moves_note_is_in_history_under_the_move_and_on_the_work_it_hands_on(firm, web):
    proposed(firm)
    ref = keep_application(firm, "DEMO-C01-01")
    words = "Ready for a look. I named the Phase I analysis; team and budget still to confirm."
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"}, comment=words)
    assert not comments_on(firm, ref)                                                        # a note, not a comment
    (move,) = [m for st in firm.record_journey(firm.member("priya"), ref)["stages"] for m in st["moves"]
               if m["label"] == "Send to management"]
    assert move["note"]["text"] == words and move["note"]["by"]["id"] == "ethan"
    # History, under that move's line, says who wrote it
    page = call(web, "GET", f"/records/{ref}/journey", token(firm, "priya"))[1]
    note = re.search(r'<p class="jr-handnote small">(.*?)</p>', page, re.S).group(1)
    assert words in note and "Ethan" in note
    assert page.index("Send to management") < page.index(words)
    # the work of the person it goes to says it
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    item = firm.db.items.get(item_for(firm, run, "manage"))
    assert item["assignee"] == "daniel" and item["note"].startswith("Note from ") and item["note"].endswith(f": {words}")
    assert "Ethan" in item["note"]
    mine = call(web, "GET", f"/items/{item['id']}", token(firm, "daniel"))[1]
    assert f"Note from " in mine and words in mine and "Note: Note from" not in mine
    assert words in call(web, "GET", f"/records/{ref}", token(firm, "daniel"))[1]               # on the record's page too
    # the manager's send-back note is the move's Note: it is on the SME's next work, and the next pass keeps the chain
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Add a test step.")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    back = firm.db.items.get(item_for(firm, run, "sme"))["note"]
    assert back.startswith("Note from ") and back.endswith(": Add a test step.") and "Daniel" in back
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"}, comment="Added it.")
    item = firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "manage"))
    assert item["note"].endswith(": Added it.") and "Ethan" in item["note"]
    assert [c["body"] for c in comments_on(firm, ref)] == ["Sent back to the SME: Add a test step."]   # still only the workflow's own


# ------------------------------------------------------------------------------ the package is released with the proposal
def test_submitting_a_proposal_asks_for_the_confirmation_and_a_controller_and_it_is_submitted_once_its_package_is_released(firm):
    from nova import schema
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    docs = [f"Document/{d['id']}" for d in firm.records.search("Document", limit=None) if schema.ref_of(d.get("owned_by") or {}) == pkg]
    assert docs and read(firm, pkg)["status"] == "drafting" and all(read(firm, d)["status"] == "draft" for d in docs)
    wf = "openteams-sbir-proposal"
    run = run_of(firm, ref, wf, status="running")
    gate = item_for(firm, run, "manage")
    assert refused(lambda: firm.engine.decide(firm.member("daniel"), gate, "submitted", ""))                          # the portal's confirmation is asked for
    firm.engine.decide(firm.member("daniel"), gate, "submitted", "CONF-DEMO-1", assign={f"{wf}/take": "priya"})
    p = read(firm, ref)
    assert p["status"] == "review" and stop(firm, ref) == "to-controller" and p["confirmation"] == "CONF-DEMO-1" and not p.get("submitted_on")   # not Submitted yet
    assert read(firm, pkg)["status"] == "drafting"
    take = firm.db.items.get(item_for(firm, run_of(firm, ref, wf, status="running"), "take"))
    assert take["assignee"] == "priya"                                                                              # the controller picked by name
    assert refused(lambda: decide(firm, "chloe", ref, wf, "take", "taken"), Exception)                                 # another SME is no controller
    decide(firm, "priya", ref, wf, "take", "taken")
    assert read(firm, pkg)["status"] == "review" and read(firm, pkg)["approver"] == "priya" and stop(firm, ref) == "package-review"
    assert said_by_proposal(firm, ref, "release-package").startswith("Sent the proposal's package")
    approve = firm.db.items.get(item_for(firm, run_of(firm, pkg, "dms-package", status="running"), "approve"))
    assert approve["assignee"] == "priya"                                                                           # its approval is the picked controller's
    assert read(firm, ref)["status"] == "review"                                                                    # still not Submitted: its package is not released
    firm.engine.decide(firm.member("priya"), approve["id"], "approve", "Looks complete.")
    assert read(firm, pkg)["status"] == "released" and all(read(firm, d)["status"] == "released" for d in docs)
    p = read(firm, ref)
    assert p["status"] == "released" and stop(firm, ref) == "released" and p["submitted_on"] == firm.engine.now().date().isoformat()   # Submitted by its package's release
    assert signed_meanings(firm, ref)[-1][0] == "daniel" and "approve this proposal" in signed_meanings(firm, ref)[-1][1]


def said_by_proposal(h, ref: str, step: str) -> str:
    got = [e["data"]["output"]["summary"] for e in h.db.events.find({"run_id": run_of(h, ref, "openteams-sbir-proposal")["id"], "action": "action.ran"})
           if e["data"].get("step") == step]
    assert got, f"{step} did not run"
    return got[0]


def test_a_proposal_with_no_package_is_still_submitted_and_says_nothing_was_sent(firm):
    """Released at submission all the same, and said on its page: a comment by the manager who submitted it, naming its SME, as a
    note sent back is (the answer alone was seen by nobody)."""
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    assert not read(firm, ref).get("package") and not comments_on(firm, ref)
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    assert read(firm, ref)["status"] == "released" and read(firm, ref)["submitted_on"]
    assert said_by_proposal(firm, ref, "no-package").startswith("The proposal has no package of documents")
    (c,) = comments_on(firm, ref)
    assert c["by"] == "daniel" and c["mentions"] == ["ethan"]
    assert c["body"] == ("Submitted and released without its documents: The proposal has no package of documents: nothing was sent for "
                         "release with it. @ethan")
    from nova.live import live_of
    for who in ("daniel", "ethan"):                                       # both see it on the proposal's page
        assert [x["id"] for x in live_of(firm).comments(firm.member(who), ref)] == [c["id"]]
    assert firm.db.events.find_one({"action": "mention.created", "subject": ref, "data.who": "ethan"})   # and the SME is told


def test_a_proposal_whose_package_is_sent_has_no_note_on_its_page(firm):
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    submit(firm, ref)
    assert said_by_proposal(firm, ref, "release-package").startswith("Sent the proposal's package") and not comments_on(firm, ref)


def test_a_hand_discard_of_a_proposal_in_the_middle_of_its_run_is_refused_because_a_withdrawal_is_a_decision_with_a_reason(firm):
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = pref(firm, "DEMO-C01-01")
    ethan = firm.member("ethan")
    assert refused(lambda: firm.update_record(ethan, ref, {"status": "discarded"}), Exception)       # no reason: refused
    assert read(firm, ref)["status"] == "draft" and run_of(firm, ref, "openteams-sbir-proposal")["status"] == "running"
    assert refused(lambda: firm.update_record(ethan, ref, {"withdrawn_reason": "Not for us."}), Exception)   # the reason is the workflow's to write
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not for us.")      # the way to withdraw: a decision
    assert read(firm, ref)["status"] == "discarded" and read(firm, ref)["discarded_because"] == "Not for us."


def test_withdrawing_with_a_reason_of_only_spaces_is_refused_before_anything_runs(firm):
    """The move to discarded needs a reason, and the edge writes it from the answer: spaces say nothing, so the dialog
    refuses it in words, and none of the edge's automations (the note in the Word file, the package, telling the lead)
    has run: the proposal is where it was and the run is not stuck."""
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = pref(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    item = item_for(firm, run, "read")
    said = refused(lambda: firm.engine.complete(firm.member("ethan"), item,
                                                 {"outcome": "withdraw-draft", "reason": "   "}))
    assert " ".join(said) == "Why it is withdrawn is required"      # a refusal in plain words: what is missing, and nothing the engine says
    now = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    assert read(firm, ref)["status"] == "draft"
    assert now["steps"]["unkept-draft"]["state"] == "pending"
    assert not [s for s, v in now["steps"].items() if v["state"] == "failed"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not for us.")
    assert read(firm, ref)["status"] == "discarded"


# ------------------------------------------------------------------ a submitted proposal never waits for ever on its package
WF = "openteams-sbir-proposal"


def _submitted(h, controller="priya", fielded=False):
    """The proposal for DEMO-C01-01 (Ethan's, with a package) submitted by management and waiting With document control."""
    (fielded_submission_template if fielded else released_submission_template)(h)
    proposed(h, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(h, "DEMO-C01-01")
    pkg = schema.ref_of(read(h, ref)["package"])
    if fielded:
        h.pack.actions["dms.fill-package"](h.engine, {"id": "run-fill", "workflow_id": "dms-document-fill", "record": pkg, "started_by": "ethan"}, None, {
            "package": pkg, "said": "Filled by Ethan", "values": {"pi_name": "Ethan", "rate": 150, "start": "2027-02-01", "agency": "Example agency (invented)"}},
            h.member("ethan"))
    decide(h, "daniel", ref, WF, "manage", "submitted", confirmation="CONF-DEMO-1", assign={f"{WF}/take": controller})
    assert stop(h, ref) == "to-controller"
    return ref, pkg


def _open_fix(h, ref):
    return [i for i in open_work_about(h, [ref]) if i.get("step_id") == "fix"]


def test_a_package_the_controller_returns_gives_the_sme_a_task_on_the_proposal_and_sending_it_again_puts_it_back_in_review(firm):
    ref, pkg = _submitted(firm)
    decide(firm, "priya", ref, WF, "take", "taken")
    assert stop(firm, ref) == "package-review" and read(firm, pkg)["status"] == "review"
    run = run_of(firm, pkg, "dms-package", status="running")
    firm.engine.decide(firm.member("priya"), item_for(firm, run, "approve"), "return", "The cost table needs a rate.")
    assert read(firm, pkg)["status"] == "drafting"
    assert stop(firm, ref) == "package-fix" and read(firm, ref)["status"] == "review"       # never "Package in review" while it is not
    (task,) = _open_fix(firm, ref)
    assert task["assignee"] == "ethan" and firm.workflow(WF)[0].step("fix").title == "Fix the package and send it again"
    assert any("The cost table needs a rate." in c["body"] and "@ethan" in c["body"] for c in comments_on(firm, ref))
    decide(firm, "ethan", ref, WF, "fix", "resend")
    assert read(firm, pkg)["status"] == "review" and stop(firm, ref) == "package-review" and not _open_fix(firm, ref)


def test_a_move_to_review_the_package_refuses_gives_the_sme_a_task_and_the_proposal_does_not_say_it_is_in_review(firm, monkeypatch):
    ref, pkg = _submitted(firm, fielded=True)
    cover = package_docs(firm, pkg)["Cover sheet"]
    lib = next(m for m in firm.pack.modules if m.id == "dms").module.lib
    real = firm.pack.checks["dms.package-filled"]
    emptied = lambda record, hub, record_type=None: [f"{hub.key_of(cover)} Cover sheet: Principal investigator (marked {REQUIRES})"]   # noqa: E731
    monkeypatch.setitem(firm.pack.checks, "dms.package-filled", emptied)       # a field emptied after the proposal was submitted
    monkeypatch.setattr(lib.package_fields, "check_package_filled", emptied)
    decide(firm, "priya", ref, WF, "take", "taken")
    assert read(firm, pkg)["status"] == "drafting" and "Principal investigator" in read(firm, pkg)["returned_because"]
    assert "It was not sent for review:" not in read(firm, pkg)["returned_because"]
    assert stop(firm, ref) == "package-fix" and len(_open_fix(firm, ref)) == 1 and _open_fix(firm, ref)[0]["assignee"] == "ethan"
    assert refused(lambda: decide(firm, "ethan", ref, WF, "fix", "resend"))                      # still a field to fill: sending it again is refused
    monkeypatch.setitem(firm.pack.checks, "dms.package-filled", real)
    monkeypatch.setattr(lib.package_fields, "check_package_filled", real)
    decide(firm, "ethan", ref, WF, "fix", "resend")
    assert read(firm, pkg)["status"] == "review" and stop(firm, ref) == "package-review"


def test_a_package_refused_at_send_is_said_to_the_sme_as_one_sentence_and_its_resend_refusal_says_what_is_true(firm, monkeypatch):
    ref, pkg = _submitted(firm, fielded=True)
    cover, cost = package_docs(firm, pkg)["Cover sheet"], package_docs(firm, pkg)["Cost workbook"]
    lib = next(m for m in firm.pack.modules if m.id == "dms").module.lib
    left = [(cover, read(firm, cover), [{"key": "pi_name", "title": "Principal investigator", "state": "marked"}]),
            (cost, read(firm, cost), [{"key": "rate", "title": "Rate", "state": "empty"}, {"key": "start", "title": "Start", "state": "empty"}])]
    monkeypatch.setattr(lib.package_fields, "still_to_fill", lambda hub, p: left)           # fields emptied after the proposal was submitted
    decide(firm, "priya", ref, WF, "take", "taken")
    why = read(firm, pkg)["returned_because"]
    assert why.startswith(f"Every field of every document in {firm.key_of(pkg)} must be filled") and why.count(":") == 1
    assert f"Principal investigator (marked {REQUIRES}) in {firm.key_of(cover)} Cover sheet" in why and "…" not in why and len(why) > 300
    (said,) = [c["body"] for c in comments_on(firm, ref) if "fix and send again" in c["body"]]
    assert said.startswith("The package of documents is back with the SME to fix and send again. Every field of every document")
    assert said.count(":") == 1 and "@ethan" in said and "It was not sent for review" not in said     # one list, no nested leads
    why_not = " ".join(refused(lambda: decide(firm, "ethan", ref, WF, "fix", "resend")))
    assert "not sent for review again" in why_not and "not submitted" not in why_not          # management had already submitted it


def test_the_controller_who_sends_a_package_for_review_is_warned_of_the_fields_left_as_the_sme_is(firm):
    fielded_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    wf = firm.workflow("openteams-sbir-proposal")[0]
    for step in ("sme", "manage", "take", "fix"):
        assert wf.step(step).warn == "dms-package-left", step                               # the one generic warning, on every sender's step
    lines = firm.engine.warnings(firm.member("priya"), run, wf.step("take"))
    assert lines and " left to fill in 2 documents" in lines[0] and "Principal investigator" in " ".join(lines)


def test_a_package_withdrawn_by_document_control_ends_the_proposal_with_its_reason_and_tells_the_lead(firm):
    ref, pkg = _submitted(firm)
    decide(firm, "priya", ref, WF, "take", "taken")
    why = "The agency changed the topic."
    firm.pack.actions["dms.withdraw-package"](firm.engine, {"id": "run-w", "workflow_id": WF, "record": pkg}, None, {"package": pkg, "reason": why}, firm.member("priya"))
    assert read(firm, pkg)["status"] == "withdrawn"
    p = read(firm, ref)
    assert p["status"] == "discarded" and p["withdrawn_reason"] == why and run_of(firm, ref, WF)["status"] == "completed"
    told = [i for i in firm.db.items.find({"kind": "notice", "assignee": "priya"}) if why in str(i.get("title"))]
    assert told


def test_withdrawing_a_submitted_proposal_is_offered_only_once_management_submitted_it(firm):
    """The proposal is in review (its status) while management reads it too: the late withdrawal, for a proposal already submitted, is
    not offered there, only after the portal's confirmation was written by the submit."""
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    wf = firm.workflow("openteams-sbir-withdraw-late")[0]
    assert read(firm, ref)["status"] == "review" and stop(firm, ref) == "review"
    assert firm.engine.where_refusal(wf, ref)                                                  # management has not submitted it yet
    decide(firm, "daniel", ref, WF, "manage", "submitted", confirmation="CONF-DEMO-1", assign={f"{WF}/take": "priya"})
    assert firm.engine.where_refusal(wf, ref) is None                                          # submitted: offered while it waits on its package


@pytest.mark.parametrize("stage", ["to-controller", "package-review", "package-fix"])
def test_management_or_the_lead_may_withdraw_a_submitted_proposal_with_a_reason_that_becomes_a_comment(firm, stage):
    ref, pkg = _submitted(firm)
    if stage != "to-controller":
        decide(firm, "priya", ref, WF, "take", "taken")
    if stage == "package-fix":
        firm.engine.decide(firm.member("priya"), item_for(firm, run_of(firm, pkg, "dms-package", status="running"), "approve"), "return", "Fix the rate.")
    assert stop(firm, ref) == stage
    start = lambda who, reason: firm.engine.start(firm.member(who), "openteams-sbir-withdraw-late", record=ref, inputs={"reason": reason})   # noqa: E731
    assert refused(lambda: start("ethan", "Not wanted."), Exception)                              # an SME is neither management nor a lead
    assert refused(lambda: start("daniel", ""), Exception)                                         # a reason is required
    start("sophie" if stage == "package-review" else "daniel", "The team has no capacity this month.")
    p = read(firm, ref)
    assert p["status"] == "discarded" and p["withdrawn_reason"] == "The team has no capacity this month."
    assert read(firm, pkg)["status"] == "withdrawn" and read(firm, pkg)["withdrawn_because"] == p["withdrawn_reason"]
    assert any("Withdrawn: The team has no capacity this month." in c["body"] for c in comments_on(firm, ref))
    assert not [i for i in open_work_about(firm, [ref, pkg])]


def test_a_controller_who_wrote_the_package_cannot_take_it_and_the_note_taken_with_it_is_a_comment_on_the_package_by_them(firm):
    ref, pkg = _submitted(firm, fielded=True)                          # Ethan filled the package's fields: he wrote it
    take = firm.workflow(WF)[0].step("take")
    assert "record.package.editors" in take.not_by
    assert "wrote" in firm.not_by_refusal(take.not_by, firm.member("ethan"), ref, read(firm, ref))
    assert not firm.not_by_refusal(take.not_by, firm.member("priya"), ref, read(firm, ref))     # a controller who wrote none of it may
    decide(firm, "priya", ref, WF, "take", "taken", note="Please check the rates first.")
    assert read(firm, pkg)["status"] == "review" and read(firm, pkg)["approver"] == "priya"
    assert [(c["by"], c["body"]) for c in comments_on(firm, pkg)] == [("priya", "Please check the rates first.")]


def test_a_field_nova_filled_loses_its_filled_from_mark_once_a_person_writes_different_words_in_it(firm):
    fielded_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    cover = package_docs(firm, pkg)["Cover sheet"]
    lib = next(m for m in firm.pack.modules if m.id == "dms").module.lib
    held = lib.package_fields.prefilled_of(read(firm, cover))
    assert "proposal_key" in held and held["proposal_key"]                                # Nova filled it when the package was made
    doc = read(firm, cover)
    data = firm.db.get_file(doc["file"]["blob"])[0]
    pf = lib.package_fields
    assert pf.unmark_written(doc, data, {"pi_name": "Ethan"}) is None                       # a field Nova did not fill: nothing to clear
    now = lib.templates._held_words(data)["proposal_key"]
    assert pf.unmark_written(doc, data, {"proposal_key": now}) is None
    text = pf.unmark_written(doc, data, {"proposal_key": "SBIR-OTHER-1"})                    # different words: it is the person's now
    assert text is not None and "proposal_key" not in pf.prefilled_of({"prefilled": text}) and "topic_number" in pf.prefilled_of({"prefilled": text})
    assert "proposal_key" in pf.still_prefilled(doc, data)                                   # words unchanged in the file: still marked

"""On the types of ``test_owner`` (a project, its epics, stories and bugs, and a journal's entries): the owner a code or a
choice comes from (``owner_scope``), what a workflow's ``where`` reads of it (``scope``), and what a change of owner
or of the owner's workflow hands over: only the records that follow it and have another workflow to go to."""

import pytest

from conftest import M
from nova.hub import Invalid
from wf_lists import give_lists
from test_owner import do, make, owned, project, ref, running, tree, under  # noqa: F401 - the fixture

QUAY_ONLY = '''id = "quay-only"
title = "Quay only"
record = "Bug"
[trigger]
where = "scope.code == 'QUAY'"
[start]
label = "Go"
[[start.do]]
id = "note"
title = "Note it"
action = "record.update"
[start.do.params]
set = { notes = "looked at" }
'''


def test_the_owner_that_gives_a_code_or_a_choice_is_the_nearest_up_the_chain_that_has_one(owned):
    h = owned
    proj, epic, story, sub, bug = tree(h, workflow="issue-review")
    got = h.owner_scope(h.records.read("Subtask", sub["id"]), None)       # the code: the project's, two owners up
    assert got[0] == ref(proj) and got[1]["code"] == "NOVA" and got[2].id == "Project"
    assert h.owner_scope(h.records.read("Story", story["id"]), "workflow")[0] == ref(proj)   # the choice: the same
    assert h.owner_scope(h.records.read("Bug", bug["id"]), None)[0] == ref(proj)
    # none is found: the owners have no such field, or the record has no owner at all
    assert h.owner_scope(h.records.read("Subtask", sub["id"]), "no-such-field") is None
    journal = make(h, "Journal", {"name": "Log"})
    entry = make(h, "Entry", {"title": "Launched", **under(journal)})
    assert h.owner_scope(h.records.read("Entry", entry["id"]), None) is None     # a journal has no code to give
    assert h.owner_scope(h.records.read("Project", proj["id"]), None) is None    # a project has no owner
    assert h.owner_scope(None, None) is None


def test_what_a_workflow_where_reads_as_scope_is_the_record_its_code_comes_from_not_the_one_that_owns_it(owned):
    h = owned
    una = M(h, "una")
    quay = project(h, "Quay", "QUAY")
    nova = project(h, "Harbour", "NOVA")
    h.approve_workflow(M(h, "finn"), "quay-only", h.propose_workflow(una, QUAY_ONLY, "quay")["version"])
    give_lists(h, "quay-only", una, M(h, "finn"), start=["yard-lead"])
    epic_q, epic_n = (make(h, "Epic", {"title": "Epic", **under(p)}) for p in (quay, nova))
    story_q, story_n = (make(h, "Story", {"title": "Story", **under(e)}) for e in (epic_q, epic_n))
    bug_q = make(h, "Bug", {"title": "Bug", **under(quay)})
    ctx = h.engine.where_context(h.records.read("Story", story_q["id"]))
    assert ctx["scope"]["id"] == quay["id"] and ctx["scope"]["code"] == "QUAY"   # the project, not the epic between
    assert ctx["record"]["id"] == story_q["id"] and ctx["run"]["today"]
    assert h.engine.where_context(h.records.read("Epic", epic_n["id"]))["scope"]["code"] == "NOVA"
    assert h.engine.where_context(h.records.read("Project", nova["id"]))["scope"] == {}   # a type keyed from no one
    assert h.engine.start(una, "quay-only", record=ref(bug_q))["record"] == ref(bug_q)
    bug_n = make(h, "Bug", {"title": "Bug", **under(nova)})
    with pytest.raises(Invalid, match="Quay only is not for this bug as it is now"):
        h.engine.start(una, "quay-only", record=ref(bug_n))
    assert not h.db.runs.find_one({"workflow_id": "quay-only", "record": ref(bug_n)})


def test_moving_an_epic_to_a_project_that_chooses_the_same_workflow_hands_over_nothing(owned):
    h = owned
    proj, epic, story, sub, bug = tree(h, workflow="issue-simple")
    quay = project(h, "Quay", "QUAY", "issue-simple")
    before = {r["id"] for r in h.db.runs.find({"record": ref(story), "status": "running"})}
    h.update_record(M(h, "una"), ref(epic), under(quay))
    assert h.owner_chain(h.records.read("Story", story["id"])) == [ref(epic), ref(quay)]
    assert {r["id"] for r in h.db.runs.find({"record": ref(story), "status": "running"})} == before   # the same run goes on
    assert running(h, ref(story)) == "issue-simple" and running(h, ref(sub)) == "issue-simple"
    assert not h.db.events.exists({"action": "record.handed_over"})


def test_a_project_that_changes_its_workflow_leaves_a_story_that_is_done_where_it_is(owned):
    h = owned
    proj, epic, story, sub, bug = tree(h, workflow="issue-simple")
    do(h, ref(story), "begin")
    do(h, ref(story), "finish")
    assert h.records.read("Story", story["id"])["status"] == "done"      # final: no work changes it any more
    h.update_record(M(h, "una"), ref(proj), {"workflow": "issue-review"})
    handed = {e["subject"] for e in h.db.events.find({"action": "record.handed_over"})}
    assert handed == {ref(sub), ref(bug)}                               # those still open are handed over, the story is not
    assert h.records.read("Story", story["id"])["meta"].get("workflow") != "issue-review"
    assert h.records.read("Story", story["id"])["status"] == "done"

"""The tracker organization (tests/packs/tracker): it loads with no module, keeps a private project to its members,
keys an issue by its project's code through its owners, walks a project's issues by the workflow the project chooses,
and its scripts (the epic's draft and close checks, the sprint's carry) do what its workflows name."""

import pytest

from conftest import quiet
from nova.agents.runner import run_all_local
from nova.hub import Denied
from tracker import (begin_epic, do, finish, firm, issue, open_work, project, refused, run_of, seen, sprint,  # noqa: F401
                     sprint_work, state, under, walled, worker)


def test_the_organization_loads_on_the_base_alone_with_its_own_definitions_and_people(firm):
    assert firm.installed_modules() == []
    rts = firm.record_types()
    assert {"Project", "Issue", "Epic", "Story", "Bug", "ProjectTask", "Subtask", "Component", "Release", "Sprint",
            "WorkLog"} <= set(rts)
    assert rts["Issue"].abstract and rts["ProjectTask"].label == "Task"
    assert rts["Project"].field("workflow")["choices"] == ["tracker-simple", "tracker-review"]
    assert rts["Issue"].workflow["from"] == "owned_by.workflow" and rts["Epic"].workflow["id"] == "tracker-epic"
    for wid in ("tracker-simple", "tracker-review", "tracker-epic", "tracker-sprint", "tracker-log-hours", "tracker-due"):
        assert firm.workflow(wid) is not None, wid
    assert {m: sorted(firm.member(m).get("roles") or []) for m in ("lee", "kim", "ana", "pat")} == {
        "lee": ["tracker-lead", "tracker-member", "tracker-owner"], "kim": ["tracker-member"],
        "ana": ["tracker-member"], "pat": []}


def test_a_private_project_is_seen_only_by_its_members(firm, walled):
    ana, kim, lee, pat = (firm.member(m) for m in ("ana", "kim", "lee", "pat"))
    for who in (lee, kim):
        assert seen(firm, who, "Project") == ["Project OPN", "Project SEC"]
        assert seen(firm, who, "Issue") == ["Issue in opn", "Issue in sec"]
    assert seen(firm, ana, "Project") == ["Project OPN"]
    for kind in ("Issue", "Component", "Release", "Sprint"):
        assert len(seen(firm, ana, kind)) == 1, kind
    with pytest.raises(Denied):
        firm.read_record(ana, walled["sec_issue"])
    assert seen(firm, pat, "Project") == ["Project OPN", "Project SEC"]  # tracker-admin sees past the wall


def test_an_issue_is_keyed_by_its_project_s_code_through_its_owners(firm):
    lee = firm.member("lee")
    web, ops = project(firm, lee, "WEB"), project(firm, lee, "OPS")
    epic = issue(firm, lee, web, "Checkout", kind="Epic")
    story = under(firm, lee, web, epic, "Pay by card")
    sub = under(firm, lee, web, story, "Check the number", kind="Subtask")
    bug = issue(firm, lee, ops, "Crash", kind="Bug")
    assert [firm.key_of(r) for r in (epic, story, sub, bug)] == ["WEB-1", "WEB-2", "WEB-3", "OPS-1"]
    assert firm.owner_chain(firm.records.read(*sub.split("/", 1))) == [story, epic, web]
    assert firm.find_key(lee, "web-3")["ref"] == sub


def test_a_project_s_issues_walk_the_workflow_it_chooses(firm):
    lee, kim = firm.member("lee"), firm.member("kim")
    web, ops = project(firm, lee, "WEB"), project(firm, lee, "OPS", "tracker-review")
    a, b = issue(firm, lee, web, "One", kind="ProjectTask"), issue(firm, lee, ops, "Two", kind="ProjectTask")
    assert (run_of(firm, a)["workflow_id"], run_of(firm, b)["workflow_id"]) == ("tracker-simple", "tracker-review")
    assert open_work(firm, a) == ("begin", None, "tracker-member")
    assert refused(lambda: do(firm, kim, a, "begin", "started")) == ["Who does it is required"]
    finish(firm, kim, a)
    assert state(firm, a) == "done"
    do(firm, kim, b, "begin", "started", assignee="kim")
    do(firm, kim, b, "work", "finished", note="Built", assign={"tracker-review/review": "lee"})
    assert state(firm, b) == "in-review"
    do(firm, lee, b, "review", "approved", comment="Read it")
    assert state(firm, b) == "done"


def test_an_epic_is_drafted_by_its_assistant_made_into_stories_and_closed_only_when_nothing_under_it_is_open(firm):
    """The scripts: the provider and stand-in draft, the draft action writes the rows, the check holds the epic."""
    lee, kim = firm.member("lee"), firm.member("kim")
    web = project(firm, lee, "WEB")
    epic = issue(firm, lee, web, "Checkout", kind="Epic",
                 description="Take a card payment at the till. Keep a cart between visits.")
    from tracker import assistant
    assistant(firm)
    run_all_local(firm, log=quiet)
    assert state(firm, epic) == "reviewing-stories"
    rows = firm.read_record(lee, epic)["breakdown"]
    assert [r["title"] for r in rows] == ["Take a card payment at the till", "Keep a cart between visits"]
    do(firm, lee, epic, "review", "approved", assignee="kim")
    assert state(firm, epic) == "in-progress"
    stories = [c for c in firm.children(lee, epic)]
    assert sorted(s["title"] for s in stories) == sorted(r["title"] for r in rows)
    first = f"Story/{stories[0]['id']}"
    assert refused(lambda: do(firm, kim, epic, "work", "finished", note="All done")) == [
        f"This epic can't be closed yet: 2 issues under it are still open: WEB-2, WEB-3."]
    for s in stories:
        finish(firm, kim, f"Story/{s['id']}")
    do(firm, kim, epic, "work", "finished", note="All done")
    assert state(firm, epic) == "done" and state(firm, first) == "done"
    with pytest.raises(Exception, match="so nothing is put under it"):
        under(firm, lee, web, epic, "Late story")


def test_a_project_has_one_active_sprint_and_completing_one_carries_its_open_issues(firm):
    lee = firm.member("lee")
    web = project(firm, lee, "WEB")
    one, two = sprint(firm, lee, web, "Sprint 1"), sprint(firm, lee, web, "Sprint 2")
    done = issue(firm, lee, web, "Done one", kind="ProjectTask", sprint={"reference": one})
    left = issue(firm, lee, web, "Left one", kind="ProjectTask", sprint={"reference": one})
    finish(firm, firm.member("kim"), done)
    sprint_work(firm, lee, one, "start", "started")
    assert refused(lambda: sprint_work(firm, lee, two, "start", "started"))[0].endswith(
        "Sprint 1 of this project is still active.")
    sprint_work(firm, lee, one, "complete", "completed", carry_to=two)
    assert firm.read_record(lee, left)["sprint"]["reference"] == two
    assert firm.read_record(lee, done)["sprint"]["reference"] == one
    assert [c["reference"] for c in firm.read_record(lee, one)["carried"]] == [left]

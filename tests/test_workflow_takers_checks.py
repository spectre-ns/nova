"""Checks a workflow keeps now that a step names no role (the removal of the step ``role``): one person's own work has no
``escalate_to`` or ``people_role``, ``cancel_by`` names groups the organization defines, and work no group may take is said so.

The boatyard (tests/packs/neutral): the yard job's first state is estimated (exit ``estimated``, listed for the shipwrights);
its jobs are in the ``yardwork`` scheme.
"""
import json

import pytest

from nova.workflows import DefinitionError
from test_exit_takers import a_yard


def source(hub, edit) -> str:
    doc = json.loads(hub.workflow("yard-job")[1]["source"])
    edit(doc)
    return json.dumps(doc)


def own_work(doc):
    doc["state"][0]["work"][0].update(assign_to="{{record.holder}}", due="2d", escalate_to="yard-lead")


def unlist_estimated(doc):
    doc["access"]["workflows"]["yard-job"]["exits"].pop("estimated")


def problems_of(hub, text) -> list[str]:
    with pytest.raises(DefinitionError) as exc:
        hub.check_workflow(text)
    return exc.value.problems


def test_one_persons_own_work_has_no_escalate_to_or_people_role(tmp_path, monkeypatch):
    hub, _ = a_yard(tmp_path, monkeypatch, unlist_estimated)   # the exit lists no group: the task given to a person is theirs alone
    bad = problems_of(hub, source(hub, own_work))
    assert any("step estimate: a task given to one person (assign_to) whose ways out list no group is that person's own work: "
               "nobody takes it over, so it has no escalate_to or people_role" in p for p in bad), bad
    def people_role(doc):
        doc["state"][0]["work"][0].update(assign_to="{{record.holder}}", people_role="shipwright")
    assert any("has no escalate_to or people_role" in p for p in problems_of(hub, source(hub, people_role)))
    hub.check_workflow(source(hub, lambda d: d["state"][0]["work"][0].update(assign_to="{{record.holder}}")))   # on its own it is fine


def test_a_task_given_to_a_person_whose_exits_list_a_group_may_have_an_escalation(tmp_path, monkeypatch):
    hub, _ = a_yard(tmp_path, monkeypatch, lambda doc: None)   # the exit lists the shipwrights: the work is theirs too
    hub.check_workflow(source(hub, own_work))


def test_cancel_by_names_groups_the_organization_defines(tmp_path, monkeypatch):
    hub, _ = a_yard(tmp_path, monkeypatch, lambda doc: None)
    hub.check_workflow(source(hub, lambda d: d.update(cancel_by=["shipwright"])))
    bad = problems_of(hub, source(hub, lambda d: d.update(cancel_by=["wizard"])))
    assert any("cancel_by: there is no group 'wizard'" in p for p in bad), bad


def test_work_no_group_may_take_is_warned_of_and_one_that_is_taken_or_is_a_persons_own_is_not(tmp_path, monkeypatch):
    def nobody(doc):
        doc["access"]["workflows"]["yard-job"]["exits"].pop("estimated")
        doc["access"]["schemes"]["yardwork"]["move"] = []
    hub, _ = a_yard(tmp_path, monkeypatch, nobody)
    said = hub.access_warnings()
    assert ("Nobody may take 'Estimate the job' in Yard job: none of the ways out of its state lists a group, and nobody may move "
            "yard job records.") in said, said
    assert not [w for w in said if "'Agree the estimate" in w or "'Do the work'" in w]   # their exits list groups
    wf = hub.workflow("yard-job")[0]
    assert hub.workflow_access_warnings(wf) == [w for w in said if "Yard job" in w and "Nobody may take" in w]
    # given to one person, it is theirs and no group's: not warned of
    mine = hub.check_workflow(source(hub, lambda d: d["state"][0]["work"][0].update(assign_to="{{record.holder}}")))
    assert not [w for w in hub.workflow_access_warnings(mine) if "Nobody may take 'Estimate" in w]
    # and a group on the Move list takes it
    hub2, _ = a_yard(tmp_path / "again", monkeypatch, lambda doc: (nobody(doc), doc["access"]["schemes"]["yardwork"].update(move=["dock-office"])))
    assert not [w for w in hub2.access_warnings() if "Nobody may take" in w]

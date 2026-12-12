"""Who takes a state's work when the work names no role (the removal of the step ``role``): the groups that take the exits
out of its state. An exit lists its own groups in the overlay's ``access.workflows.<id>.exits``; an exit with no list is
taken by the Move list of the record type's scheme. The pick list, the inbox, the refusal ("it needs the ...") and what an
agent may take all read the same groups.

The boatyard (tests/packs/neutral): a yard job is estimated (exit ``estimated``), agreed by the dock office (exits
``go-ahead`` and ``drop``) and then worked by a shipwright (exit ``finished``). Its jobs are in the ``yardwork`` scheme.
"""
import json
import shutil


from conftest import M, quiet
from nova import pack as packmod
from nova.hub import Hub
from test_core_is_neutral import NEUTRAL


def a_yard(tmp_path, monkeypatch, edit):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.setattr(packmod, "MODULES_DIR", tmp_path / "no-modules")
    path = tmp_path / "yard"
    shutil.copytree(NEUTRAL, path)
    doc = json.loads((path / "pack.json").read_text())
    edit(doc)
    (path / "pack.json").write_text(json.dumps(doc, indent=1))
    hub = Hub(None, pack=str(path))
    hub.install(str(path))
    return hub, path


def at_the_gate(hub):
    """A job made by the dock office, its estimate done: the open item at the dock office's decision, and its step."""
    from nova.agents.runner import run_all_local
    mel, bo = M(hub, "mel"), M(hub, "bo")
    holder = hub.create_record(mel, "Holder", {"name": "Ida Rafuse", "berth": "C14", "phone": "902 555 0142"})
    job = hub.create_record(mel, "Job", {"holder": {"reference": f"Holder/{holder['id']}"}, "what": "Antifoul the hull",
                                        "asked": "2026-11-02", "stage": "estimating"})
    run_all_local(hub, log=quiet)
    run = hub.db.runs.find_one({"record": f"Job/{job['id']}"})
    open_item = lambda: hub.db.items.find_one({"run_id": run["id"], "status": {"$in": ["open", "claimed"]}})  # noqa: E731
    return run, open_item


def no_exit_lists(doc):
    """The yard job's exits list nobody; the yardwork scheme's Move list is the dock office alone."""
    doc["access"]["workflows"]["yard-job"].pop("exits", None)
    doc["access"]["schemes"]["yardwork"]["move"] = ["dock-office"]


def test_an_exit_with_no_list_is_taken_by_the_move_list_of_the_records_scheme(tmp_path, monkeypatch):
    hub, _ = a_yard(tmp_path, monkeypatch, no_exit_lists)
    mel, bo, una = M(hub, "mel"), M(hub, "bo"), M(hub, "una")
    step = hub.workflow("yard-job")[0].step("estimate")
    assert step.exits == ["estimated"] and hub.exit_groups("yard-job", "estimated") == []
    assert hub.move_groups("Job") == ["dock-office"] and hub.exit_takers("yard-job", "estimated") == ["dock-office"]
    assert hub.work_takers(step) == ["dock-office"] and step.takers == ["dock-office"] and step.role == "dock-office"
    assert hub.allowed(mel, "take", ("exit", "yard-job", "estimated"))
    assert not hub.allowed(bo, "take", ("exit", "yard-job", "estimated")) and not hub.allowed(una, "take", ("exit", "yard-job", "estimated"))
    assert [m["id"] for m in hub.step_holders(step)] == ["mel"]
    assert hub.takes_work(mel, step) and not hub.takes_work(bo, step)


def test_the_pick_list_the_inbox_and_the_refusal_follow_the_move_list(tmp_path, monkeypatch):
    def with_a_person_estimating(doc):
        no_exit_lists(doc)
        doc["access"]["workflows"]["yard-job"]["exits"] = {"go-ahead": ["dock-office"], "drop": ["dock-office"]}
    hub, _ = a_yard(tmp_path, monkeypatch, with_a_person_estimating)
    run, open_item = at_the_gate(hub)
    item = open_item()
    assert item["step_id"] == "estimate"
    mel, bo, una = M(hub, "mel"), M(hub, "bo"), M(hub, "una")
    wf = hub.workflow("yard-job")[0]
    step = wf.step("estimate")
    offered = hub.engine.assignable("yard-job", "Yard job", step)
    assert {p["id"] for p in offered["people"]} == {"mel"}
    assert item["id"] in {i["id"] for i in hub.engine.inbox(mel)} and item["id"] not in {i["id"] for i in hub.engine.inbox(bo)}
    assert hub.engine.eligibility(bo, item)[1] == "it needs the Dock office group"
    assert hub.engine.eligibility(mel, item)[0]
    assert not hub.engine.agents_that_could(step)   # the estimating agent is a shipwright, and no list gives it the work


def test_an_exit_that_lists_groups_is_taken_by_them_and_one_that_lists_none_by_the_move_list_together(tmp_path, monkeypatch):
    def mixed(doc):
        doc["access"]["schemes"]["yardwork"]["move"] = ["yard-lead"]
        doc["access"]["workflows"]["yard-job"]["exits"] = {"go-ahead": ["dock-office"]}   # "drop" lists none
    hub, _ = a_yard(tmp_path, monkeypatch, mixed)
    step = hub.workflow("yard-job")[0].step("agree")
    assert step.exits == ["go-ahead", "drop"]
    assert hub.exit_takers("yard-job", "go-ahead") == ["dock-office"] and hub.exit_takers("yard-job", "drop") == ["yard-lead"]
    assert hub.work_takers(step) == ["dock-office", "yard-lead"]
    mel, una = M(hub, "mel"), M(hub, "una")
    assert hub.allowed(mel, "take", ("exit", "yard-job", "go-ahead")) and not hub.allowed(una, "take", ("exit", "yard-job", "go-ahead"))
    assert hub.allowed(una, "take", ("exit", "yard-job", "drop")) and not hub.allowed(mel, "take", ("exit", "yard-job", "drop"))
    assert {m["id"] for m in hub.step_holders(step)} == {"mel", "una", "finn"}


def test_work_given_to_one_named_person_whose_exits_list_no_group_is_theirs_alone_whatever_the_move_list_says(tmp_path, monkeypatch):
    from nova.workflows import Step
    hub, _ = a_yard(tmp_path, monkeypatch, no_exit_lists)
    own = Step(id="read", title="Read it", kind="task", assign_to="{{record.holder}}", exits=["estimated"], workflow="yard-job")
    own._resolve = hub.work_takers
    assert hub.exit_takers("yard-job", "estimated") == ["dock-office"]   # the exit is the dock office's to take
    assert own.takers == [] and own.role is None and hub.step_holders(own) == []   # the work is no group's
    listed = Step(id="read", title="Read it", kind="task", assign_to="{{record.holder}}", exits=["go-ahead"], workflow="yard-job")
    listed._resolve = hub.work_takers
    hub.authz.write([("exit:yard-job/go-ahead", "taker", "group:shipwright#member")])
    hub._defs.pop(("exit takers",), None)
    assert listed.takers == ["shipwright"]   # an exit that lists a group makes the work that group's, the named person first
    # waits and automations have no takers: nobody takes them by hand
    wait = Step(id="w", title="Wait", kind="wait", exits=["estimated"], workflow="yard-job")
    wait._resolve = hub.work_takers
    assert wait.takers == []


def test_takers_keep_the_order_the_organization_wrote_them_and_the_first_is_the_role_of_the_work(tmp_path, monkeypatch):
    def written(doc):
        doc["access"]["schemes"]["yardwork"]["move"] = ["online-desk", "dock-office"]
        doc["access"]["workflows"]["yard-job"]["exits"] = {"go-ahead": ["yard-lead", "shipwright"], "drop": ["dock-office", "shipwright"]}
    hub, _ = a_yard(tmp_path, monkeypatch, written)
    step = hub.workflow("yard-job")[0].step("agree")
    assert hub.exit_groups("yard-job", "go-ahead") == ["yard-lead", "shipwright"]   # not sorted
    assert hub.work_takers(step) == ["yard-lead", "shipwright", "dock-office"] and step.role == "yard-lead"
    assert hub.move_groups("Job") == ["online-desk", "dock-office"]

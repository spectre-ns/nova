"""The workflow itself may leave a note on the record it runs on (``Live.comment`` by the run's automation actor, with the run): for
words no person or agent signs (what an agent that cannot write could not establish). It names nobody, is marked as written
after reading words from outside when it says so, and is refused without a run."""

import pytest

from conftest import M
from nova.hub import Denied
from nova.live import live_of
from test_pass_after_a_send_back import _running, memos  # noqa: F401  (the fixture: a memo workflow, and a way to read its run)


def test_the_workflow_leaves_a_note_that_names_nobody_and_says_it_was_written_after_outside_words(memos):
    hub = memos
    ref = f"Memo/{hub.create_record(M(hub, 'amara'), 'Memo', {'title': 'Safety round'})['id']}"
    run = _running(hub, ref)
    actor = hub.engine.automation_actor(run)
    got = live_of(hub).comment(actor, ref, "Not shown: the lead. @liam please look.", run=run["id"], outside=True)
    (read,) = [c for c in live_of(hub).comments(M(hub, "amara"), ref)]
    assert read["id"] == got["id"] and read["by"] == actor["id"] and read["run"] == run["id"] and read["outside"] is True
    assert read["mentions"] == [] and not hub.db.mentions.find({"ref": ref})                  # an @ in it tells no one
    assert not read["agent"] and read["resolved"] is False


def test_the_workflow_leaves_no_note_without_its_run_and_nobody_else_who_is_no_person_or_agent_does(memos):
    hub = memos
    ref = f"Memo/{hub.create_record(M(hub, 'amara'), 'Memo', {'title': 'Safety round'})['id']}"
    run = _running(hub, ref)
    actor = hub.engine.automation_actor(run)
    with pytest.raises(Denied):
        live_of(hub).comment(actor, ref, "A note.")
    with pytest.raises(Denied):
        live_of(hub).comment({"id": "hub", "kind": "automation", "name": "Nova", "status": "active"}, ref, "A note.")
    assert not live_of(hub).comments(M(hub, "amara"), ref)


def test_a_note_by_an_automation_actor_is_refused_for_a_run_of_another_record_or_one_that_is_not_the_run_s_own(memos):
    hub = memos
    ref = f"Memo/{hub.create_record(M(hub, 'amara'), 'Memo', {'title': 'Safety round'})['id']}"
    other = f"Memo/{hub.create_record(M(hub, 'amara'), 'Memo', {'title': 'Fire plan'})['id']}"
    run = _running(hub, ref)
    own = hub.engine.automation_actor(run)
    with pytest.raises(Denied):                                                     # the run is about another record
        live_of(hub).comment(own, other, "A note.", run=run["id"])
    with pytest.raises(Denied):                                                     # a run that is not there
        live_of(hub).comment(own, ref, "A note.", run="run-not-there")
    with pytest.raises(Denied):                                                     # an automation actor that is not this run's own
        live_of(hub).comment({**own, "id": "workflow:made-up@v1"}, ref, "A note.", run=run["id"])
    assert not live_of(hub).comments(M(hub, "amara"), ref) and not live_of(hub).comments(M(hub, "amara"), other)
    live_of(hub).comment(own, ref, "A note.", run=run["id"])                         # its own run, its own record: written
    assert len(live_of(hub).comments(M(hub, "amara"), ref)) == 1

"""Starting a record's own workflow by hand puts it back at the first step whatever state it was in: for a record in
a locked state its workflow does not walk (``workflow.when``), that is refused in words, for whoever asks, and the
record is not touched. A record not locked is started as ever."""

import pytest

from conftest import M, give_workflow_to, item_for
from nova.hub import Invalid
from test_advance import CHORE, CHORE_FLOW, _chore, _run
from test_move_options_checks import install


def test_a_record_in_a_locked_state_its_workflow_does_not_walk_is_not_started_again(hub):
    chore = CHORE.replace('[lifecycle]\nfield = "status"\n', '[lifecycle]\nfield = "status"\nlocked = ["checking"]\n')
    assert 'locked = ["checking"]' in chore
    install(hub, chore, CHORE_FLOW)
    give_workflow_to(hub, "chore-flow", "workshop-technician")   # the technicians start it and take its work, as the flow once said
    hub.approve(M(hub, "amara"), "type", "Chore", hub.propose("type", M(hub, "rana"), chore.replace(
        "{top}", 'workflow = { id = "chore-flow", when = "record.status in [\'waiting\', \'working\']" }'), "narrow")["version"])
    amara, rana = M(hub, "amara"), M(hub, "rana")
    ref = _chore(hub, "Sweep", hours=1)
    run = _run(hub, ref)
    for sid, answer in (("take", {"outcome": "took"}), ("do", {"note": "swept"})):
        item = item_for(hub, run, sid)
        hub.engine.claim(amara, item)
        hub.engine.complete(amara, item, answer)
    assert hub.records.read(*ref.split("/", 1))["status"] == "checking"
    hub.engine.cancel(rana, run["id"], "stopped")                      # no run is open about it now
    said = ("a chore that is checking is not started again: it is kept as it is, and Chore would take it back to its "
            "first step")
    for who in (amara, M(hub, "liam")):
        with pytest.raises(Invalid) as no:
            hub.engine.start(who, "chore-flow", record=ref)
        assert str(no.value) == said
        assert hub.engine.start_over_refusal(hub.workflow("chore-flow")[0], ref) == said
    assert hub.records.read(*ref.split("/", 1))["status"] == "checking"
    assert hub.db.runs.count({"workflow_id": "chore-flow", "record": ref, "status": "running"}) == 0
    # one not locked is started as ever
    other = _chore(hub, "Mop")
    hub.engine.cancel(rana, _run(hub, other)["id"], "by mistake")
    assert hub.engine.start_over_refusal(hub.workflow("chore-flow")[0], other) is None
    assert hub.engine.start(amara, "chore-flow", record=other)["record"] == other

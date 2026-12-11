"""Where a move of a record's workflow came from, as its page tells it (``ActivityMixin._moved_by_another_run``): that
another run's automation moved this record and so set the move going, which then heads what it set going."""

from conftest import M
from test_advance import _chore
from test_engine_chores import REGROUP, chores  # noqa: F401 - the fixture
from test_engine_timing import _install


def test_a_move_is_set_going_by_another_run_when_that_runs_automation_changed_this_record(chores):
    hub = chores
    amara = M(hub, "amara")
    _install(hub, REGROUP)
    ref = _chore(hub, "Leaf")
    hub.update_record(amara, ref, {"title": "Leaf, renamed"})            # a change that starts the regroup workflow's run
    mine = hub.db.runs.find_one({"workflow_id": "chore-flow", "record": ref})
    other = hub.db.runs.find_one({"workflow_id": "chore-regroup", "record": ref})
    assert other, "the change started the regroup run, whose automation wrote the chore's trail"
    wrote = hub.db.events.find_one({"run_id": other["id"], "subject": ref, "action": {"$regex": "^record\\."}})
    assert wrote and wrote["subject"] == ref
    act = hub._moved_by_another_run
    move = lambda cause: {"seq": 99, "cause": cause}  # noqa: E731
    assert act(mine, move(wrote["seq"])) is True                         # another run's change to this very record
    assert act(other, move(wrote["seq"])) is False                       # the run's own change is not another's
    assert act(mine, None) is False and act(mine, {"seq": 99, "cause": None}) is False
    assert act(mine, move(10 ** 9)) is False                             # a cause the track does not hold
    started = hub.db.events.find_one({"run_id": other["id"], "action": "run.started"})
    assert act(mine, move(started["seq"])) is False                      # not a change of a record
    elsewhere = hub.db.events.find_one({"run_id": mine["id"], "subject": ref, "action": {"$regex": "^record\\."}})
    assert elsewhere is None or act(mine, move(elsewhere["seq"])) is False   # nor a change this run made itself
    far = _chore(hub, "Far")
    hub.update_record(amara, far, {"title": "Far, renamed"})
    theirs = hub.db.runs.find_one({"workflow_id": "chore-regroup", "record": far})
    stray = hub.db.events.find_one({"run_id": theirs["id"], "subject": far, "action": {"$regex": "^record\\."}})
    assert act(mine, move(stray["seq"])) is False                        # another run's change, but to another record

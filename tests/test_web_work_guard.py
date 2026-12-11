"""The bottom guard's question for a web agent's write on an item (``Engine.web_work_ok``): it fails closed, so what
cannot be read is not allowed: a member who is gone, an item that is not there, an item someone else has."""

from conftest import M


def test_the_guard_refuses_what_it_cannot_read_and_what_is_not_the_agents_to_write(hub):
    task = hub.db.items.find_one({"kind": "task", "status": "open", "assignee": None, "claimed_by": None})
    assert task, "the demo has open work for a role"
    ok = hub.engine.web_work_ok
    assert ok(task["id"], {"id": "ghost", "kind": "agent"}) is False     # a member the hub cannot find
    assert ok("item-that-is-not-there", M(hub, "amara")) is False
    hub.db.items.set(task["id"], {"claimed_by": "noor", "status": "claimed"})
    assert ok(task["id"], M(hub, "amara")) is False                      # someone else has taken it
    hub.db.items.set(task["id"], {"claimed_by": None, "status": "open", "assignee": "noor"})
    assert ok(task["id"], M(hub, "amara")) is False                      # or it is given to someone else
    hub.db.items.set(task["id"], {"assignee": None, "run_id": "run-that-is-gone"})
    assert ok(task["id"], M(hub, "amara")) is False                      # or its run cannot be read
    hub.db.items.set(task["id"], {"run_id": task["run_id"]})

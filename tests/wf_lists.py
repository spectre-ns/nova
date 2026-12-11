"""A workflow a test writes by hand is in force when a policy owner approves it, and who may start it and who takes its
exits are then lists of groups (the organization's ``access``, changed by a proposal a second policy owner approves).
This writes those lists for a test's workflow, as the step's ``role`` and the workflow's ``starters`` once did."""


def give_lists(hub, wid: str, by: dict, approved_by: dict, *, start=(), takes=()) -> None:
    """Propose and approve the Start list of workflow ``wid`` and the groups that take its exits: ``takes`` a list of groups
    for every exit, or a dict of an exit's id to its groups (an exit not listed has no list of its own)."""
    wf, _ = hub.workflow(wid)
    edges = [e["id"] for e in (wf.shape or {}).get("edges", [])]
    exits = dict(takes) if isinstance(takes, dict) else {e: list(takes) for e in edges}
    row = hub.propose_access(by, ("workflow", wid), {"start": list(start), "exits": exits}, "the test's lists")
    hub.approve_policy(approved_by, "access", f"workflow:{wid}", row["version"])

"""Who may start a workflow a test writes inline, and who takes the exits out of its states: its lists in the organization's
``access`` (``access.workflows.<id>.start`` and ``.exits``), put where the web's Access tab puts a list it changes, so they
outlast the workflow's approval and any later version of it. (A workflow written in a test source has no overlay to list
them in; a test organization's own workflows list theirs in its pack.)"""
from __future__ import annotations


def set_lists(hub, wid: str, *, start=None, taken_by: dict[str, list[str] | str] | None = None) -> None:
    """The approved workflow ``wid``: its Start list is ``start`` (when given), and each exit out of a state named in
    ``taken_by`` is taken by the groups that state names (a group id, or a list of them; the state ``"*"`` is every state).
    What the old step ``role`` said of a state's work is now said of each exit out of that state, so the work is taken by
    the same people."""
    local = hub.db.get_setting("access_local", {}) or {}
    mine = local.setdefault("workflows", {}).setdefault(wid, {})
    if start is not None:
        mine["start"] = list(start)
    if taken_by:
        edges = (hub.workflow(wid)[0].shape or {}).get("edges", [])
        for state, groups in taken_by.items():
            for e in edges:
                if state == "*" or e.get("from") == state:
                    mine.setdefault("exits", {})[e["id"]] = [groups] if isinstance(groups, str) else list(groups)
    hub.db.set_setting("access_local", local)
    hub.keep_access_lists()

"""A group marked ``people_only`` is held by people: an agent or a service is refused it, when it is asked (``Hub.set_roles``,
``Hub.add_member``) and where it is approved, and the agents and services that held it before it was marked lose it
(``Hub._sync_people_only``, ``Hub._drop_non_people``). Groups are the overlay's own: a marking comes with an upgrade of the
overlay. The boatyard (una and finn own policy; bo, mel are people; yard-agent is an agent and dock-portal a service) is the
organization; the tests work on a scratch copy of it."""

import pytest

from conftest import M
from nova.hub import Denied
from test_pack_policy_edits import _group, _scratch


def _checkers(doc):
    """A new group, for people only, as an upgrade of the overlay brings it."""
    doc["groups"].append({"id": "berth-checker", "name": "Berth checker", "description": "Looks over berths", "people_only": True})


def test_an_agent_or_a_service_is_refused_a_group_marked_people_only_and_a_person_holds_it(tmp_path, monkeypatch):
    hub, edit = _scratch(tmp_path, monkeypatch)
    una = M(hub, "una")
    edit(_checkers)
    assert hub.db.roles.get("berth-checker")["people_only"] == 1 and hub.role_people_only("berth-checker")
    assert not hub.role_people_only("shipwright")
    with pytest.raises(Denied, match="Estimating agent is not a person, and Berth checker is for people only"):
        hub.set_roles(una, "yard-agent", [*M(hub, "yard-agent")["roles"], "berth-checker"])
    with pytest.raises(Denied, match="Berth holders' portal is not a person, and Berth checker is for people only"):
        hub.set_roles(una, "dock-portal", [*M(hub, "dock-portal")["roles"], "berth-checker"])
    assert "berth-checker" not in M(hub, "yard-agent")["roles"] and "berth-checker" not in M(hub, "dock-portal")["roles"]
    with pytest.raises(Denied, match="is not a person, and Berth checker is for people only"):
        hub.add_member(una, {"id": "scribe-agent", "name": "Scribe agent", "kind": "agent", "sponsor": "finn",
                             "roles": ["berth-checker"]})
    assert hub.db.members.get("scribe-agent") is None   # refused before the member is made
    hub.set_roles(una, "bo", [*M(hub, "bo")["roles"], "berth-checker"])   # a person holds it
    assert [m["id"] for m in hub.active_holders("berth-checker")] == ["bo"]


def test_a_group_that_becomes_people_only_is_taken_from_the_agents_and_services_that_held_it(tmp_path, monkeypatch):
    hub, edit = _scratch(tmp_path, monkeypatch)
    hub.set_roles(M(hub, "una"), "dock-portal", [*M(hub, "dock-portal")["roles"], "shipwright"])
    hub.approve_roles(M(hub, "finn"), "dock-portal")   # a service given a group that reads data waits for a second policy owner
    assert {"yard-agent", "dock-portal", "bo"} <= {m["id"] for m in hub.active_holders("shipwright")}
    assert not hub.role_people_only("shipwright")
    edit(lambda doc: _group(doc, "shipwright").update(people_only=True))   # the overlay's next version says it
    assert hub.role_people_only("shipwright")
    assert "shipwright" not in M(hub, "yard-agent")["roles"] and "shipwright" not in M(hub, "dock-portal")["roles"]
    assert "shipwright" in M(hub, "bo")["roles"]   # a person keeps it
    assert [m["id"] for m in hub.active_holders("shipwright")] == ["bo"]
    lost = {e["subject"]: e["data"] for e in hub.db.events.find({"action": "member.roles_changed"})
            if e["data"].get("why") == "the group is for people only"}
    assert lost == {"member:yard-agent": {"added": [], "removed": ["shipwright"], "why": "the group is for people only"},
                    "member:dock-portal": {"added": [], "removed": ["shipwright"], "why": "the group is for people only"}}
    assert hub.db.events.find_one({"action": "role.people_only_set", "subject": "role:shipwright"})["data"] == {"people_only": True}
    with pytest.raises(Denied, match="for people only"):   # and it is not given back
        hub.set_roles(M(hub, "una"), "yard-agent", [*M(hub, "yard-agent")["roles"], "shipwright"])


def test_a_group_that_stops_being_people_only_is_not_given_back_and_may_then_be_held_by_an_agent(tmp_path, monkeypatch):
    hub, edit = _scratch(tmp_path, monkeypatch)
    edit(_checkers)
    edit(lambda doc: _group(doc, "berth-checker").pop("people_only"))
    assert not hub.role_people_only("berth-checker") and hub.db.roles.get("berth-checker")["people_only"] == 0
    hub.set_roles(M(hub, "una"), "yard-agent", [*M(hub, "yard-agent")["roles"], "berth-checker"])   # no longer refused

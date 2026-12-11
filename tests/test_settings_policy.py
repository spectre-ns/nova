"""What is decided under Settings beyond record types (workflow 3.1, 3.6, 4.4 and UI 7.2): data classes and roles with their
grants, the settings an overlay declares, the law, the models off the premises (and files on them), internet addresses, and a
passphrase an admin hands over. Each is proposed by one policy owner and approved by another. The boatyard (una and finn own
policy; bo and mel do not; yard-agent is an agent) is the organization."""

import json

import pytest

from conftest import M
from nova import models as modelsmod
from nova import pack as packmod
from nova.hub import Denied, Invalid
from test_core_is_neutral import yard  # noqa: F401  (the boatyard, built once)
from test_model_choices import OPUS, gateway

FORM = {"content-type": "application/x-www-form-urlencoded"}


def _as(mid):
    return {"cookie": f"nova_as={mid}", "sec-fetch-site": "same-origin", **FORM}


def _app(hub):
    from nova.web.server import App
    return App(hub, dev=True)


def _post(app, mid, path, **form):
    import urllib.parse
    return app.handle("POST", path, _as(mid), urllib.parse.urlencode(form).encode())


# ------------------------------------------------------------------------------------------ data classes
def test_a_data_class_made_under_settings_is_proposed_by_one_policy_owner_and_approved_by_another(yard):  # noqa: F811
    hub, _ = yard
    una, finn, bo = M(hub, "una"), M(hub, "finn"), M(hub, "bo")
    with pytest.raises(Denied):
        hub.propose_data_class(bo, "", "Harbour permits")  # only a policy owner proposes
    row = hub.propose_data_class(una, "", "Harbour permits", "Permits for the harbour")
    assert row["key"] == "harbour-permits" and "harbour-permits" not in hub.data_class_ids()
    with pytest.raises(Denied, match="does not approve it"):
        hub.approve_policy(una, "data_class", "harbour-permits", row["version"])
    assert any(w["what"].startswith("A new access class") for w in hub.waiting_approvals(finn))
    assert not any(w["what"].startswith("A new access class") for w in hub.waiting_approvals(una))
    hub.approve_policy(finn, "data_class", "harbour-permits", row["version"])
    assert "harbour-permits" in hub.data_class_ids() and "harbour-permits" in {d["id"] for d in hub.pack.all_data_classes()}
    assert hub.db.data_classes.get("harbour-permits")["made_by"] == "una"
    signed = hub.db.events.find_one({"action": "policy.approved", "subject": "policy:data_class:harbour-permits"})
    assert signed["data"]["asked_by"] == "una" and signed["actor"] == "finn"
    # the one a type's form lists is the one the hub reads: the new class is in it
    assert "harbour-permits" in {d["id"] for d in hub.data_classes()}
    # what the pack brought is not changed here
    with pytest.raises(Invalid, match="comes with"):
        hub.propose_data_class(una, "berths", "Berths and moorings")


# ------------------------------------------------------------------------------------------ roles
def test_a_role_made_under_settings_carries_its_grants_once_approved(yard):  # noqa: F811
    hub, _ = yard
    una, finn, bo = M(hub, "una"), M(hub, "finn"), M(hub, "bo")
    cls = hub.propose_data_class(una, "", "Permits")
    hub.approve_policy(finn, "data_class", "permits", cls["version"])
    with pytest.raises(Invalid, match="no access class"):
        hub.propose_role(una, "", "Permit clerk", read=["nothing-here"])
    row = hub.propose_role(finn, "", "Permit clerk", "Keeps the harbour permits", read=["berths"], write=["permits"])
    assert hub.db.roles.get("permit-clerk") is None  # nothing is in force until another approves it
    hub.approve_policy(una, "role", "permit-clerk", row["version"])
    assert "permit-clerk" in {r["id"] for r in hub.roles()} and hub.db.roles.get("permit-clerk")["made_by"] == "finn"
    hub.set_roles(una, "bo", [*bo["roles"], "permit-clerk"])  # it reaches further than una does: another policy owner approves
    hub.approve_roles(finn, "bo")
    bo = M(hub, "bo")
    assert hub.can(bo, "writer", "data_class:permits") and hub.can(bo, "reader", "data_class:berths")
    assert not hub.can(bo, "writer", "data_class:berths")
    # changing it: the grants are put as the proposal says, and what it no longer gives is taken back
    again = hub.propose_role(una, "permit-clerk", "Permit clerk", read=["permits"], write=[])
    hub.approve_policy(finn, "role", "permit-clerk", again["version"])
    bo = M(hub, "bo")
    assert hub.can(bo, "reader", "data_class:permits") and not hub.can(bo, "writer", "data_class:permits")
    assert hub.role_grants("permit-clerk") == {"read": ["permits"], "write": [], "policy_owner": False,
                                               "member_admin": False, "break_glass": False}  # berths taken back
    with pytest.raises(Invalid, match="comes with"):
        hub.propose_role(una, "shipwright", "Shipwright", read=["berths"])  # a pack's role is changed by an upgrade


def test_a_role_marked_people_only_is_enforced(yard):  # noqa: F811
    """Today it is advice: an agent was given a people-only role. Now an agent or a service is refused it, asked or approved,
    and the agents that held it before it was marked lose it."""
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    row = hub.propose_role(una, "", "Berth checker", "Looks over berths", read=["berths"])
    hub.approve_policy(finn, "role", "berth-checker", row["version"])
    hub.set_roles(una, "yard-agent", [*M(hub, "yard-agent")["roles"], "berth-checker"])  # allowed: not marked yet
    hub.approve_roles(finn, "yard-agent")  # an agent given a role that reads data waits for a second policy owner
    assert "berth-checker" in M(hub, "yard-agent")["roles"]
    marked = hub.propose_role(una, "berth-checker", "Berth checker", "Looks over berths", read=["berths"], people_only=True)
    hub.approve_policy(finn, "role", "berth-checker", marked["version"])
    assert "berth-checker" not in M(hub, "yard-agent")["roles"]  # taken from the agent that held it
    assert hub.db.roles.get("berth-checker")["people_only"] == 1 and hub.role_people_only("berth-checker")
    with pytest.raises(Denied, match="for people only"):
        hub.set_roles(una, "yard-agent", [*M(hub, "yard-agent")["roles"], "berth-checker"])
    with pytest.raises(Denied, match="for people only"):
        hub.add_member(una, {"id": "scribe-agent", "name": "Scribe agent", "kind": "agent", "sponsor": "finn",
                             "roles": ["berth-checker"]})
    hub.set_roles(una, "bo", [*M(hub, "bo")["roles"], "berth-checker"])  # a person holds it
    assert [m["id"] for m in hub.active_holders("berth-checker")] == ["bo"]
    # a role that approves changes or manages members is for people only whatever the form said
    boss = hub.propose_role(una, "", "Dock boss", member_admin=True)
    assert boss["payload"]["people_only"] is True


def test_a_pack_role_that_says_people_only_is_kept_so_and_the_overlays_sbir_roles_say_it():
    doc = json.loads((packmod.find("openteams") / "pack.json").read_text())
    said = {r["id"]: r.get("people_only") for r in doc["roles"]}
    assert said["sbir-lead"] and said["sbir-manager"] and said["sbir-sme"] and not said.get("sbir-analyst")


# ------------------------------------------------------------------------------------------ declared settings
SCHEMA = [{"key": "dock", "label": "Dock work", "description": "How the dock is run.",
           "fields": [{"name": "lead", "label": "Lead", "kind": "person"},
                      {"name": "berths", "label": "Berths a day", "kind": "number", "min": 1, "max": 40},
                      {"name": "space", "label": "Space", "kind": "text", "required": True},
                      {"name": "tags", "label": "Tags", "kind": "words"},
                      {"name": "open", "label": "Open", "kind": "yes_no"},
                      {"name": "tide", "label": "Tide", "kind": "choice", "choices": ["spring", "neap"]}]}]


def test_an_overlay_declares_its_settings_with_a_schema_that_is_checked_in_words():
    got = packmod.settings_schema(SCHEMA, "the organization yard")
    assert got[0]["key"] == "dock" and [f["name"] for f in got[0]["fields"]] == ["lead", "berths", "space", "tags", "open", "tide"]
    for bad, says in (([{"key": "Dock", "label": "x", "fields": []}], "key is the name"),
                      ([{"key": "name", "label": "x", "fields": [{"name": "a", "label": "A"}]}], "not one the core keeps"),
                      ([{"key": "dock", "label": "x", "fields": []}], "has fields"),
                      ([{"key": "dock", "label": "x", "fields": [{"name": "a", "label": "A", "kind": "map"}]}], "kind is"),
                      ([{"key": "dock", "label": "x", "fields": [{"name": "a", "label": "A", "kind": "choice"}]}], "names its choices"),
                      ([SCHEMA[0], SCHEMA[0]], "a group already"), ("nope", "a list of groups")):
        with pytest.raises(ValueError, match=says):
            packmod.settings_schema(bad, "the organization yard")


def test_the_openteams_overlay_declares_its_sbir_settings():
    pack = packmod.load("openteams", run_code=False)
    group = next(g for g in pack.settings if g["key"] == "sbir")
    assert {f["name"] for f in group["fields"]} >= {"lead", "space", "topics_folder", "proposals_folder", "submissions_folder"}
    assert pack.organization["requires_core"] == "1.38"


def test_a_declared_setting_is_proposed_and_approved_and_leaves_the_rest_of_the_overlays_table(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    hub.pack.settings = packmod.settings_schema(SCHEMA, "the organization yard")
    hub.db.set_setting("organization", {**hub.db.get_setting("organization"), "dock": {"lead": "una", "colour": "blue"}})
    assert "dock" in hub.organization_editable() and "jurisdiction" in hub.organization_editable()
    with pytest.raises(Invalid, match="is proposed, and a second policy owner approves it"):
        hub.set_organization(una, {"dock": {"lead": "bo"}})
    with pytest.raises(Invalid, match="Berths a day"):
        hub.propose_setting(una, "dock", {"berths": "400"})
    with pytest.raises(Invalid, match="not a person here"):
        hub.propose_setting(una, "dock", {"lead": "yard-agent"})
    with pytest.raises(Invalid, match="cannot be empty"):
        hub.propose_setting(una, "dock", {"space": ""})
    row = hub.propose_setting(una, "dock", {"lead": "bo", "berths": "12", "tags": "a, b\nc", "open": "1", "tide": "neap"})
    assert hub.organization["dock"]["lead"] == "una"  # not yet
    words = hub.policy_words(row)
    assert words["title"] == "Change the Dock work settings" and any("Lead: bo (was una)" in x for x in words["lines"])
    with pytest.raises(Denied):
        hub.approve_policy(una, "setting", "dock", row["version"])
    hub.approve_policy(finn, "setting", "dock", row["version"])
    assert hub.organization["dock"] == {"lead": "bo", "colour": "blue", "berths": 12, "tags": ["a", "b", "c"], "open": True,
                                        "tide": "neap"}
    with pytest.raises(Invalid, match="nothing to propose"):
        hub.propose_setting(finn, "dock", {"berths": "12"})


URL_SCHEMA = [{"key": "register", "label": "Public register", "description": "Where the register is read.",
               "fields": [{"name": "address", "label": "Search page", "kind": "url", "help": "An https address."},
                          {"name": "mirror", "label": "Mirror", "kind": "url", "required": True}]}]


def test_a_url_setting_is_an_https_address_checked_when_it_is_proposed(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    assert packmod.settings_schema(URL_SCHEMA, "the organization yard")[0]["fields"][0]["kind"] == "url"
    hub.pack.settings = packmod.settings_schema(URL_SCHEMA, "the organization yard")
    for bad in ("http://register.example.org/search", "the public register", "register.example.org/search",
                "ftp://register.example.org/", "https://", "https://user:pw@register.example.org/", "https://a b.example/x",
                "javascript:alert(1)", "https://" + "a" * 300 + ".example"):
        with pytest.raises(Invalid, match="Search page: give an https address"):
            hub.propose_setting(una, "register", {"address": bad})
    with pytest.raises(Invalid, match="Mirror: give an https address"):
        hub.propose_setting(una, "register", {"mirror": ""})  # required
    row = hub.propose_setting(una, "register", {"address": " https://register.example.org/search ",
                                                "mirror": "HTTPS://mirror.example.org"})
    hub.approve_policy(finn, "setting", "register", row["version"])
    assert hub.organization["register"] == {"address": "https://register.example.org/search",
                                            "mirror": "HTTPS://mirror.example.org"}
    row = hub.propose_setting(una, "register", {"address": ""})  # an optional one may be cleared
    hub.approve_policy(finn, "setting", "register", row["version"])
    assert hub.organization["register"]["address"] == ""


def test_the_declared_settings_page_gives_a_url_field_an_input_of_type_url(yard):  # noqa: F811
    hub, _ = yard
    hub.pack.settings = packmod.settings_schema(URL_SCHEMA, "the organization yard")
    code, _, page = _app(hub).handle("GET", "/settings/declared/register", _as("una"), b"")
    html = page.decode()
    assert code == 200 and '<input name="address" type="url"' in html and '<input name="mirror" type="url"' in html
    code, _, page = _post(_app(hub), "una", "/settings/declared/register", address="http://register.example.org", mirror="https://m.example.org")
    assert code == 422 and "give an https address" in page.decode()


def test_the_law_the_organization_works_under_is_proposed_not_typed_in(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    row = hub.propose_setting(una, "jurisdiction", {"value": "Nova Scotia and New Brunswick, Canada"})
    assert hub.organization["jurisdiction"] == "Nova Scotia, Canada"
    hub.approve_policy(finn, "setting", "jurisdiction", row["version"])
    assert hub.organization["jurisdiction"] == "Nova Scotia and New Brunswick, Canada"
    with pytest.raises(Invalid, match="not a setting that is proposed"):
        hub.propose_setting(una, "name", {"value": "x"})


def test_a_newer_proposal_replaces_one_still_waiting_and_a_withdrawn_one_cannot_be_approved(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    first = hub.propose_setting(una, "privacy_law", {"value": "PIPEDA"})
    second = hub.propose_setting(una, "privacy_law", {"value": "PIPEDA and the Nova Scotia act"})
    with pytest.raises(Invalid, match="only a proposed change"):
        hub.approve_policy(finn, "setting", "privacy_law", first["version"])
    hub.withdraw_policy(finn, "setting", "privacy_law", second["version"], "not yet")
    with pytest.raises(Invalid, match="only a proposed change"):
        hub.approve_policy(finn, "setting", "privacy_law", second["version"])
    assert hub.policy_waiting("setting") == []


# ------------------------------------------------------------------------------------------ models off the premises, and files on them
def test_a_model_off_the_premises_and_reading_files_on_it_are_listed_by_approval(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    hub.models = gateway(hub, allow=False)
    with pytest.raises(Invalid, match="not allowed on this server"):
        hub.propose_hosted(una, "yard-agent", OPUS)
    assert "NOVA_ALLOW_EXTERNAL_MODELS" not in modelsmod.ModelGateway(None, allow_external=False).not_hosted("anthropic")
    hub.models = gateway(hub)
    row = hub.propose_hosted(una, "yard-agent", OPUS, files=True)
    assert OPUS not in hub.hosted_models("yard-agent")
    hub.approve_policy(finn, "hosted", f"yard-agent|{OPUS}", row["version"])
    assert OPUS in hub.hosted_models("yard-agent") and hub.files_allowed("yard-agent", OPUS)
    assert hub.models.files_allowed({"id": "yard-agent"}, OPUS)
    # approving an agent's profile does not carry files: this is the one place that says so
    with pytest.raises(Invalid, match="nothing to propose"):
        hub.propose_hosted(una, "yard-agent", OPUS, files=True)
    off = hub.propose_hosted(una, "yard-agent", OPUS, files=False)
    hub.approve_policy(finn, "hosted", f"yard-agent|{OPUS}", off["version"])
    assert OPUS in hub.hosted_models("yard-agent") and not hub.files_allowed("yard-agent", OPUS)
    gone = hub.propose_hosted(una, "yard-agent", OPUS, remove=True)
    hub.approve_policy(finn, "hosted", f"yard-agent|{OPUS}", gone["version"])
    assert OPUS not in hub.hosted_models("yard-agent")
    with pytest.raises(Invalid, match="runs on the premises"):
        hub.propose_hosted(una, "yard-agent", "ollama/qwen3.5:4b")


# ------------------------------------------------------------------------------------------ internet addresses
def test_the_addresses_agents_may_read_change_by_approval_and_what_the_overlay_adds_still_comes_through(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    with pytest.raises(Invalid, match="no agent has internet access"):
        hub.propose_internet(una, add=["pypi.org"])
    hub.pack.internet = {"agents": ["yard-agent"], "allow_domains": ["python.org"], "search": {"provider": "none"}, "mcp": []}
    hub.db.set_setting("pack_config", {**hub.db.get_setting("pack_config"), "internet": dict(hub.pack.internet)})  # as put into force
    with pytest.raises(Invalid, match="no https"):
        hub.propose_internet(una, add=["https://pypi.org/simple"])
    row = hub.propose_internet(una, add=["PyPI.org"], drop=["python.org"])
    hub.approve_policy(finn, "internet", "allow_domains", row["version"])
    assert hub.pack.internet["allow_domains"] == ["pypi.org"] and hub.internet_allowed()["dropped"] == ["python.org"]
    # an upgrade of the overlay that lists one more address: it comes through, what was taken away stays away
    assert hub._internet_with_local({**hub.pack.internet, "allow_domains": ["python.org", "numpy.org"]})["allow_domains"] \
        == ["numpy.org", "pypi.org"]


def test_addresses_approved_one_after_the_other_are_all_kept_when_the_overlay_pins_an_empty_list(yard):  # noqa: F811
    """openteams pins ``allow_domains: []``: an empty reviewed list is still the reviewed list, not a reason to read the one
    in memory (which already holds the earlier approvals and would drop them from what is stored)."""
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    table = {"agents": ["yard-agent"], "allow_domains": [], "search": {"provider": "none"}, "mcp": []}
    hub.pack.internet = dict(table)
    hub.db.set_setting("pack_config", {**hub.db.get_setting("pack_config"), "internet": dict(table)})
    for address in ("a.org", "b.org"):
        row = hub.propose_internet(una, add=[address])
        hub.approve_policy(finn, "internet", "allow_domains", row["version"])
    assert hub.db.get_setting("internet_local")["add"] == ["a.org", "b.org"]
    assert hub.internet_allowed()["now"] == ["a.org", "b.org"]
    # the hub opened again: the pinned table with what was approved on top
    opened = hub._internet_with_local((hub.db.get_setting("pack_config") or {})["internet"])
    assert opened["allow_domains"] == ["a.org", "b.org"]


def test_an_address_approved_in_one_process_is_read_by_another_within_seconds(yard, monkeypatch):  # noqa: F811
    hub, _ = yard
    monkeypatch.setattr(hub, "INTERNET_FRESH", 3600)  # "a moment ago" is the whole test, however slow a step is
    una, finn = M(hub, "una"), M(hub, "finn")
    table = {"agents": ["yard-agent"], "allow_domains": [], "search": {"provider": "none"}, "mcp": []}
    hub.pack.internet = dict(table)
    hub.db.set_setting("pack_config", {**hub.db.get_setting("pack_config"), "internet": dict(table)})
    row = hub.propose_internet(una, add=["a.org"])
    hub.approve_policy(finn, "internet", "allow_domains", row["version"])
    hub.pack.internet = dict(table)   # this process still holds the list it read before another approved a.org
    hub.refresh_internet(every=0)
    assert hub.pack.internet["allow_domains"] == ["a.org"]
    hub.pack.internet = dict(table)
    hub.refresh_internet()   # read a moment ago: not again at once
    assert hub.pack.internet["allow_domains"] == []


def test_an_approved_listing_without_files_takes_files_away_from_what_the_overlay_listed(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    hub.models = gateway(hub)
    hub.pack.models = {"hosted": [{"provider": "Anthropic", "region": "outside Canada", "models": [OPUS], "agents": ["yard-agent"],
                                   "files": True}]}
    assert hub.files_allowed("yard-agent", OPUS)
    row = hub.propose_hosted(una, "yard-agent", OPUS, files=False)
    assert hub.files_allowed("yard-agent", OPUS)   # not until it is approved
    hub.approve_policy(finn, "hosted", f"yard-agent|{OPUS}", row["version"])
    assert OPUS in hub.hosted_models("yard-agent") and not hub.files_allowed("yard-agent", OPUS)
    assert not hub.models.files_allowed({"id": "yard-agent"}, OPUS)
    # giving them back is a widening: it waits for approval too
    wide = hub.propose_hosted(una, "yard-agent", OPUS, files=True)
    assert not hub.files_allowed("yard-agent", OPUS)
    hub.approve_policy(finn, "hosted", f"yard-agent|{OPUS}", wide["version"])
    assert hub.files_allowed("yard-agent", OPUS)
    # taking the listing away leaves the overlay's own entry as it was
    gone = hub.propose_hosted(una, "yard-agent", OPUS, remove=True)
    hub.approve_policy(finn, "hosted", f"yard-agent|{OPUS}", gone["version"])
    assert hub.files_allowed("yard-agent", OPUS)


# ------------------------------------------------------------------------------------------ 4.4
def test_moving_an_agent_from_a_hosted_model_back_to_the_local_one_needs_no_second_approval(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    hub.models = gateway(hub)
    row = hub.propose_hosted(una, "yard-agent", OPUS)
    hub.approve_policy(finn, "hosted", f"yard-agent|{OPUS}", row["version"])
    proposed = hub.propose_agent_profile(una, "yard-agent", {"model": OPUS})
    assert proposed["status"] == "proposed"  # sending more outside waits for a second policy owner
    hub.approve_agent_profile(finn, "yard-agent", proposed["version"])
    assert M(hub, "yard-agent")["profile"]["model"] == OPUS
    back = hub.propose_agent_profile(una, "yard-agent", {"model": modelsmod.default_model()})
    assert back["status"] == "active" and M(hub, "yard-agent")["profile"]["model"] == modelsmod.default_model()
    assert hub.db.events.find_one({"action": "agent.profile_reduced", "subject": "member:yard-agent"})
    # and the other way is still a proposal; so is a change that also asks for more
    again = hub.propose_agent_profile(una, "yard-agent", {"model": OPUS})
    assert again["status"] == "proposed"


# ------------------------------------------------------------------------------------------ UI 7.2: a passphrase handed over
def test_a_member_admin_issues_a_passphrase_shown_once_and_never_kept(yard):  # noqa: F811
    hub, _ = yard
    una, mel = M(hub, "una"), M(hub, "mel")
    out = hub.issue_passphrase(una, "mel")
    given = out["passphrase"]
    assert len(given) >= 30 and hub.sign_in("mel", given)["id"] == "mel"
    # never on the track, in a notice or in the database
    dump = json.dumps([hub.db.events.find({}), hub.db.items.find({"assignee": "mel"}), hub.db.passphrases.find({})],
                      default=str)
    assert given not in dump
    note = [i for i in hub.db.items.find({"assignee": "mel"}) if "passphrase" in (i["title"] or "").lower()]
    assert note and hub.db.events.find_one({"action": "credential.passphrase_issued", "subject": "member:mel"})
    with pytest.raises(Denied):
        hub.issue_passphrase(una, "una")  # not for themselves
    with pytest.raises(Denied):
        hub.issue_passphrase(mel, "bo")  # not a member admin
    with pytest.raises(Invalid, match="not a person"):
        hub.issue_passphrase(una, "yard-agent")


def test_a_member_admin_who_is_not_a_policy_owner_issues_no_passphrase_to_a_policy_owner(yard):  # noqa: F811
    hub, _ = yard
    hub.authz.write([("organization:main", "member_admin", "member:mel")])   # Mel manages members; she does not own policy
    mel, una = M(hub, "mel"), M(hub, "una")
    assert hub.can(mel, "member_admin", "organization:main") and not hub.is_policy_owner(mel)
    with pytest.raises(Denied, match="approves changes as a policy owner and Mel Tanner does not"):
        hub.issue_passphrase(mel, "una")
    with pytest.raises(Denied, match="approves changes as a policy owner"):
        hub.issue_setup_code(mel, "una")
    assert hub.setup_code_refusal(mel, "una")["who"] == ["Finn Corkum"]   # someone who does may
    assert hub.issue_passphrase(una, "mel")["passphrase"]   # a policy owner issues to a member admin
    assert hub.issue_passphrase(mel, "bo")["passphrase"]    # and Mel to someone who holds no more than she does


def test_the_member_page_offers_it_shows_it_once_and_says_to_hand_it_over_privately(yard):  # noqa: F811
    hub, _ = yard
    app = _app(hub)
    code, _, page = app.handle("GET", "/team/mel", _as("una"), b"")
    assert code == 200 and b"Issue a passphrase" in page
    code, _, page = _post(app, "una", "/team/mel/issue-passphrase")
    text = page.decode()
    assert code == 200 and "shown once" in text and "privately" in text
    given = text.split("<pre>", 1)[1].split("</pre>", 1)[0]
    assert hub.sign_in("mel", given)["id"] == "mel"
    again = app.handle("GET", "/team/mel", _as("una"), b"")[2].decode()
    assert given not in again


# ------------------------------------------------------------------------------------------ the pages
def test_the_settings_pages_list_what_is_in_force_and_who_may_propose(yard):  # noqa: F811
    hub, _ = yard
    app = _app(hub)
    for path in ("/settings/data-classes", "/settings/roles", "/settings/data-location"):
        code, _, owner = app.handle("GET", path, _as("una"), b"")
        code2, _, other = app.handle("GET", path, _as("mel"), b"")
        assert code == 200 and code2 == 200
        assert b'method="post"' in owner and b'method="post"' not in other and b"You may read what is in force" in other
    code, _, landing = app.handle("GET", "/settings", _as("una"), b"")
    assert b"/settings/data-classes" in landing and b"/settings/roles" in landing and b"/settings/data-location" in landing
    assert b"NOVA_ALLOW_EXTERNAL_MODELS" not in app.handle("GET", "/settings/data-location", _as("una"), b"")[2]


def test_a_data_class_and_a_role_are_proposed_and_approved_on_the_pages(yard):  # noqa: F811
    hub, _ = yard
    app = _app(hub)
    code, _, page = _post(app, "una", "/settings/data-classes", name="Harbour permits", description="Permits", note="needed")
    assert code == 200 and b"Proposed" in page and b"Harbour permits" in page and b"Approve and sign" not in page
    code, _, page = app.handle("GET", "/settings/data-classes", _as("finn"), b"")
    assert b"Approve and sign" in page and b"Proposed by Una" in page
    code, headers, _ = _post(app, "finn", "/settings/policy/approve", kind="data_class", key="harbour-permits", version="1")
    assert code == 303 and "harbour-permits" in hub.data_class_ids()
    code, _, page = _post(app, "una", "/settings/roles", name="Permit clerk", description="Keeps permits",
                          **{"level-harbour-permits": "write", "level-berths": "read", "people_only": "1", "note": "ok"})
    assert code == 200 and b"Proposed" in page
    code, _, _ = _post(app, "finn", "/settings/policy/approve", kind="role", key="permit-clerk", version="1")
    assert code == 303 and hub.db.roles.get("permit-clerk")["people_only"] == 1
    assert hub.role_grants("permit-clerk")["write"] == ["harbour-permits"]
    code, _, page = _post(app, "una", "/settings/roles", name="", description="x")
    assert code == 422 and b"needs a name" in page


# ------------------------------------------------------------------------------------------ a role no definition offers grants nothing
def test_a_role_nothing_defines_any_more_grants_nothing_but_its_holders_keep_it(yard):  # noqa: F811
    hub, _ = yard
    hub.db.roles.insert({"_id": "old-clerk", "id": "old-clerk", "name": "Old clerk", "description": "", "module": "",
                         "people_only": 0, "made_by": None})   # a removed module's role: the row stays, no definition offers it
    hub.authz.write([("data_class:berths", "writer", "role:old-clerk#assignee"),   # a grant the overlay or a person gave it
                     ("organization:main", "policy_owner", "role:old-clerk#assignee"),
                     ("role:old-clerk", "assignee", "member:mel")])
    hub._defs_reset()
    mel = M(hub, "mel")
    assert "old-clerk" in hub.undefined_role_ids() and hub.roles_of("mel") == ["dock-office"]
    assert not hub.can(mel, "policy_owner", "organization:main") and not hub.is_policy_owner(mel)
    assert hub.can(mel, "writer", "data_class:berths")   # by dock-office's own grant: what the other role gave is not needed
    assert ("role:old-clerk", "assignee", "member:mel") in hub.authz.read(subject="member:mel")   # the assignment is kept
    hub.db.roles.set("old-clerk", {"made_by": "una"})   # defined again (a reinstall): all of it is back
    hub._defs_reset()
    assert hub.can(M(hub, "mel"), "policy_owner", "organization:main")

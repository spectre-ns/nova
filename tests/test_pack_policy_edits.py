"""Everything an overlay brings except its scripts can be changed from the web (owner 2026-12-11): its roles, their grants and its
access classes. A policy owner proposes a change to any of them and another approves it, as for ones made under Settings; the
approved change is the organization's version of that role or class. An upgrade of the overlay that changes one the organization
changed does not overwrite it: it proposes the overlay's new text beside the organization's, and a policy owner approves or
declines it. One the organization did not change takes the overlay's new text as it always did. The Settings page says what
the organization is built from (the base, each module, the overlay) and that these change by an upgrade, not on a page.

The boatyard (una and finn own policy; bo and mel do not) is the organization; the upgrade tests work on a scratch copy of it."""

import json
import shutil
import urllib.parse
from pathlib import Path

import pytest

from conftest import M
from nova import pack as packmod
from nova.hub import Hub, Invalid
from test_core_is_neutral import NEUTRAL, yard  # noqa: F401  (the boatyard, built once)
from test_load_order import make_module, make_root, modules_dir  # noqa: F401  (fixture)

FORM = {"content-type": "application/x-www-form-urlencoded"}


def _app(hub):
    from nova.web.server import App
    return App(hub, dev=True)


def _get(app, mid, path) -> str:
    code, _h, body = app.handle("GET", path, {"cookie": f"nova_as={mid}"}, b"")
    assert code == 200, (code, path)
    return body.decode()


def _post(app, mid, path, **form):
    headers = {"cookie": f"nova_as={mid}", "sec-fetch-site": "same-origin", **FORM}
    return app.handle("POST", path, headers, urllib.parse.urlencode(form).encode())


def _row(page: str, name: str) -> str:
    """The table row of the role or class named ``name`` on a settings page."""
    i = page.index(f'<th scope="row">{name}</th>')
    return page[i:page.index("</tr>", i)]


# ------------------------------------------------------------------------------------------ the pages
def test_an_overlay_role_offers_change_it_to_a_policy_owner_and_the_change_goes_through_approval(yard):  # noqa: F811
    hub, _ = yard
    app = _app(hub)
    assert "Change it" in _row(_get(app, "una", "/settings/roles"), "Shipwright")
    assert "Change it" not in _row(_get(app, "bo", "/settings/roles"), "Shipwright")  # not a policy owner
    assert _post(app, "bo", "/settings/roles", id="shipwright", name="Boat carpenter")[0] >= 400
    assert hub.db.roles.get("shipwright")["name"] == "Shipwright"
    code, _h, body = _post(app, "una", "/settings/roles", id="shipwright", name="Boat carpenter",
                           description="Builds and mends hulls", **{"level-berths": "write", "level-yardwork": "write"})
    assert code == 200 and "Proposed" in body.decode()
    assert hub.db.roles.get("shipwright")["name"] == "Shipwright"  # nothing changes until another policy owner approves
    assert not hub.can(M(hub, "bo"), "writer", "data_class:berths")
    waiting = _get(app, "finn", "/settings/roles")
    assert "Change the role Boat carpenter" in waiting and "Approve and sign" in waiting
    hub.approve_policy(M(hub, "finn"), "role", "shipwright", 1)
    row = hub.db.roles.get("shipwright")
    assert (row["name"], row["changed_by"], row["module"], row["made_by"]) == ("Boat carpenter", "una", "", None)
    assert row["pack_text"]["name"] == "Shipwright" and row["pack_text"]["read"] == ["berths"]  # what the overlay said then
    assert hub.can(M(hub, "bo"), "writer", "data_class:berths")  # bo is a shipwright: the grant is in force
    assert hub.role_grants("shipwright")["write"] == ["berths", "yardwork"] and hub.role_grants("shipwright")["read"] == []
    page = _row(_get(app, "una", "/settings/roles"), "Boat carpenter")
    assert "changed here from the organization&#x27;s overlay, proposed by Una" in page.replace("\n", " ") \
        or "changed here from the organization's overlay" in page


def test_a_role_changed_here_can_be_changed_again_and_put_back_as_the_overlay_has_it(yard):  # noqa: F811
    hub, _ = yard
    una, finn = M(hub, "una"), M(hub, "finn")
    hub.approve_policy(finn, "role", "shipwright", hub.propose_role(una, "shipwright", "Shipwright",
                                                                      "Estimates and does the work on a boat.",
                                                                      read=["berths"], write=[])["version"])
    assert hub.role_grants("shipwright") == {"read": ["berths"], "write": [], "policy_owner": False, "member_admin": False,
                                             "break_glass": False}  # yardwork taken back: it was the overlay's grant
    with pytest.raises(Invalid, match="nothing to propose"):
        hub.propose_role(una, "shipwright", "Shipwright", "Estimates and does the work on a boat.", read=["berths"])
    # put back as the overlay has it: the difference ends
    back = hub.propose_role(una, "shipwright", "Shipwright", "Estimates and does the work on a boat.", read=["berths"],
                            write=["yardwork"])
    hub.approve_policy(finn, "role", "shipwright", back["version"])
    row = hub.db.roles.get("shipwright")
    assert row["changed_by"] is None and row["pack_text"] is None


def test_an_overlay_access_class_offers_change_it_and_its_new_words_are_the_organizations(yard):  # noqa: F811
    hub, _ = yard
    app = _app(hub)
    assert "Change it" in _row(_get(app, "una", "/settings/data-classes"), "Berth holders and haul-outs")
    assert "Change it" not in _row(_get(app, "bo", "/settings/data-classes"), "Berth holders and haul-outs")
    assert _post(app, "una", "/settings/data-classes", id="berths", name="Berth holders", description="Who has a berth")[0] == 200
    assert hub.db.data_classes.get("berths")["name"] == "Berth holders and haul-outs"
    hub.approve_policy(M(hub, "finn"), "data_class", "berths", 1)
    row = hub.db.data_classes.get("berths")
    assert (row["name"], row["description"], row["changed_by"]) == ("Berth holders", "Who has a berth", "una")
    assert row["pack_text"] == {"name": "Berth holders and haul-outs", "description": ""}
    assert {d["id"]: d["name"] for d in hub.data_classes()}["berths"] == "Berth holders"
    assert "changed here from the organization" in _row(_get(app, "finn", "/settings/data-classes"), "Berth holders")


def test_a_role_a_module_brought_still_changes_only_by_an_upgrade_of_the_module(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = make_root(tmp_path, ["alpha"], requires=["alpha"])
    hub = Hub(None, pack=str(root))
    hub.install(str(root))
    app = _app(hub)
    assert "Change it" not in _row(_get(app, "lee", "/settings/roles"), "alpha-lead")
    with pytest.raises(Invalid, match="comes with the alpha module"):
        hub.propose_role(M(hub, "lee"), "alpha-lead", "Alpha lead")


# ------------------------------------------------------------------------------------------ the About card
def test_the_settings_page_says_what_the_organization_is_built_from_and_that_it_changes_by_an_upgrade(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    root = make_root(tmp_path, ["alpha"], requires=["alpha"])
    hub = Hub(None, pack=str(root))
    hub.install(str(root))
    page = " ".join(_get(_app(hub), "lee", "/settings").split())
    card = page[page.index("About this organization"):]
    assert f"Base</th><td>version {packmod.base_version()}</td>" in card
    assert f"<td>version {hub.module_version('alpha')}</td>" in card and "Module: " in card
    assert f"Overlay: {hub.pack.name}</th><td>version {hub.pack.version}</td>" in card
    assert "change when they are upgraded" in card
    assert "<form" not in card.split("</section>")[0]  # read-only: nothing to change there


# ------------------------------------------------------------------------------------------ an upgrade of the overlay
def _scratch(tmp_path, monkeypatch):
    """A copy of the boatyard's overlay in force, and a function that rewrites its pack.json."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.setattr(packmod, "MODULES_DIR", tmp_path / "no-modules")
    path = tmp_path / "yard"
    shutil.copytree(NEUTRAL, path)
    hub = Hub(None, pack=str(path))
    hub.install(str(path))

    def edit(fn):
        doc = json.loads((Path(path) / "pack.json").read_text())
        fn(doc)
        doc["version"] = str(int(doc.get("version", "1") or "1") + 1) if isinstance(doc.get("version", "1"), str) else 2
        (Path(path) / "pack.json").write_text(json.dumps(doc, indent=1))
        hub.review_pack(M(hub, "finn"))
        return hub.upgrade_pack(M(hub, "una"))
    return hub, edit


def _role(doc, rid):
    return next(r for r in doc["roles"] if r["id"] == rid)


def _class(doc, did):
    return next(d for d in doc["data_classes"] if d["id"] == did)


def test_an_upgrade_that_changes_a_role_the_organization_changed_proposes_the_difference_and_keeps_its_version(tmp_path, monkeypatch):
    hub, edit = _scratch(tmp_path, monkeypatch)
    una, finn = M(hub, "una"), M(hub, "finn")
    mine = hub.propose_role(una, "shipwright", "Boat carpenter", "Builds hulls", read=["berths"], write=["yardwork"])
    hub.approve_policy(finn, "role", "shipwright", mine["version"])

    def new_text(doc):
        _role(doc, "shipwright")["description"] = "Estimates, does the work and signs it off"
        doc["grants"]["shipwright"] = {"read": ["berths"], "write": []}   # the overlay now takes yardwork away
    done = edit(new_text)
    assert done["policy_proposed"] == ["role shipwright"]
    row = hub.db.roles.get("shipwright")
    assert (row["name"], row["description"]) == ("Boat carpenter", "Builds hulls")      # still the organization's
    assert hub.role_grants("shipwright")["write"] == ["yardwork"]                       # grants kept as changed here
    waiting = hub.policy_pending("role", "shipwright")
    assert waiting["author"] == "una" and waiting["payload"]["from_pack"] is True
    words = hub.policy_words(waiting)
    text = " ".join([words["title"], *words["lines"]])
    assert "Name: here, Boat carpenter; the overlay's new text, Shipwright" in text
    assert "here, Builds hulls; the overlay's new text, Estimates, does the work and signs it off" in text
    assert "Reads and changes: here, Yard jobs; the overlay's new text, nothing" in text
    assert "Declining keeps what was changed here" in text
    # the page shows it to the other policy owner, who approves it: the overlay's text replaces the organization's
    page = _get(_app(hub), "finn", "/settings/roles")
    assert "The overlay has a new text for the role Shipwright" in page and "Approve and sign" in page
    hub.approve_policy(finn, "role", "shipwright", waiting["version"])
    row = hub.db.roles.get("shipwright")
    assert (row["name"], row["description"], row["changed_by"]) == ("Shipwright", "Estimates, does the work and signs it off", None)
    assert hub.role_grants("shipwright")["write"] == []


def test_declining_the_overlays_new_text_keeps_the_organizations_and_the_overlay_is_not_asked_about_it_again(tmp_path, monkeypatch):
    hub, edit = _scratch(tmp_path, monkeypatch)
    una, finn = M(hub, "una"), M(hub, "finn")
    hub.approve_policy(finn, "role", "dock-office", hub.propose_role(una, "dock-office", "Front desk", "Greets", write=["berths"])["version"])
    done = edit(lambda doc: _role(doc, "dock-office").update(description="Signs up berth holders and books haul-outs"))
    assert done["policy_proposed"] == ["role dock-office"]
    waiting = hub.policy_pending("role", "dock-office")
    hub.withdraw_policy(finn, "role", "dock-office", waiting["version"], "we keep ours")
    assert hub.db.roles.get("dock-office")["name"] == "Front desk" and hub.policy_pending("role", "dock-office") is None
    # an upgrade that does not touch this role again asks nothing about it; one that does asks again
    assert edit(lambda doc: _role(doc, "yard-lead").update(description="Runs the yard"))["policy_proposed"] == []
    assert hub.db.roles.get("dock-office")["name"] == "Front desk"
    assert edit(lambda doc: _role(doc, "dock-office").update(description="Books haul-outs"))["policy_proposed"] == ["role dock-office"]


def test_an_upgrade_that_changes_a_role_nobody_changed_here_applies_as_it_always_did(tmp_path, monkeypatch):
    hub, edit = _scratch(tmp_path, monkeypatch)

    def new_text(doc):
        _role(doc, "shipwright")["description"] = "Does the work on a boat"
        doc["grants"]["shipwright"] = {"read": ["berths", "yardwork"], "write": []}
    done = edit(new_text)
    assert done["policy_proposed"] == []
    row = hub.db.roles.get("shipwright")
    assert row["description"] == "Does the work on a boat" and not row.get("changed_by")
    assert hub.role_grants("shipwright") == {"read": ["berths", "yardwork"], "write": [], "policy_owner": False,
                                             "member_admin": False, "break_glass": False}


def test_an_upgrade_that_changes_an_access_class_the_organization_changed_proposes_it_and_one_nobody_changed_applies(tmp_path, monkeypatch):
    hub, edit = _scratch(tmp_path, monkeypatch)
    una, finn = M(hub, "una"), M(hub, "finn")
    hub.approve_policy(finn, "data_class", "berths", hub.propose_data_class(una, "berths", "Berth holders", "Who has a berth")["version"])

    def new_text(doc):
        _class(doc, "berths")["name"] = "Berths and haul-outs"
        _class(doc, "yardwork")["name"] = "Work on boats"
    done = edit(new_text)
    assert done["policy_proposed"] == ["access class berths"]
    assert hub.db.data_classes.get("berths")["name"] == "Berth holders"        # the organization's, kept
    assert hub.db.data_classes.get("yardwork")["name"] == "Work on boats"      # nobody changed it: applied
    words = hub.policy_words(hub.policy_pending("data_class", "berths"))
    assert "Name: here, Berth holders; the overlay's new text, Berths and haul-outs" in words["lines"]
    hub.approve_policy(finn, "data_class", "berths", hub.policy_pending("data_class", "berths")["version"])
    row = hub.db.data_classes.get("berths")
    assert row["name"] == "Berths and haul-outs" and row["changed_by"] is None

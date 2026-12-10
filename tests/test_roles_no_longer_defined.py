"""A role no definition offers any more (its module was removed, or the organization stopped defining it) is not shown on
the people who held it and gives nothing new, and the assignments are taken away on the track, with the reason."""
import json

import pytest

from conftest import M
from nova.hub import Hub, Invalid
from test_load_order import make_module, make_root, modules_dir  # noqa: F401  (fixture)
from test_pack_fixes import _firm_with, _tiny

ROLE = "tiny-a-checker"


def _with_a_role(mods, name="tiny-a"):
    """The tiny module ``name`` as it ships a role of its own."""
    path = mods / name / "module.json"
    doc = json.loads(path.read_text())
    doc["roles"] = [{"id": ROLE, "name": "Tiny checker", "description": "Checks the tiny things."}]
    path.write_text(json.dumps(doc))


def _firm_with_the_role(tmp_path, monkeypatch):
    """The firm with the module tiny-a installed, with the role, held by one person (and not by the actor)."""
    from nova import pack as packmod
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    hub, mods = _firm_with(tmp_path, monkeypatch)
    _tiny(mods, "tiny-a")
    _with_a_role(mods)
    hub.approve_module_code(M(hub, "dr-amara"), "tiny-a")
    hub.install_module(M(hub, "rana"), "tiny-a")
    keeper = next(m["id"] for m in hub.members("person") if m["id"] not in ("rana", "dr-amara"))
    hub.set_roles(M(hub, "rana"), keeper, [*hub.member(keeper)["roles"], ROLE])
    assert ROLE in hub.member(keeper)["roles"]
    return hub, mods, keeper


def _taken_away(hub, mid):
    return [e for e in hub.track.list(limit=200) if e["action"] == "member.roles_changed"
            and e["subject"] == f"member:{mid}" and ROLE in (e["data"].get("removed") or [])]


def test_removing_the_module_takes_its_role_off_people_on_the_track(tmp_path, monkeypatch):
    hub, mods, keeper = _firm_with_the_role(tmp_path, monkeypatch)
    others = [r for r in hub.member(keeper)["roles"] if r != ROLE]
    hub.uninstall_module(M(hub, "rana"), "tiny-a", "not used")
    assert ROLE not in hub.member(keeper)["roles"] and hub.member(keeper)["roles"] == others
    assert ROLE not in {r["id"] for r in hub.roles()}
    assert not hub.authz.read(obj=f"role:{ROLE}", relation="assignee")
    said = _taken_away(hub, keeper)
    assert len(said) == 1 and "no longer defined" in said[0]["data"]["why"]
    with pytest.raises(Invalid):  # nobody is given it again
        hub.set_roles(M(hub, "rana"), keeper, [*others, ROLE])


def test_a_role_nothing_offers_is_hidden_and_cleaned_when_the_hub_opens(tmp_path, monkeypatch):
    """An organization whose module went away without the clean-up (made before it existed): shown without the role at
    once, and the assignment is taken away at the next start, once."""
    hub, mods, keeper = _firm_with_the_role(tmp_path, monkeypatch)
    hub.db.set_setting("modules", [])  # the module is gone from the organization, nothing else was done
    with monkeypatch.context() as m:  # a start of the older Nova: it opens the organization and cleans nothing
        m.setattr(Hub, "retire_undefined_role_assignments", lambda self, *a, **k: {})
        older = Hub(tmp_path / "state")
    assert ROLE not in older.member(keeper)["roles"] and ROLE not in {r["id"] for r in older.roles()}
    assert older.authz.read(obj=f"role:{ROLE}", relation="assignee")  # still stored: it grants nothing new, but is there
    again = Hub(tmp_path / "state")
    assert not again.authz.read(obj=f"role:{ROLE}", relation="assignee")
    assert len(_taken_away(again, keeper)) == 1
    assert len(_taken_away(Hub(tmp_path / "state"), keeper)) == 1  # a third start finds nothing to do


def test_a_module_installed_but_not_running_keeps_its_roles_on_people(tmp_path, monkeypatch):
    """Its code did not load (a folder gone): the module is still installed, so its role is not called undefined."""
    import shutil
    hub, mods, keeper = _firm_with_the_role(tmp_path, monkeypatch)
    shutil.rmtree(mods / "tiny-a")
    again = Hub(tmp_path / "state")
    assert "tiny-a" in again.module_problems
    assert ROLE in again.member(keeper)["roles"] and not _taken_away(again, keeper)


def test_an_overlay_upgrade_that_stops_defining_a_role_takes_it_off_people(tmp_path, modules_dir):  # noqa: F811
    make_module(modules_dir, "alpha")
    own = '\n[[roles]]\nid = "own"\nname = "Own"\ndescription = "x"\n'
    root = make_root(tmp_path, ["alpha"], requires=["alpha"], extra=own)
    h = Hub(None, pack=str(root))
    h.install(str(root))
    h.set_roles(M(h, "lee"), "kai", ["alpha-lead", "own"])
    assert h.member("kai")["roles"] == ["alpha-lead", "own"]
    (root / "pack.toml").write_text((root / "pack.toml").read_text().replace(own, "\n"))
    h.review_pack(M(h, "kai"))
    h.upgrade_pack(M(h, "lee"))
    assert h.member("kai")["roles"] == ["alpha-lead"] and "own" not in {r["id"] for r in h.roles()}
    assert h.member("lee")["roles"] == ["alpha-lead"]  # what the organization still defines stays
    ev = [e for e in h.track.list(limit=100) if e["action"] == "member.roles_changed" and e["data"].get("removed") == ["own"]]
    assert [e["subject"] for e in ev] == ["member:kai"] and "no longer defined" in ev[0]["data"]["why"]

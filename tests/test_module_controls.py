"""Removing a module is a decision of two policy owners, and what it leaves stays readable: its records open (the record page, its key,
a search), its work under way is named when it stops the removal, and nothing of it is written any more."""

import pytest

from conftest import M
from nova import pack as packmod
from nova.hub import Denied, Hub, Invalid
from nova.web.server import App
from test_load_order import make_module, make_root, modules_dir  # noqa: F401  (fixture)
from test_overlay_replace import with_extras


@pytest.fixture
def firm(tmp_path, modules_dir):  # noqa: F811
    """An organization over the module alpha (a record type with a key, and a workflow) and beta; Lee and Kai are its policy owners."""
    d = with_extras(modules_dir)
    t = d / "types" / "Alpha.toml"
    t.write_text(t.read_text().replace("strict = true", 'strict = true\nkey = "ALP"'))
    make_module(modules_dir, "beta")
    root = make_root(tmp_path, ["alpha", "beta"], requires=["beta"])
    h = Hub(None, pack=str(root))
    h.install(str(root))
    return h


def _asked(firm, **kw):
    return firm.uninstall_module(M(firm, "lee"), "alpha", "not used", **kw)


def test_asking_to_remove_a_module_waits_for_a_second_policy_owner(firm):
    lee, kai = M(firm, "lee"), M(firm, "kai")
    got = _asked(firm)
    assert got["proposed"] is True and "alpha" in firm.installed_modules()
    assert firm.module_removal_request("alpha")["by"] == "lee"
    assert [w["what"] for w in firm.waiting_approvals(kai)] == ["Removing the alpha module"] and not firm.waiting_approvals(lee)
    with pytest.raises(Invalid, match="already asked for"):
        firm.uninstall_module(kai, "alpha")
    with pytest.raises(Denied, match="other than the one who asked"):
        firm.approve_module_removal(lee, "alpha")
    assert "alpha" in firm.installed_modules()
    firm.approve_module_removal(kai, "alpha")
    assert "alpha" not in firm.installed_modules() and firm.module_removal_request("alpha") is None
    (removed,) = [e for e in firm.track.list(limit=100) if e["action"] == "module.removed"]
    assert removed["actor"] == "kai" and removed["data"]["asked_by"] == "lee" and removed["data"]["reason"] == "not used"
    assert not firm.waiting_approvals(kai)   # answered: nothing waits any more
    assert firm.track.verify()["ok"]


def test_the_ask_to_remove_a_module_is_taken_back_by_whoever_asked(firm):
    lee, kai = M(firm, "lee"), M(firm, "kai")
    _asked(firm)
    firm.withdraw_module_removal(lee, "alpha")
    assert firm.module_removal_request("alpha") is None and "alpha" in firm.installed_modules()
    with pytest.raises(Invalid, match="nobody has asked"):
        firm.approve_module_removal(kai, "alpha")
    assert not firm.waiting_approvals(kai)


def test_a_module_is_refused_in_words_when_work_is_under_way_and_the_work_is_named(firm):
    lee = M(firm, "lee")
    alpha = firm.create_record(lee, "Alpha", {"name": "Boiler"})
    run = firm.engine.start(lee, "alpha-flow", record=f"Alpha/{alpha['id']}")
    with pytest.raises(Invalid) as e:
        _asked(firm)
    said = str(e.value)
    assert "its work is under way (1 running)" in said and (run.get("title") or "alpha-flow") in said
    assert firm.module_removal_request("alpha") is None


def test_work_started_after_the_ask_stops_the_approval_and_names_it(firm):
    lee, kai = M(firm, "lee"), M(firm, "kai")
    _asked(firm)
    alpha = firm.create_record(lee, "Alpha", {"name": "Pump"})
    firm.engine.start(lee, "alpha-flow", record=f"Alpha/{alpha['id']}")
    with pytest.raises(Invalid, match="its work is under way"):
        firm.approve_module_removal(kai, "alpha")
    assert "alpha" in firm.installed_modules()


def test_a_removed_modules_records_open_by_page_key_and_search_and_are_not_written(firm):
    lee, kai = M(firm, "lee"), M(firm, "kai")
    made = firm.create_record(lee, "Alpha", {"name": "Boiler"})
    ref = f"Alpha/{made['id']}"
    key = firm.records.read("Alpha", made["id"])["meta"]["key"]
    _asked(firm)
    firm.approve_module_removal(kai, "alpha")
    assert firm.record_type("Alpha") is None   # no longer a kind of record the organization makes
    firm.authz.write([("data_class:alpha-data", "reader", "role:alpha-lead#assignee")])   # the organization keeps them readable by its own grant
    assert firm.read_record(lee, ref)["name"] == "Boiler"
    assert firm.find_key(lee, key)["ref"] == ref
    assert ref in [f"Alpha/{r['id']}" for r in firm.search_records(lee, "Alpha", limit=None)]
    page = str(App(firm, dev=False).page_record({"me": lee, "query": {}, "path": "/records/" + ref, "headers": {}}, "Alpha", made["id"]))
    assert "Boiler" in page and key in page
    assert "belongs to a module that was removed" in page, page[page.find("<main"):][:1500]   # it says the kind of record was taken out with its module
    assert 'href="/records/Alpha/' + made["id"] + '/edit"' not in page
    with pytest.raises(Invalid, match="no longer"):
        firm.update_record(lee, ref, {"name": "Changed"})
    with pytest.raises(Invalid, match="no longer"):
        firm.create_record(lee, "Alpha", {"name": "New"})

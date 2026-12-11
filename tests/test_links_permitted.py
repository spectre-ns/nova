"""Permissible links: a type lists the link kinds it permits and the types each may point at (``[links]`` or
``[[link]]``), a type under another inherits them and may add or narrow, a module's types point only at the core's,
its own and its required modules', and the core checks each link when made, tracking it on both records."""
import pytest

from nova import definitions, remarks, schema
from nova.hub import Invalid

from conftest import M, remove_module


def install(hub, name, by="rana"):
    """A policy owner installs a module whose code another policy owner reviewed first."""
    hub.approve_module_code(M(hub, "amara" if by != "amara" else "rana"), name)
    return hub.install_module(M(hub, by), name)

def head(tid="X", extends=None):
    """A record type's first lines: one of its own with a field, or one under ``extends`` (it has its parent's)."""
    top = f'id = "{tid}"\nlabel = "{tid}"\ndata_class = "documents"\n'
    return top + (f'extends = "{extends}"\n' if extends else '[[field]]\nname = "title"\ntype = "text"\n')


def rels(rt):
    return {x["rel"]: x for x in rt.links}


# --------------------------------------------------------------------------------------------- the two forms
def test_the_links_table_and_the_link_tables_make_the_same_links():
    short = schema.parse(head() + '[links]\nblocks = ["Leg", "Fault"]\nrelates = { to = ["A"], many = false, back = "Seen by" }\n')
    long = schema.parse(head() + '[[link]]\nrel = "blocks"\nto = ["Leg", "Fault"]\n'
                        '[[link]]\nrel = "relates"\nto = ["A"]\nmany = false\nback = "Seen by"\n')
    assert short.links == long.links
    assert rels(short)["blocks"]["to"] == ["Leg", "Fault"] and rels(short)["relates"]["many"] is False
    both = schema.parse(head() + '[links]\nblocks = ["A"]\n[[link]]\nrel = "other"\nto = ["B"]\n')
    assert sorted(rels(both)) == ["blocks", "other"]
    assert sorted(x["rel"] for x in both.allowed_links()) == ["blocks", "other"]


def test_a_link_written_in_both_forms_or_wrongly_is_refused():
    for src, says in ((head() + '[links]\nblocks = ["A"]\n[[link]]\nrel = "blocks"\nto = ["A"]\n', "written twice"),
                      (head() + '[links]\nblocks = 3\n', "record types it may point at"),
                      (head() + '[links]\nBlocks = ["A"]\n', "rel is lowercase"),
                      (head() + '[links]\nblocks = []\n', "to is the record type"),
                      (head() + '[links]\nblocks = { to = ["A"], colour = "red" }\n', "colour")):
        with pytest.raises(schema.DefinitionError, match=says):
            schema.parse(src)


def test_a_module_extension_may_write_the_links_table_beside_a_links_table_of_the_types_own():
    own = remarks.loads(head() + '[links]\nblocks = ["A"]\n')
    frag = {"links": {"budget": ["Document"], "sees": {"to": ["B"], "many": False}}}
    folded = definitions.fold_links(frag)
    assert "links" not in folded
    own["link"] = [*schema.fold_links_table({"links": own.pop("links")}, [])["link"], *folded["link"]]
    rt = schema.parse(remarks.dumps(own))
    assert sorted(rels(rt)) == ["blocks", "budget", "sees"] and rels(rt)["sees"]["many"] is False
    spelled = {"link": [{"rel": "a", "to": ["B"]}]}
    assert definitions.fold_links(spelled) == spelled
    assert {x["rel"] for x in folded["link"]} == {"budget", "sees"}


# --------------------------------------------------------------------------------------------- inheritance
def _family(child: str) -> dict:
    return schema.parse_all({"P": head("P") + '[links]\nblocks = ["Leg", "Fault", "Trip"]\nrelates = ["Leg"]\n',
                             "C": child})


def test_a_type_under_another_inherits_its_links_and_adds_its_own():
    out = _family(head("C", "P") + '[links]\nbudget = ["Document"]\n')
    assert sorted(rels(out["C"])) == ["blocks", "budget", "relates"]
    assert rels(out["C"])["blocks"]["to"] == ["Leg", "Fault", "Trip"] and sorted(rels(out["P"])) == ["blocks", "relates"]


def test_a_type_under_another_narrows_a_link_to_some_of_its_targets():
    out = _family(head("C", "P") + '[links]\nblocks = ["Leg", "Fault"]\n')
    assert rels(out["C"])["blocks"]["to"] == ["Leg", "Fault"] and rels(out["P"])["blocks"]["to"] == ["Leg", "Fault", "Trip"]
    assert rels(out["C"])["blocks"]["label"] == "Blocks"       # what it does not say stays its parent's


def test_a_type_under_another_may_not_make_a_single_link_many_and_may_make_many_single():
    src = {"P": head("P") + '[links]\none = { to = ["A"], many = false }\nmore = { to = ["A"] }\n'}
    ok = schema.parse_all({**src, "C": head("C", "P") + '[links]\nmore = { to = ["A"], many = false }\n'})
    assert rels(ok["C"])["more"]["many"] is False and rels(ok["C"])["one"]["many"] is False
    with pytest.raises(schema.DefinitionError, match="does not allow more"):
        schema.parse_all({**src, "C": head("C", "P") + '[links]\none = { to = ["A"], many = true }\n'})


def test_a_link_to_any_type_may_be_narrowed_to_some():
    out = schema.parse_all({"P": head("P") + '[links]\nrelates = ["*"]\n',
                            "C": head("C", "P") + '[links]\nrelates = ["Leg"]\n'})
    assert rels(out["C"])["relates"]["to"] == ["Leg"]


# --------------------------------------------------------------------------------------------- modules reach
@pytest.fixture
def mods(tmp_path, monkeypatch):
    """A modules directory of our own, holding a copy of dms, that tests add modules to."""
    import shutil
    from nova import pack as packmod
    d = tmp_path / "modules"
    for name in ("dms",):
        shutil.copytree(packmod.MODULES_DIR / name, d / name)
    monkeypatch.setattr(packmod, "MODULES_DIR", d)
    return d


def _module(mods, mid, types, requires=(), extends=None):
    m = mods / mid
    (m / "types").mkdir(parents=True)
    req = ", ".join(f'"{r}"' for r in requires)
    (m / "module.toml").write_text(f'[module]\nid = "{mid}"\nname = "{mid}"\nversion = "1"\nrequires = [{req}]\n')
    for tid, extra in types.items():
        (m / "types" / f"{tid}.toml").write_text(head(tid) + extra)
    for tid, text in (extends or {}).items():
        (m / "extends" / "types").mkdir(parents=True, exist_ok=True)
        (m / "extends" / "types" / f"{tid}.toml").write_text(text)
    return m


def test_a_modules_type_points_only_at_core_types_its_own_modules_and_those_it_requires(hub, mods):
    install(hub, "dms")
    _module(mods, "lk-own", {"Lone": '[links]\nsees = ["Lone", "Record"]\n'})
    install(hub, "lk-own")                     # its own type, and the core's Record
    _module(mods, "lk-out", {"Wanders": '[links]\nsees = ["Document"]\n'})   # dms, not required
    with pytest.raises(Invalid) as exc:
        install(hub, "lk-out")
    assert any("Document is the dms module's" in p and "stands on its own" in p for p in exc.value.problems), exc.value.problems
    assert not hub.record_type("Wanders")
    _module(mods, "lk-needs", {"Needs": '[links]\nsees = ["Document"]\n'}, requires=["dms"])
    install(hub, "lk-needs")
    assert rels(hub.record_type("Needs"))["sees"]["to"] == ["Document"]


def test_any_type_is_not_a_module_links_target(hub, mods):
    _module(mods, "lk-star", {"Wild": '[[link]]\nrel = "sees"\nto = ["*"]\n'})
    with pytest.raises(Invalid) as exc:
        install(hub, "lk-star")
    assert any('"*"' in p and "organization's own" in p for p in exc.value.problems), exc.value.problems


def test_a_module_that_adds_a_link_to_a_type_it_does_not_own_reaches_as_far_as_it_does(hub, mods):
    _module(mods, "lk-anchor", {"Anchor": ""})
    install(hub, "dms")
    install(hub, "lk-anchor")
    _module(mods, "lk-ext", {}, requires=["lk-anchor", "dms"],
            extends={"Anchor": '[links]\nbudget = ["Document"]\n'})
    install(hub, "lk-ext")
    base = hub.record_type("Anchor")
    assert rels(base)["budget"]["to"] == ["Document"]
    src = next(v for v in hub.definition_versions("type", "Anchor") if v["status"] == "active")["source"]
    assert [mid for mid, _ in schema.module_additions(src)] == ["lk-ext"] and "added_by" in src and '"link"' in src
    remove_module(hub, M(hub, "rana"), "lk-ext", "no longer needed")
    assert not rels(hub.record_type("Anchor"))
    _module(mods, "lk-ext2", {}, requires=["lk-anchor"], extends={"Anchor": '[links]\nbudget = ["Document"]\n'})
    with pytest.raises(Invalid) as exc:       # it does not stand on dms: its addition does not reach Document
        install(hub, "lk-ext2")
    assert any("Document is the dms module's" in p for p in exc.value.problems), exc.value.problems


def test_a_module_type_under_a_type_another_module_gave_a_link_takes_the_link_as_its_parent_has_it(hub, mods):
    install(hub, "dms")
    _module(mods, "lk-anchor", {"Anchor": ""})
    install(hub, "lk-anchor")
    _module(mods, "lk-ext", {}, requires=["lk-anchor", "dms"], extends={"Anchor": '[links]\nbudget = ["Document"]\n'})
    install(hub, "lk-ext")  # Anchor now points at a dms type, by a module that stands on dms
    kid = _module(mods, "lk-kid", {}, requires=["lk-anchor"])  # which stands on lk-anchor alone
    (kid / "types" / "Kid.toml").write_text('id = "Kid"\nextends = "Anchor"\nlabel = "Kid"\n')
    install(hub, "lk-kid")
    assert rels(hub.record_type("Kid"))["budget"]["to"] == ["Document"]  # the link is its parent's, checked there
    worse = _module(mods, "lk-worse", {}, requires=["lk-anchor"])  # its own link to dms is its own to answer for
    (worse / "types" / "Worse.toml").write_text('id = "Worse"\nextends = "Anchor"\nlabel = "Worse"\n'
                                                '[links]\nbudget = ["Document", "Kid"]\n')
    with pytest.raises(Invalid) as exc:
        install(hub, "lk-worse")
    assert any("Document is the dms module's" in p for p in exc.value.problems), exc.value.problems


def test_a_type_under_another_narrows_a_link_to_the_types_under_the_parent_s_and_never_to_others(hub):
    plain = 'data_class = "workshop-service"\n[[field]]\nname = "name"\n'
    short = 'id = "Short"\nextends = "Leg"\nkey = "SHT"\n'
    for src, tid in ((f'id = "Stop"\nkey = "STP"\n{plain}', "Stop"),
                     (f'id = "Leg"\nkey = "LEG"\n{plain}[links]\nblocks = ["Leg", "Stop"]\n', "Leg"),
                     (f'id = "Other"\nkey = "OTH"\n{plain}', "Other"),
                     ('id = "Stub"\nextends = "Stop"\nkey = "STB"\n', "Stub")):
        hub.approve(M(hub, "amara"), "type", tid, hub.propose("type", M(hub, "rana"), src)["version"])
    got = hub.check_definition("type", short + '[links]\nblocks = ["Stub"]\n')  # a type under one the parent names
    assert [x["to"] for x in got.links if x["rel"] == "blocks"] == [["Stub"]]
    got = hub.check_definition("type", short + '[links]\nblocks = ["Short"]\n')  # itself: under what the parent is
    assert [x["to"] for x in got.links if x["rel"] == "blocks"] == [["Short"]]
    with pytest.raises(schema.DefinitionError) as e:
        hub.check_definition("type", short + '[links]\nblocks = ["Stub", "Other"]\n')
    assert e.value.problems == ["link 'blocks' is Leg's, which points at Leg, Stop: a type under it narrows a link to "
                                "some of those (or to types under them), not to Other"]


def test_an_organizations_own_type_may_point_anywhere_and_a_child_of_a_modules_type_may_add_a_link_to_a_module_it_uses(hub, mods):
    install(hub, "dms")
    _module(mods, "lk-anchor", {"Anchor": '[links]\nsees = ["Anchor"]\n'})
    install(hub, "lk-anchor")
    rt = hub.check_definition("type", head("Mine", "Anchor") + '[links]\nbudget = ["Document"]\nsees = ["Mine"]\n')
    assert rels(rt)["budget"]["to"] == ["Document"] and rels(rt)["sees"]["to"] == ["Mine"]


def test_the_core_refuses_a_link_its_type_does_not_permit_and_tracks_one_it_does_on_both_records(hub):
    amara = M(hub, "amara")
    pat = "Customer/" + next(r for r in hub.records.search("Customer", limit=None))["id"]
    ref = "ServiceRequest/" + hub.create_record(amara, "ServiceRequest", {
        "status": "draft", "intent": "order", "subject": {"reference": pat}, "code": {"text": "Cardiology"}},
        start_workflow=False)["id"]
    obs = "Reading/" + next(r for r in hub.records.search("Reading", limit=None))["id"]
    with pytest.raises(Invalid, match="no link"):
        hub.link(amara, ref, "blocks", obs)                    # a rel the type does not permit
    with pytest.raises(Invalid, match="not a"):
        hub.link(amara, ref, "report", obs)                    # a target type it does not permit
    hub.link(amara, ref, "sent-with", obs)
    for subject, who in ((ref, obs), (obs, ref)):
        (e,) = [e for e in hub.db.events.find({"subject": subject, "action": "record.linked"})]
        assert e["data"]["rel"] == "sent-with" and (e["data"].get("to") == obs or e["data"].get("from") == ref)
    assert {x["ref"] for x in hub.linked(amara, obs)} >= {ref}      # the backlink on the target
    hub.unlink(amara, ref, "sent-with", obs)
    for subject in (ref, obs):
        assert hub.db.events.count({"subject": subject, "action": "record.unlinked"}) == 1
    assert not [x for x in hub.linked(amara, obs) if x["ref"] == ref]

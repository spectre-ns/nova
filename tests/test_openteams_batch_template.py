"""The openteams overlay's SBIR batch template: an invented Word template ("Monthly summary.dotx") built in code, kept as a
Template ("SBIR monthly batch") in a document space of its own, made once, released in the demo by two different people and
left a draft anywhere else, and made into a package of drafts by dms's copy_tree. Everything is invented; no file is kept."""
import io
import zipfile

import pytest

from conftest import M, snapshot_hub
from dmstree import read, ref, tree_of, use
from nova.hub import Invalid
from test_dms_templates import fake  # noqa: F401  (a fake Collabora, for reading a template's fields)

TAGS = ["month", "topic_count", "programs", "summary"]


@pytest.fixture
def team(monkeypatch):
    """OpenTeams without its demo: Priya and Ethan may write and release documents."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("openteams:batch-template", "openteams", lambda h: h.install("openteams"))


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("openteams:sbir-demo", "openteams", lambda h: h.install("openteams", demo=True))


def dms_lib(h):
    """The dms module's lib/ as it runs in this hub."""
    return next(m for m in h.pack.modules if m.id == "dms").module.lib


def tpl(h):
    return h.pack.scripts.sbir_templates


def templates(h):
    return h.records.search("Template", limit=None)


def test_the_monthly_summary_passes_the_template_check_and_has_the_four_fields(team, fake):
    fake()
    data = tpl(team).monthly_summary()
    dms = dms_lib(team)
    assert dms.template_check.file_problems(data, "dotx") == []
    got = dms.templates.read_fields(data, "dotx")
    assert [f["tag"] for f in got["fields"]] == TAGS
    assert all(f["guidance"] for f in got["fields"]) and got["skipped"] == []
    assert zipfile.ZipFile(io.BytesIO(data)).testzip() is None
    body = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    assert '<w:t xml:space="preserve">Month: </w:t>' in body   # Word keeps the space between a label and its value


def test_ensuring_it_twice_makes_one_template_with_one_document_and_one_file(team):
    first = tpl(team).ensure_batch_template(team, M(team, "priya"))
    again = tpl(team).ensure_batch_template(team, M(team, "priya"))
    assert first["made"] and not again["made"] and first["template"] == again["template"]
    assert first["document"] == again["document"]
    (t,) = templates(team)
    assert t["title"] == "SBIR monthly batch" and t["keeper"] == "priya"
    assert [s["name"] for s in team.records.search("DocumentSpace", limit=None)] == ["Templates"]
    assert [d["title"] for d in team.records.search("Document", limit=None)] == ["Monthly summary"]
    (d,) = team.records.search("Document", limit=None)
    assert d["file"]["name"] == "Monthly summary.dotx"


def test_outside_a_demo_it_is_a_draft_and_never_released_by_the_code(team):
    got = tpl(team).ensure_batch_template(team, M(team, "priya"))
    assert got["status"] == "draft" and read(team, got["template"])["status"] == "draft"
    assert tpl(team).ensure_batch_template(team, M(team, "priya"))["status"] == "draft"
    with pytest.raises(Invalid):   # the person who wrote it never releases it
        tpl(team).ensure_batch_template(team, M(team, "priya"), M(team, "priya"))


def test_the_demo_releases_it_with_two_different_people_and_the_workflow_finds_it_by_its_title(demo):
    got = tpl(demo).ensure_demo_batch_template(demo, "priya")
    assert got["made"] is False and got["status"] == "released"      # the demo install made it already: found, not made again
    (t,) = templates(demo)
    assert t["status"] == "released" and t["revision"] == 1
    info, why = dms_lib(demo).folders.released_revision(demo, M(demo, "priya"), ref(t))
    assert why == "" and info["signature"]["by"] != t["keeper"] and info["signature"]["valid"]
    assert len([d for d in demo.records.search("Document", limit=None)]) == 1
    assert dms_lib(demo).folders.find_template(demo, "SBIR monthly batch") == (ref(t), "")   # what the batch workflow's dms.make-package finds by its title


def test_a_draft_left_by_an_operator_is_released_later_by_asking_for_it(team):
    tpl(team).ensure_batch_template(team, M(team, "priya"))
    got = tpl(team).ensure_batch_template(team, M(team, "priya"), M(team, "ethan"))
    assert got["made"] is False and got["status"] == "released" and len(templates(team)) == 1


def test_using_the_template_makes_a_package_with_a_monthly_summary_docx_to_fill(demo):
    """Through Use this template, whose action is dms's copy_tree in mode use (a retry makes nothing twice)."""
    (t,) = templates(demo)
    where = ref(demo.records.search("DocumentSpace", limit=None)[0])
    _, got = use(demo, ref(t), "December review", where=where, keeper="priya", who="priya")   # dms.use-template: copy_tree, mode "use"
    assert got["gaps"] == [] and got["documents"] == 1 and got["revision"] == 1
    made = tree_of(demo, got["package"])
    assert list(made) == [("Monthly summary",)]
    d = made[("Monthly summary",)]
    assert d["file"]["name"] == "Monthly summary.docx" and d["to_fill"] is True and d["status"] == "draft"
    data, _ = demo.read_file(M(demo, "priya"), f"Document/{d['id']}", d["file"]["blob"])
    assert b"wordprocessingml.document.main+xml" in zipfile.ZipFile(io.BytesIO(data)).read("[Content_Types].xml")


def test_the_operator_script_loads_the_overlays_file_and_makes_the_same_template_once(team):
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / "scripts" / "laptop-sbir-template.py"
    spec = importlib.util.spec_from_file_location("laptop_sbir_template", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    mod = cli.load()                                   # the file read from the checkout, outside the hub's reviewed scripts
    first = mod.ensure_batch_template(team, M(team, "priya"))
    second = mod.ensure_batch_template(team, M(team, "priya"))
    assert first["made"] and not second["made"] and len(templates(team)) == 1 and second["status"] == "draft"

"""The OpenTeams overlay's SBIR opportunities (its own types, workflows, skills, views and scripts, built on document control): the
monthly batch of new SBIR topics (collected by a stand-in or a fake SBIR.gov, or read from an export), the analyst's review written
as a draft into the batch's own Word document for a person to keep, the proposals made from the topics assigned in the table of its
Word document, and each proposal's walk through SME and management review to the agency's answer.

The overlay is installed without its demo, then given the company's pages. Priya leads, Ethan and Chloe are SMEs, Daniel is a manager,
Jacob holds nothing of it. The model is a stand-in (STANDINS["openteams-sbir-review"], ["openteams-sbir-application"]) and SBIR.gov is
a fake client: nothing leaves this machine."""

import csv
import io
import json
import html
import re
import threading
import zipfile
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

import defs
from conftest import item_for, make_doc, quiet, snapshot_hub
from nova import engine as engmod, keep, pack as packmod, remarks, schema, web_access, workflows
from nova.agents.runner import run_all_local
from nova.hub import Denied, Invalid, member_ref
from nova.web.server import App, make_handler
from test_dms_templates import fake as collabora  # noqa: F401  (a fake Collabora, to fill the batch's Monthly summary)
from test_web import call, token

ROOT = Path(__file__).parent.parent
OVERLAY = ROOT / "overlays" / "openteams"
AGENT = "sbir-analyst"
NOON = datetime(2026, 12, 1, 9, 0)
KEYWORDS = ["open-source", "python", "machine learning", "cloud", "scientific", "sensor", "software", "simulation"]
# What the company has done, as controlled documents of an invented company, made generic for the tests (the analyst draws on documents in
# force, never on a page of any other kind): released by ``company_documents`` where a test needs the stand-in analyst to find a fit.
COMPANY_DOCUMENTS = {
    'Capability statement (invented)': 'Harbor Lane Labs builds and maintains open-source software and the cloud infrastructure it runs on. The clients and projects named here are invented.\n\n## What we do\n\n- **Open-source software engineering in Python.** Libraries, command-line tools and services that other teams can read, run and\n  improve, released under open licences, with tests and documentation written alongside the code.\n- **Scientific computing.** Reproducible analysis workflows: each step recorded with its inputs and the versions of the tools\n  used, so a result can be rerun a year later on a laptop or a cluster.\n- **Data and machine learning engineering.** Data pipelines, cleaning of noisy sensor and imaging data, and machine learning\n  models that are tested on public data and released with their code.\n- **Cloud infrastructure.** Storage, scheduling and monitoring on shared cloud infrastructure, with an audit trail of what changed.\n\n## How we work\n\nSmall teams of senior engineers, a named lead for each project, and a written plan and status report each month. We release\nearly and in the open, and we say what a result does not show.',
    'Past performance: Open-source data platform (invented)': 'The client and the project are invented.\n\n**Client:** a research consortium of university laboratories (invented). **Length:** eighteen months.\n\nWe built an open-source data platform in Python that gathers instrument data from several laboratories, checks it, catalogues it\nand makes it searchable on shared cloud infrastructure. Every dataset has an audit trail of who changed what. The platform moves\ndata between instruments, storage and analysis automatically, and its pipelines run on a schedule with alerts when a step fails.\n\n**Results:** laboratories stopped moving files by hand, a new dataset was catalogued within minutes of arriving, and the code was\nreleased under an open licence. The work was finished on time.',
    'Past performance: Scientific workflow engine (invented)': 'The client and the project are invented.\n\n**Client:** a materials science laboratory (invented). **Length:** twelve months.\n\nWe wrote an open-source scientific workflow engine in Python. It records each step of an analysis, its inputs and the versions of\nthe tools used, and reruns a whole workflow reproducibly on a laptop or on a cluster. Researchers describe a workflow in a short\nfile; the engine caches finished steps and explains why a step reran.\n\n**Results:** an analysis that had taken a week of manual steps ran from one command, a result from a year earlier was rerun and\nmatched, and three other laboratories adopted the engine. The code and its documentation are public.',
    'Past performance: Machine learning for sensor and image data (invented)': "The client and the project are invented.\n\n**Client:** a regional environmental monitoring network (invented). **Length:** nine months.\n\nWe applied machine learning in Python to noisy sensor readings and to archives of images. The sensor work cleaned missing and\nnoisy readings and flagged faults early; the imaging work searched an archive for faint changes between years and explained each\none it found. Models were tested on public data and released with their code, with a report saying where they fail.\n\n**Results:** faults were found days earlier than by the network's own checks, and the archive became searchable by what it shows.",
}

HANDBOOK = "Team handbook"      # an ordinary document in an open space, so the tree and search have something besides the SBIR records
COMPANY = "Company documents"
SETTINGS = {"sbir": {"name": "SBIR", "stand_in": True, "programs": ["SBIR", "STTR"], "keywords": KEYWORDS, "max_topics": 30, "lead": "priya",
                     "space": "SBIR Documents"}}


def _lib(h):
    """The overlay's SBIR scripts by their short names (``collect``, ``source``...)."""
    return SimpleNamespace(**{k[5:]: v for k, v in vars(h.pack.scripts).items() if k.startswith("sbir_")})


@pytest.fixture
def firm(monkeypatch):
    """OpenTeams without its demo. Priya leads (a document controller), Ethan and Chloe are SMEs, Daniel and Sophie are managers, Jacob
    holds nothing of it. The analyst agent holds the overlay's role and skills and is a web agent. The space holds one ordinary document, and the settings say the stand-in is in."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.setenv(web_access.ENV, "1")
    web_access.forget_tools()

    def build(h):
        try:
            h.install("openteams")
        except Invalid as exc:
            raise AssertionError(f"{exc}: {exc.problems}") from None
        h._create_member(h.member("priya"), {"id": "jacob", "kind": "person", "name": "Jacob Martin", "roles": []})   # holds nothing of it
        h.db.members.set(AGENT, {"profile": {"model": "standin", "max_risk": "low", "skills": ["openteams-sbir-review", "openteams-sbir-application"]}})
        h.create_record(h.member("priya"), "DocumentSpace", {"name": "SBIR Documents", "private": True, "reach_roles": ["sbir-lead", "sbir-manager", "sbir-sme", "sbir-analyst"]})   # the private space the SBIR records live in
        home = h.create_record(h.member("priya"), "DocumentSpace", {"name": COMPANY})   # an open space, with the company's own document
        make_doc(h, h.member("priya"), {"title": HANDBOOK, "body": "How the team works: weekly planning, review before release.",
                                        "keeper": "priya", "owned_by": {"reference": f"DocumentSpace/{home['id']}"}})
    h = snapshot_hub("openteams:sbir", "openteams", build)
    h._lib = _lib(h)
    return h


def settings_with(h, **changes):
    h.db.set_setting("organization_local", {"sbir": {**SETTINGS["sbir"], **changes}})


def batches(h):
    return sorted(h.records.search("SbirBatch", limit=None), key=lambda b: b["period"])


def proposals(h):
    return sorted(h.records.search("SbirProposal", limit=None), key=lambda p: p["topic_number"])


def read(h, ref):
    return h.records.read(*ref.split("/", 1))


def stop(h, ref):
    """Where the record's own SBIR workflow has it: the stop or the state it waits at (a controlled document's status is only draft, review,
    released or discarded; the stops between are the workflow's)."""
    wf = "openteams-sbir-batch" if ref.startswith("SbirBatch/") else "openteams-sbir-proposal"
    return run_of(h, ref, wf)["at"] or read(h, ref)["status"]    # a run that has no stop of its own is where the record's status is


def ref_of(rtype, rec):
    return f"{rtype}/{rec['id']}"


def run_of(h, ref, workflow=None, *, status=None):
    """The newest run about ``ref`` (of ``workflow``, when named)."""
    rows = [r for r in h.engine.runs(record=ref, limit=50) if workflow in (None, r["workflow_id"]) and status in (None, r["status"])]
    assert rows, f"no run of {workflow} about {ref}"
    return rows[0]


def opened(h, who="priya"):
    """This month's batch, made by a lead starting the monthly workflow by hand, and (the stand-in) collected."""
    h.engine._now = NOON
    h.engine.start(h.member(who), "openteams-sbir-monthly")
    (b,) = batches(h)
    h._lib.collect.collect(h, NOON)
    return ref_of("SbirBatch", b)


def decide(h, who, ref, workflow, step, outcome, assign=None, **answer):
    """A person's answer to the open work of ``step``: a task is completed with its fields, a decision (a gate) is signed with the person's
    comment (the words of ``comment``, ``reason`` or ``changes``, whichever the answer has)."""
    run = run_of(h, ref, workflow, status="running")
    iid = item_for(h, run, step)
    if h.db.items.get(iid)["kind"] == "gate":
        words = answer.get("comment") or answer.get("reason") or answer.get("confirmation") or ("CONF-DEMO-0" if outcome == "submitted" else "")
        return h.engine.decide(h.member(who), iid, outcome, words, assign=assign)
    return h.engine.complete(h.member(who), iid, {**({"outcome": outcome} if outcome else {}), **answer}, assign=assign)


def submit(h, ref, manager="daniel", controller="priya", confirmation="CONF-DEMO-1"):
    """Management submits the proposal (the confirmation the portal gave, and the document controller picked by name). With a package, the
    controller takes it for review and approves it (who wrote none of it), and the proposal is Submitted once the package is released."""
    wf = "openteams-sbir-proposal"
    decide(h, manager, ref, wf, "manage", "submitted", confirmation=confirmation, assign={f"{wf}/take": controller})
    pkg = schema.ref_of(read(h, ref).get("package") or {})
    if not pkg or read(h, ref)["status"] != "review":
        return
    decide(h, controller, ref, wf, "take", "taken")
    run = run_of(h, pkg, "dms-package", status="running")
    h.engine.decide(h.member(controller), item_for(h, run, "approve"), "approve", "Looks complete.")


def write_doc(h, by, title, body, number=None):
    """A controlled document written by ``by`` (a draft), as a person makes one."""
    from nova import office_write
    who = h.member(by)
    word = h.add_file(who, "Document", office_write.docx(title, [("p", para) for para in body.split("\n\n")]), f"{title}.docx",
                      "application/vnd.openxmlformats-officedocument.wordprocessingml.document")   # a document is its file: no review of an empty page
    d = make_doc(h, who, {"title": title, "body": body, "keeper": by, "file": word, **({"number": number} if number else {})})
    return f"Document/{d['id']}"


def release(h, ref, author, controller):
    """The document sent for review by its author and approved (signed) by someone else: in force."""
    run = run_of(h, ref, "dms-document", status="running")
    h.update_record(h.member(author), ref, {"status": "review"})
    i = item_for(h, run, "approve")
    h.engine.claim(h.member(controller), i)
    h.engine.decide(h.member(controller), i, "approve")
    assert h.records.read(*ref.split("/", 1))["status"] == "released"


def company_documents(h, author="priya", controller="ethan"):
    """The invented company's documents (``COMPANY_DOCUMENTS``) written and released, unless the firm already has documents of
    its own: what the analyst draws on, as a person would have loaded them."""
    if [d for d in h.records.search("Document", limit=None) if d.get("status") == "released"]:
        return
    for title, body in COMPANY_DOCUMENTS.items():
        release(h, write_doc(h, author, title, body), author, controller)


def reviewed(h):
    """A collected batch with the analyst's draft waiting for the lead (the company's documents released first, when it has none)."""
    company_documents(h)
    ref = opened(h)
    run_all_local(h, log=quiet)
    return ref


def kept(h):
    ref = reviewed(h)
    decide(h, "priya", ref, "openteams-sbir-batch", "look", "keep")
    return ref


def word(h):
    """The document control module's Word writer (``modules/dms/lib/word_write.py``)."""
    return next(m.module for m in h.pack.modules if m.id == "dms").lib.word_write


def table_rows(h, ref, data=None) -> tuple[list[str], dict[str, dict]]:
    """The topics table of the batch's Word file (or of ``data``): its column heads, and each row's cells ({head: words}) by its
    Topic (the words of the first cell)."""
    from html import unescape
    xml = zipfile.ZipFile(io.BytesIO(data or file_of(h, ref))).read("word/document.xml").decode("utf-8")
    rows = [[" ".join(unescape("".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", c))).split())
             for c in re.findall(r"<w:tc[\s>].*?</w:tc>", r, re.S)] for r in re.findall(r"<w:tr[\s>].*?</w:tr>", xml, re.S)]
    heads = rows[0] if rows else []
    return heads, {r[0]: dict(zip(heads, r)) for r in rows[1:]}


def sheet_of(h, ref, data=None):
    """The topics table's rows ({head: words}) by their Topic, and their order."""
    heads, rows = table_rows(h, ref, data)
    return rows, {t: n for n, t in enumerate(rows, 1)}


def drop_downs(h, ref, data=None) -> dict[str, dict]:
    """The Assignee drop-downs of the batch's Word file by the topic's id: {id: {"items", "value", "words"}}."""
    return {f["tag"].split(":", 1)[1]: f for f in word(h).fields(data or file_of(h, ref)) if f["tag"].startswith("assignee:")}


def edit_table(h, ref, cells, by="priya", save=True):
    """A person's choice in the Assignee drop-downs of the batch's Word file, as the office editor saves one: ``cells`` is
    {(topic, "Assignee"): member id} (a topic number alone names the row whose id ends with it; "" is Not assigned). The new bytes, kept
    on the batch as a new version of its Word file unless ``save`` is false."""
    data = file_of(h, ref)
    ids = list(drop_downs(h, ref, data))
    for (topic, head), who in cells.items():
        assert head == "Assignee"
        data = word(h).choose(data, "assignee:" + (topic if topic in ids else next(i for i in ids if i.endswith("/" + topic))), who)
    if save:
        att = h.add_file(h.member(by), "SbirBatch", data, read(h, ref)["file"]["name"], word(h).DOCX)   # the editor keeps its name
        h.update_record(h.member(by), ref, {"file": att})
    return data


def assign_topics(h, ref, who, by="priya"):
    """The lead picks a person in the Assignee drop-down of each topic in ``who`` ({topic: member}) in the batch's Word file, and saves
    it: those choices are changed and nothing else."""
    edit_table(h, ref, {(t, "Assignee"): m for t, m in who.items()}, by)
    return ref


def file_of(h, ref):
    """The bytes of the record's own Word file, or None."""
    att = read(h, ref).get("file")
    got = h.db.get_file(att["blob"]) if isinstance(att, dict) and att.get("blob") else None
    return got[0] if got else None


def words_of(h, ref):
    """The words of the record's Word file, note and all, as text."""
    from nova import filetext
    data = file_of(h, ref)
    return filetext.text_of(data, "doc.docx", word(h).DOCX) if data else ""


def note_of(h, ref):
    """The words of the note at the start of the record's Word file."""
    data = file_of(h, ref)
    return " ".join(word(h).note_text(data).split()) if data else ""


def edit_file(h, ref, add, by="priya"):
    """A person's edit to the record's Word file (as Collabora saves one): ``add`` (markdown) put in right after the note."""
    data = word(h).insert_after_note(file_of(h, ref), add)
    att = h.add_file(h.member(by), ref.split("/", 1)[0], data, "edited.docx", word(h).DOCX)
    h.update_record(h.member(by), ref, {"file": att})


def history_blobs(h, ref, who="priya"):
    """The blob of the Word file each version of the record held, newest first (its History)."""
    return [((v.get("data") or {}).get("file") or {}).get("blob") for v in h.record_history(h.member(who), ref)]


def history_comments(h, ref, who="priya"):
    return [v.get("comment") or "" for v in h.record_history(h.member(who), ref)]


def put_file(h, ref, data, by="priya"):
    """The record's Word file replaced by ``data`` (as a person uploads one)."""
    att = h.add_file(h.member(by), ref.split("/", 1)[0], data, "replaced.docx", word(h).DOCX)
    h.update_record(h.member(by), ref, {"file": att})


DRAFTED = "Drafted by SBIR analyst agent on 2026-12-01 from the agencies' own words"


ACCEPT_MAKES = ("Make a proposal for each topic assigned in the table of the batch's Word document, each with a copy of the released submission template's documents, "
                "given to its assignee")


def accept(h, ref, who="priya"):
    return decide(h, who, ref, "openteams-sbir-batch", "assign", "accept")


def proposed(h, numbers=("DEMO-C01-01", "DEMO-N02-01"), smes=("ethan", "chloe")):
    """A batch kept, two topics assigned in the table of its Word document and the batch accepted, the analyst's applications waiting for the
    SMEs: the batch's ref."""
    ref = kept(h)
    assign_topics(h, ref, dict(zip(numbers, smes)))
    accept(h, ref)
    run_all_local(h, log=quiet)
    return ref


def proposal(h, number):
    return next(p for p in proposals(h) if p["topic_number"] == number)


def pref(h, number):
    return ref_of("SbirProposal", proposal(h, number))


def keep_application(h, number, who="ethan"):
    ref = pref(h, number)
    decide(h, who, ref, "openteams-sbir-proposal", "read", "keep")
    return ref


def to_management(h, number, who="ethan", manager="daniel"):
    ref = keep_application(h, number, who)
    decide(h, who, ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": manager})
    return ref


def refused(fn, exc=Invalid):
    with pytest.raises(exc) as e:
        fn()
    return getattr(e.value, "problems", None) or [str(e.value)]


class FakeSbir:
    """SBIR.gov's public API as the hub's outside client sees it (``get``): solicitations by agency, paged by ``start`` and
    ``rows``. It records every call, and fails when told to."""

    def __init__(self, by_agency=None):
        self.by_agency = by_agency or {}
        self.calls = []
        self.fail = None

    def get(self, path, params=None, etag=None):
        self.calls.append((path, dict(params or {})))
        if self.fail:
            raise self.fail
        rows, start, agency = int(params["rows"]), int(params["start"]), params.get("agency", "")
        return 200, {}, self.by_agency.get(agency, [])[start:start + rows]


def sbir_gov(h, monkeypatch, fake=None, **settings):
    """The firm reading the real way (no stand-in), through ``fake`` in place of SBIR.gov. Nothing reaches the network."""
    fake = fake or FakeSbir()
    settings_with(h, stand_in=False, **settings)
    monkeypatch.setattr(h._lib.source, "connect", lambda hub, cfg, actor=None: fake)
    return fake


def standin_solicitations(h):
    return h._lib.standin.solicitations(NOON.date())


def attach(h, ref, data: bytes, name="export.json"):
    rec = read(h, ref)
    att = h.add_file(h.member("priya"), "SbirBatch", data, name=name, content_type="application/octet-stream")
    h.update_record(h.member("priya"), ref, {**rec, "export": att})


def csv_export(solicitations) -> bytes:
    out = io.StringIO()
    cols = ["solicitation_number", "solicitation_title", "agency", "branch", "program", "phase", "close_date", "topic_number",
            "topic_title", "topic_description", "sbir_topic_link"]
    w = csv.DictWriter(out, cols)
    w.writeheader()
    for s in solicitations:
        for t in s["solicitation_topics"]:
            w.writerow({**{c: s.get(c, "") for c in cols}, "topic_number": t["topic_number"], "topic_title": t["topic_title"],
                        "topic_description": t["topic_description"], "sbir_topic_link": t["sbir_topic_link"]})
    return out.getvalue().encode()


# ----------------------------------------------------------------------------------------- the module, without a database
def test_the_overlay_loads_with_its_own_sbir_definitions_and_its_workflows_lead_the_agent_s_drafts_to_a_person():
    m = packmod.load("openteams")
    own = {"openteams-sbir-monthly", "openteams-sbir-batch", "openteams-sbir-proposal", "openteams-sbir-withdraw-late"}
    assert own <= set(m.workflow_sources) and {"openteams-sbir-review", "openteams-sbir-application"} <= set(m.skills)
    assert "sbir" not in [x.id for x in m.modules] and [x.id for x in m.modules] == ["dms"]
    assert {"SbirBatch", "SbirProposal"} <= set(m.type_sources) and {"openteams-sbir-batches", "openteams-sbir-proposals"} <= set(m.view_sources)
    sbir = {a for a in m.actions if a.startswith("openteams.sbir-")}
    assert sbir == {"openteams.sbir-open-batch", "openteams.sbir-load-export", "openteams.sbir-stop-collecting", "openteams.sbir-keep-review",
                    "openteams.sbir-keep-application", "openteams.sbir-accept-batch", "openteams.sbir-tell", "openteams.sbir-write-summary",
                    "openteams.sbir-release-package", "openteams.sbir-write-draft", "openteams.sbir-write-application-draft",
                    "openteams.sbir-make-package", "openteams.sbir-package-missing", "openteams.sbir-package-ended"}
    assert set(m.unread) == {"openteams.sbir-write-draft", "openteams.sbir-write-application-draft"}   # the drafts, written unread into the record's own file
    assert {"openteams-sbir-review", "openteams-sbir-application", "openteams.sbir-start", "openteams.sbir-withdraw-start"} <= set(m.guards)
    assert {"openteams-sbir-review", "openteams-sbir-application"} <= set(m.standins)
    assert "openteams.sbir-collect" in m.ticks and m.ticks["openteams.sbir-collect"]["every"] >= 30
    assert {"openteams-sbir-batch", "openteams-sbir-topic", "openteams-sbir-kept-review"} <= set(m.outside_read)
    pack = SimpleNamespace(outside_read={k: "x" for k in ("openteams-sbir-batch", "openteams-sbir-topic", "openteams-sbir-kept-review")}, outside={}, unread=m.unread,
                           unread_read=m.unread_read, internet={"agents": ["x"], "mcp": []})
    life = {"openteams-sbir-batch": {"draft", "review", "released", "retiring", "superseded", "discarded"},   # the controlled document's statuses
            "openteams-sbir-proposal": {"draft", "review", "released", "retiring", "superseded", "discarded"}}
    for wid in ("openteams-sbir-batch", "openteams-sbir-proposal"):
        wf = workflows.parse(m.workflow_sources[wid])
        for st in wf.steps:
<<<<<<< ours
            st._resolve = m.step_takers   # who takes each step's work: the overlay's access lists (a step names no role)
=======
            st._resolve = m.step_takers   # who takes a step's work is what the exits list in the overlay's access
>>>>>>> theirs
        assert web_access.work_problems(wf, frozenset({"sbir-analyst"}), pack, frozenset(life[wid])) == [], wid
        # a step that reads a stranger's words is outside work whoever holds the role: an agent that is not a web agent is barred
        assert web_access.has_outside_work(wf, frozenset({"sbir-analyst"}), pack)


def test_the_sbir_class_is_the_agencies_alone_and_the_batches_and_proposals_are_controlled_documents_in_a_private_space():
    doc = defs.meaning(OVERLAY / "pack")
    lists = doc["access"]["schemes"]
<<<<<<< ours
    readers = sorted(set(lists["sbir"]["view"]) | set(lists["sbir"]["edit"]))
    assert readers == ["sbir-lead", "sbir-manager", "sbir-sme"]            # the class sbir is the agencies' now
    assert "sbir-analyst" in lists["documents"]["view"] and "sbir-analyst" not in lists["documents"]["edit"]   # the company's own controlled documents
=======
    readers = sorted({g for a in ("view", "create", "edit", "delete", "move") for g in lists["sbir"][a]})
    assert readers == ["sbir-lead", "sbir-manager", "sbir-sme"]            # the scheme sbir is the agencies' now
    assert "sbir-analyst" in lists["documents"]["view"] and "sbir-analyst" not in lists["documents"]["edit"]   # the company's own controlled documents: read only
    assert not [a for a in ("create", "delete", "move") if "sbir-analyst" in lists["documents"][a]]
>>>>>>> theirs
    assert {r["id"] for r in doc["groups"]} >= {"sbir-lead", "sbir-manager", "sbir-sme", "sbir-analyst"}
    assert [d["id"] for d in doc["schemes"]] == ["sbir"]
    space = defs.meaning(OVERLAY / "types" / "DocumentSpace")
    assert space["members"] == {"field": "people", "restricted": "private", "roles": "reach_roles"}   # no role reaches every space: the SBIR space lists its own
    for tid in ("SbirBatch", "SbirProposal"):
        t = defs.meaning(OVERLAY / "types" / tid)
        assert t["extends"] == "Document" and "scheme" not in t and t["layout"] == "record"   # a controlled document whose words are its Word file


def test_the_overlay_gives_the_roles_to_people_and_the_analyst_only_its_own():
    overlay = defs.meaning(OVERLAY / "pack")
    assert overlay["base"] == "base" and "contracts" not in " ".join(overlay["requires"]) and overlay["requires"] == ["dms>=52"]
    members = {m["id"]: m for m in overlay["members"]}
    agent = members["sbir-analyst"]
    assert agent["kind"] == "agent" and agent["groups"] == ["sbir-analyst"] and agent["profile"]["model"] == "anthropic/claude-sonnet-5-5"
    assert agent["profile"]["max_risk"] == "low" and agent["profile"]["thinking"] == "high"
    assert agent["profile"]["skills"] == ["openteams-sbir-review", "openteams-sbir-application"]
    assert "sbir-analyst" in overlay["internet"]["agents"] and overlay["internet"]["only"]["sbir-analyst"] == ["fetch"]
    assert overlay["internet"]["comments"]["agents"] == ["sbir-analyst"]
    assert any("sbir-analyst" in h["agents"] for h in overlay["models"]["hosted"])
    for m in members.values():
        if m.get("kind") == "agent":
            assert not set(m.get("groups") or []) & {"sbir-lead", "sbir-manager", "sbir-sme"}, m["id"]
    assert overlay["organization"]["sbir"]["stand_in"] is True and overlay["organization"]["sbir"]["lead"] in members
    assert "sbir-lead" in members[overlay["organization"]["sbir"]["lead"]]["groups"]


def test_the_overlay_names_its_groups_and_types_in_the_organization_s_own_words():
    """The groups are the overlay's own, so their names and descriptions are written where they are defined (``groups``);
    nothing is set on a module's group (``role_words`` is gone), and the overlay sets no words on a module's type."""
    pack = packmod.load(str(OVERLAY), run_code=False)
<<<<<<< ours
    own = {r["id"]: r for r in pack.roles if r["id"].startswith("sbir-")}
    assert {k: v["name"] for k, v in own.items()} == {
        "sbir-lead": "SBIR lead", "sbir-manager": "SBIR manager", "sbir-sme": "SBIR subject-matter expert",
        "sbir-analyst": "SBIR analyst"}
    assert all(v.get("description") for v in own.values())
    assert not hasattr(pack, "role_words") and pack.type_words == {}   # its own, not a module's words set without replacing them
    assert not [g for m in pack.modules for g in m.roles if g["id"].startswith("sbir-")]   # none of them is a module's
=======
    names = {r["id"]: r["name"] for r in pack.roles if r["id"].startswith("sbir-")}
    assert names == {"sbir-lead": "SBIR lead", "sbir-manager": "SBIR manager",
                     "sbir-sme": "SBIR subject-matter expert", "sbir-analyst": "SBIR analyst"}
    assert pack.type_words == {}   # its own, not a module's words set without replacing them
>>>>>>> theirs


# --------------------------------------------------------------------------------------------- the overlay installs
def test_the_types_are_the_overlay_s_own_kinds_of_controlled_document_with_their_own_keys(firm):
    assert [(firm.record_type(t).key, firm.record_type(t).label) for t in ("SbirBatch", "SbirProposal")] == [
        ("SBIRB", "SBIR batch"), ("SBIR", "SBIR proposal")]
    for t in ("SbirBatch", "SbirProposal"):
        rt = firm.record_type(t)
        assert rt.extends == "Document" and rt.scheme == "documents" and rt.layout == "record" and rt.states() == firm.record_type("Document").states()
        assert firm.is_a(t, "Document") and firm.is_a(t, "Page")
    assert set(firm.tree_types("Document")) >= {"Document", "DocumentFolder", "SbirBatch", "SbirProposal"}
    assert [o["id"] for o in firm.overlay_overrides()] == ["DocumentSpace"]   # the one thing of a module's replaced: its space may be private
    assert firm._lib.config.settings(firm)["name"] == "SBIR"
    firm.db.set_setting("organization_local", {"sbir": {k: v for k, v in SETTINGS["sbir"].items() if k not in ("name", "space")}})
    cfg = firm._lib.config.settings(firm)
    assert cfg["name"] == "SBIR" and cfg["space"] == "SBIR Documents"   # the overlay's own words when the settings say none


def test_the_overlay_installs_on_document_control_and_its_workflows_pass_the_core_s_checks(firm):
    assert {m.id for m in firm.pack.modules} >= {"dms"} and "wiki" not in {m.id for m in firm.pack.modules} and "contracts" not in {m.id for m in firm.pack.modules}
    assert {"openteams.sbir-open-batch", "openteams.sbir-load-export", "openteams.sbir-keep-review", "openteams.sbir-keep-application"} <= set(firm.pack.actions)
    assert {"openteams-sbir-batch", "openteams-sbir-topic", "openteams-sbir-kept-review"} <= set(firm.pack.providers) and "openteams.sbir-collect" in firm.pack.ticks
    for wid in ("openteams-sbir-monthly", "openteams-sbir-batch", "openteams-sbir-proposal"):
        firm.check_workflow(firm.pack.workflow_sources[wid] if wid in firm.pack.workflow_sources else packmod.load("openteams").workflow_sources[wid])
    web_roles = firm.web_roles()
    assert "sbir-analyst" in web_roles
    for w in firm.workflows():
        if w["workflow"].id.startswith("openteams-sbir-"):
            assert web_access.problems_in(firm, w["workflow"], web_roles) == [], w["workflow"].id
    assert firm.skill("openteams-sbir-review").organization_rules is False and firm.skill("openteams-sbir-application").organization_rules is False


def test_the_workflows_are_the_overlay_s_own_and_listed_so(firm):
    """Not a module's: an overlay's own definition belongs to the organization (no module owns it), and changed through its upgrade."""
    for kind, ids in (("workflow", ("openteams-sbir-monthly", "openteams-sbir-batch", "openteams-sbir-proposal")),
                      ("skill", ("openteams-sbir-review", "openteams-sbir-application")),
                      ("view", ("openteams-sbir-batches", "openteams-sbir-proposals")), ("type", ("SbirBatch", "SbirProposal"))):
        for did in ids:
            assert firm._owner_of(kind, did) == "", (kind, did, firm._owner_of(kind, did))
    flows = {w["workflow"].id for w in firm.workflows()}
    assert {"openteams-sbir-monthly", "openteams-sbir-batch", "openteams-sbir-proposal"} <= flows
    assert firm.pack.ticks["openteams.sbir-collect"] and firm.workflow("openteams-sbir-monthly")[0].id == "openteams-sbir-monthly"


<<<<<<< ours
def test_the_class_sbir_is_the_agencies_and_no_agent_holds_it(firm):
    can = lambda name: firm.can(firm.member(name), "viewer", "scheme:sbir")   # noqa: E731
    assert can("priya") and can("daniel") and can("ethan") and not can("jacob")
    assert not can(AGENT)     # the analyst reads the agencies' class no more than it did
    assert firm.can(firm.member(AGENT), "viewer", "scheme:documents")
    assert not firm.can(firm.member(AGENT), "editor", "scheme:documents")
=======
def test_the_scheme_sbir_is_the_agencies_and_no_agent_holds_it(firm):
    can = lambda name: firm.allowed(firm.member(name), "view", ("scheme", "sbir"))   # noqa: E731
    assert can("priya") and can("daniel") and can("ethan") and not can("jacob")
    assert not can(AGENT)     # the analyst reads the agencies' class no more than it did
    assert firm.allowed(firm.member(AGENT), "view", ("scheme", "documents"))
    assert not any(firm.allowed(firm.member(AGENT), a, ("scheme", "documents")) for a in ("create", "edit", "delete", "move"))
>>>>>>> theirs


def test_a_member_admin_with_no_sbir_role_cannot_by_their_own_say_give_one_to_a_person(firm):
    """Each SBIR role reaches every batch and proposal in the private space (an override role of it): a member admin who holds none
    of them and is not listed in the space asks, and a second policy owner approves. A director who holds one gives them at once."""
    firm._create_member(firm.member("priya"), {"id": "olivia", "kind": "person", "name": "Olivia Brown", "roles": ["director"]})
    olivia = firm.member("olivia")
    assert firm.can(olivia, "member_admin", "organization:main")
    sbir = {"sbir-lead", "sbir-manager", "sbir-sme", "sbir-analyst"}
    assert sbir <= firm.beyond_roles(olivia)
    for role in sorted(sbir):
        got = firm.set_roles(olivia, "jacob", [role])
        assert role not in got["roles"] and firm.role_request("jacob")["roles"] == [role], role
    firm.withdraw_roles(olivia, "jacob")
    assert not {"sbir-manager", "sbir-sme"} & firm.beyond_roles(firm.member("daniel"))   # he holds sbir-manager: the whole space is his
    assert "sbir-sme" in firm.set_roles(firm.member("daniel"), "jacob", ["sbir-sme"])["roles"]


# ------------------------------------------------------------------------------------------------------- the schedule
def test_the_clock_opens_one_batch_a_month_and_a_start_by_hand_in_the_same_month_is_refused(firm):
    firm.engine._now = NOON
    firm.engine.tick(NOON)
    (b,) = batches(firm)
    assert b["period"] == "2026-12" and b["keeper"] == "priya" and b["status"] == "draft"
    firm.engine.tick(NOON + timedelta(hours=3))                 # the same slot: nothing more
    assert len(batches(firm)) == 1
    why = refused(lambda: firm.engine.start(firm.member("priya"), "openteams-sbir-monthly"))
    assert "December 2026 already has its batch" in why[0] and firm.key_of(ref_of("SbirBatch", b)) in why[0]
    firm.engine.tick(datetime(2026, 12, 2, 9, 0))
    assert len(batches(firm)) == 1
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.tick(datetime(2027, 1, 1, 9, 0))                # the next month's slot
    assert [x["period"] for x in batches(firm)] == ["2026-12", "2027-01"]


def test_only_a_lead_starts_it_by_hand_and_the_start_does_nothing_twice_when_the_clock_comes_after(firm):
    firm.engine._now = NOON
    assert refused(lambda: firm.engine.start(firm.member("ethan"), "openteams-sbir-monthly"), Denied)
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    firm.engine.tick(NOON)                                       # the clock's own start finds the month's batch and makes none
    assert len(batches(firm)) == 1
    run = next(r for r in firm.engine.runs(limit=50) if r["workflow_id"] == "openteams-sbir-monthly" and r["started_by"] != "priya")
    out = next(e["data"]["output"] for e in firm.db.events.find({"run_id": run["id"], "action": "action.ran"}))
    assert out["made"] is False and "already has its batch" in out["summary"]


def test_a_settings_problem_is_said_in_words_and_the_lead_must_hold_the_role(firm):
    settings_with(firm, max_topics=0)
    assert "the most topics is a whole number from 1 to 200" in refused(lambda: firm.engine.start(firm.member("priya"), "openteams-sbir-monthly"))[0]
    settings_with(firm, api="http://sbir.example/api")
    assert "https address" in refused(lambda: firm.engine.start(firm.member("priya"), "openteams-sbir-monthly"))[0]
    settings_with(firm, lead="ethan")                              # Ethan holds no lead role: the starter, a lead, owns it
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    assert batches(firm)[0]["keeper"] == "priya"


# --------------------------------------------------------------------------------------------------------- collecting
def test_the_stand_in_makes_invented_topics_with_no_network_and_the_batch_goes_on_to_its_review(firm):
    ref = opened(firm)
    b = read(firm, ref)
    numbers = [r["topic_number"] for r in b["topics"]]
    assert numbers and all(n.startswith("DEMO-") for n in numbers) and b["topic_count"] == len(numbers) == 10
    assert all(r["solicitation_number"].startswith("DEMO-") for r in b["topics"]) and b["snapshot"]["blob"]
    assert not b.get("fetch_error") and b["left_out"] == 0 and not any("pursue" in r for r in b["topics"])
    assert all(r["close_date"] > NOON.date().isoformat() for r in b["topics"])
    run = run_of(firm, ref, "openteams-sbir-batch")
    assert run["status"] == "running" and item_for(firm, run, "review")          # on to the analyst
    assert not firm.db.events.find_one({"action": "outside.called"})              # nothing was called


def test_keeping_the_review_writes_the_topics_as_a_table_in_the_batch_s_word_document_and_the_batch_has_no_workbook(firm):
    """One document: the batch's Word file holds a table of the month's topics (one row a topic) with an Assignee drop-down listing the
    SMEs, written when the lead keeps the review; there is no second file. The topics table of the record is still Nova's own copy."""
    ref = reviewed(firm)
    assert not drop_downs(firm, ref)                                  # nothing to assign in while the review is only a draft
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    b = read(firm, ref)
    rt = firm.record_type("SbirBatch")
    assert rt.field("workbook") is None and "workbook" not in b and not hasattr(firm._lib, "workbook")
    heads, rows = table_rows(firm, ref)
    assert heads == ["Topic", "Title", "Agency", "Program", "Closes", "Fit", "Recommended", "Reason", "Assignee", "Proposal"]
    assert list(rows) == [r["topic_number"] for r in b["topics"]] and len(rows) == 10
    first = rows[b["topics"][0]["topic_number"]]
    assert first["Title"] == b["topics"][0]["title"] and first["Closes"] == b["topics"][0]["close_date"] and first["Agency"] == b["topics"][0]["agency"]
    assert first["Assignee"] == "Not assigned" and not first["Proposal"]
    assert rows["DEMO-C01-01"]["Fit"] == "Strong" and rows["DEMO-C01-01"]["Recommended"] == "Yes"        # the kept review's, in the rows
    # an SME drop-down for each topic, tagged by its topic, listing the active SMEs by name with their ids as values
    lists = drop_downs(firm, ref)
    assert list(lists) == list(rows) and all(f["value"] == "" and f["words"] == "Not assigned" for f in lists.values())
    people = [(m["name"], m["id"]) for m in sorted(firm.active_holders("sbir-sme", persons_only=True), key=lambda m: str(m["id"]))]
    assert all(f["items"] == [("Not assigned", ""), *people] for f in lists.values()) and len(people) == 4
    xml = zipfile.ZipFile(io.BytesIO(file_of(firm, ref))).read("word/document.xml").decode()
    assert "<w:dropDownList" in xml and f'<w:hyperlink r:id=' in xml and 'w:sz w:val="16"' in xml
    text = words_of(firm, ref)
    assert text.index("Why, topic by topic") < text.rindex("Topics")   # no released template: a plain document gets the table at its end, under a heading
    assert rt.field("topics")["by"] == "workflow" and not schema.shows(rt, rt.field("topics"), b)   # Nova's own copy, shown nowhere
    refused(lambda: assign_table(firm, ref, {"DEMO-C01-01": "ethan"}), Denied)   # and no second place to assign in
    shown = {f["name"]: schema.shows(rt, f, {}) for f in rt.fields if f["name"] in ("body", "file")}
    assert shown == {"body": False, "file": True}   # the batch's words are its Word file


def assign_table(h, ref, who, by="priya"):
    """A person writing an Assignee into the batch's topics table directly, as the old table let them."""
    rows = [dict(r) for r in read(h, ref).get("topics") or []]
    for r in rows:
        if r.get("topic_number") in who:
            r["assignee"] = who[r["topic_number"]]
    h.update_record(h.member(by), ref, {"topics": rows})


def test_the_batch_says_what_it_was_narrowed_by_and_what_it_left_out_in_words(firm):
    settings_with(firm, agencies=["DOE", "NSF"], programs=["SBIR"], keywords=["python", "cloud"], max_topics=3)
    b = read(firm, opened(firm))
    assert b["narrowed_to"] == "Agencies: DOE, NSF · Programs: SBIR · Keywords: python, cloud"
    names = {f["name"]: f["label"] for f in firm.record_type("SbirBatch").fields}
    assert names["narrowed_to"] == "Narrowed to" and names["topic_count"] == "New topics found"
    assert "already in an earlier batch" in names["left_out"].lower() and b["left_out"] > 0
    order = [f["name"] for f in firm.record_type("SbirBatch").fields]
    assert order.index("narrowed_to") < order.index("topic_count") < order.index("left_out") < order.index("topics")   # read before the wide table
    settings_with(firm, agencies=[], programs=[], keywords=[], max_topics=30)
    assert firm._lib.collect.narrowed_words(firm._lib.config.settings(firm)) == "Agencies: all · Programs: all · Keywords: any"
    many = firm._lib.config.settings(firm) | {"keywords": [f"k{i}" for i in range(11)]}
    assert firm._lib.collect.narrowed_words(many).endswith("k7 and 3 more")


def test_the_api_writes_what_it_was_narrowed_by_too(firm, monkeypatch):
    sols = standin_solicitations(firm)
    sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0]]}), agencies=["DOE"], keywords=["python"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    firm._lib.collect.collect(firm, NOON)
    (b,) = batches(firm)
    assert b["narrowed_to"] == "Agencies: DOE · Programs: SBIR, STTR · Keywords: python"


def test_an_export_writes_what_it_was_narrowed_by_too(firm, monkeypatch):
    sols = standin_solicitations(firm)
    ref = to_load(firm, monkeypatch, agencies=["NSF"], keywords=["cloud"])
    attach(firm, ref, json.dumps(sols).encode())
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded")
    assert read(firm, ref)["narrowed_to"] == "Agencies: NSF · Programs: SBIR, STTR · Keywords: cloud"


def test_the_filters_keep_what_the_organization_follows(firm):
    settings_with(firm, programs=["STTR"], keywords=[])
    ref = opened(firm)
    assert [r["topic_number"] for r in read(firm, ref)["topics"]] == ["DEMO-S03-01", "DEMO-S03-02"]


def test_a_batch_holds_at_most_max_topics_and_says_how_many_it_left_out(firm):
    settings_with(firm, max_topics=3)
    b = read(firm, opened(firm))
    assert b["topic_count"] == 3 and b["left_out"] == 7


def test_it_pages_through_the_public_api_one_page_a_tick_and_asks_for_open_solicitations(firm, monkeypatch):
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0], sols[2]], "NSF": [sols[1]]}), agencies=["DOE", "NSF"])
    monkeypatch.setattr(firm._lib.config, "PAGE_ROWS", 1)
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    for n in range(4):
        firm._lib.collect.collect(firm, NOON)
        assert not read(firm, ref).get("snapshot"), n                                # one page a tick, nothing written yet
    firm._lib.collect.collect(firm, NOON)
    assert [(c[0], c[1].get("agency"), c[1]["start"]) for c in fake.calls] == [
        ("/solicitations", "DOE", 0), ("/solicitations", "DOE", 1), ("/solicitations", "DOE", 2),
        ("/solicitations", "NSF", 0), ("/solicitations", "NSF", 1)]
    assert all(c[1]["open"] == 1 and c[1]["rows"] == 1 for c in fake.calls)
    got = read(firm, ref)
    assert sorted(r["topic_number"] for r in got["topics"]) == sorted(
        t["topic_number"] for s in sols[:3] for t in s["solicitation_topics"] if s["program"] in ("SBIR", "STTR")
        and any(k in (t["topic_title"] + t["topic_description"]).lower() for k in KEYWORDS))
    assert got["snapshot"]["blob"] and got["fetch_failures"] == 0 and not firm.db.get_setting("contracts_collect")   # the cursor is cleared
    firm._lib.collect.collect(firm, NOON)
    assert len(fake.calls) == 5                                                       # nothing waiting: nothing asked


def test_a_page_that_is_too_large_is_asked_again_smaller_and_is_not_a_failure(firm, monkeypatch):
    from nova import outside
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"": sols}))
    fake.fail = outside.Failed("the reply is larger than the 2 MB allowed")
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    firm._lib.collect.collect(firm, NOON)
    firm._lib.collect.collect(firm, NOON)
    assert [c[1]["rows"] for c in fake.calls] == [25, 12] and not read(firm, ref).get("fetch_failures")
    fake.fail = None
    firm._lib.collect.collect(firm, NOON)
    assert fake.calls[-1][1]["rows"] == 6 or read(firm, ref).get("snapshot")


def test_a_second_month_leaves_out_what_an_earlier_batch_held_and_an_empty_month_closes_itself(firm, monkeypatch):
    sols = standin_solicitations(firm)
    sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0]], "NSF": [sols[1]]}), agencies=["DOE"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    firm._lib.collect.collect(firm, NOON)
    first = batches(firm)[0]
    assert first["topic_count"] == 3 and first["left_out"] == 0
    settings_with(firm, stand_in=False, agencies=["DOE", "NSF"])
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    for _ in range(2):
        firm._lib.collect.collect(firm, NOON)
    second = batches(firm)[1]
    assert second["period"] == "2027-01" and second["topic_count"] == 3          # NSF's three: DOE's were in December's
    assert {r["topic_number"] for r in second["topics"]}.isdisjoint({r["topic_number"] for r in first["topics"]})
    assert second["left_out"] == 3                                                  # DOE's three topics, held by December's batch
    # a third month with nothing new: closed by itself, saying so
    firm.engine._now = datetime(2027, 2, 1, 9, 0)
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    for _ in range(2):
        firm._lib.collect.collect(firm, NOON)
    third = batches(firm)[2]
    assert third["topic_count"] == 0 and third["status"] == "released" and third["outcome"] == "No new topics"
    assert run_of(firm, ref_of("SbirBatch", third), "openteams-sbir-batch")["status"] == "completed"


def test_three_failed_reads_in_a_row_say_so_on_the_batch_and_ask_the_lead_for_the_export(firm, monkeypatch):
    from nova import outside
    fake = sbir_gov(firm, monkeypatch)
    fake.fail = outside.Refused(403, "Forbidden")
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    for n in (1, 2):
        firm._lib.collect.collect(firm, NOON + timedelta(hours=n))                      # counted, never raised, tried again
        assert read(firm, ref)["fetch_failures"] == n and not read(firm, ref).get("fetch_error")
    firm._lib.collect.collect(firm, NOON + timedelta(hours=3))
    got = read(firm, ref)
    assert got["fetch_failures"] == 3 and "refused the request (403)" in got["fetch_error"] and "Load the export" in got["fetch_error"]
    firm._lib.collect.collect(firm, NOON + timedelta(hours=9))
    assert len(fake.calls) == 3                                                         # it stopped asking
    run = run_of(firm, ref, "openteams-sbir-batch")
    assert run["status"] == "running" and item_for(firm, run, "load")                 # the wait ended: to-load, for the lead
    assert read(firm, ref)["status"] == "draft" and stop(firm, ref) == "to-load"                                       # and the batch says so
    assert firm.db.items.get(item_for(firm, run, "load"))["assignee"] == "priya"


def test_a_failure_that_is_not_the_service_s_is_counted_too_and_a_good_read_ends_the_run_of_them(firm, monkeypatch):
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"DOE": sols[:1]}), agencies=["DOE"])   # the agencies the organization follows are asked one at a time
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    fake.fail = RuntimeError("SBIR.gov's answer was not what was asked")   # not the service's own refusal
    firm._lib.collect.collect(firm, NOON)
    assert read(firm, ref_of("SbirBatch", b))["fetch_failures"] == 1
    fake.fail = None
    firm._lib.collect.collect(firm, NOON + timedelta(hours=1))
    assert read(firm, ref_of("SbirBatch", b))["fetch_failures"] == 0 and read(firm, ref_of("SbirBatch", b))["topic_count"] == 3


def test_nothing_read_in_three_days_goes_to_the_export_too(firm, monkeypatch):
    monkeypatch.setattr(firm._lib.collect, "collect", lambda hub, now: {})              # the clock's collection reads nothing
    settings_with(firm, stand_in=False)
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    firm.engine.tick(NOON + timedelta(days=1))
    run = run_of(firm, ref, "openteams-sbir-batch")
    assert not firm.db.items.find_one({"run_id": run["id"], "step_id": "load"})
    firm.engine._now = NOON + timedelta(days=4)
    firm.engine.tick(NOON + timedelta(days=4))
    assert item_for(firm, run_of(firm, ref, "openteams-sbir-batch"), "load")


def to_load(h, monkeypatch, **settings):
    from nova import outside
    fake = sbir_gov(h, monkeypatch, **settings)
    fake.fail = outside.Failed("down")
    h.engine._now = NOON
    h.engine.start(h.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(h)
    for n in range(3):
        h._lib.collect.collect(h, NOON + timedelta(hours=n))   # each after the wait the last failure asked for
    return ref_of("SbirBatch", b)


def test_the_lead_loads_a_json_export_and_the_batch_goes_on_as_if_it_was_collected(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    attach(firm, ref, json.dumps({"solicitations": standin_solicitations(firm)}).encode())
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded")
    b = read(firm, ref)
    assert b["topic_count"] == 10 and b["snapshot"]["blob"] and len(b["topics"]) == 10
    assert item_for(firm, run_of(firm, ref, "openteams-sbir-batch"), "review")


def test_the_lead_loads_a_csv_export_with_a_topic_on_each_row(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    attach(firm, ref, csv_export(standin_solicitations(firm)), name="export.csv")
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded")
    b = read(firm, ref)
    assert b["topic_count"] == 10 and {r["agency"] for r in b["topics"]} >= {"Department of Energy", "National Science Foundation"}
    assert all(r["link"].startswith("https://") for r in b["topics"])


def test_an_export_is_kept_to_the_agencies_the_organization_follows(firm, monkeypatch):
    ref = to_load(firm, monkeypatch, agencies=["DOE", "NASA"])
    attach(firm, ref, json.dumps(standin_solicitations(firm)).encode())
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded")
    assert {r["agency"] for r in read(firm, ref)["topics"]} == {"Department of Energy", "National Aeronautics and Space Administration"}


def test_loading_is_refused_in_words_with_no_export_or_one_that_is_not_one_or_has_nothing_new(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    assert "Attach the month's export" in refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded"))[0]
    assert "notes.txt is not a kind of file it takes (.csv, .json)" in refused(lambda: attach(firm, ref, b"hello, this is not an export", name="notes.txt"))[0]   # refused when it is attached
    attach(firm, ref, b"hello, this is not an export", name="notes.csv")
    assert "not an SBIR export Nova can read" in refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded"))[0]
    attach(firm, ref, b'{"hello": 1}')
    assert "not a list of solicitations" in refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded"))[0]
    attach(firm, ref, b"name,city\nA,B\n")
    assert "topic_number" in refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded"))[0]
    attach(firm, ref, b"[ not json")
    assert "does not read as JSON" in refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded"))[0]
    attach(firm, ref, json.dumps([{**standin_solicitations(firm)[0], "program": "Other"}]).encode())
    assert "no new topics" in refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded"))[0]
    assert read(firm, ref).get("topic_count") is None and run_of(firm, ref, "openteams-sbir-batch")["status"] == "running"   # nothing was written
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "close", reason="Nothing to read this month.")
    b = read(firm, ref)
    assert b["status"] == "released" and b["outcome"] == "Closed without topics: Nothing to read this month."


def timed_out(h, monkeypatch, fake=None):
    """A batch the clock read nothing for in three days, its real tick run at day four with SBIR.gov answering (late): the batch."""
    sols = standin_solicitations(h)
    fake = sbir_gov(h, monkeypatch, fake or FakeSbir({"DOE": sols}), agencies=["DOE"])   # each agency the organization follows is asked for in turn: one here
    h.engine._now = NOON
    h.engine.start(h.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(h)
    h.engine._now = NOON + timedelta(days=4)
    h.engine.tick(NOON + timedelta(days=4))                  # the wait times out and the module's own clock work runs after it
    return ref_of("SbirBatch", b), fake


def test_the_export_is_read_after_the_timeout_too_and_a_page_that_comes_in_late_writes_nothing(firm, monkeypatch):
    ref, fake = timed_out(firm, monkeypatch)
    b = read(firm, ref)
    assert "did not finish reading SBIR.gov within 3 days" in b["fetch_error"] and not b.get("snapshot") and not b.get("topics")
    assert not fake.calls                                    # the batch was stopped before the clock asked
    firm._lib.collect.collect(firm, NOON + timedelta(days=4, minutes=5))
    assert not fake.calls and not read(firm, ref).get("topics")
    assert item_for(firm, run_of(firm, ref, "openteams-sbir-batch"), "load")
    settings_with(firm, stand_in=False, agencies=["DOE", "NSF", "NASA"])   # an export holds every agency: the three are followed
    attach(firm, ref, json.dumps(standin_solicitations(firm)).encode())
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded")
    assert read(firm, ref)["topic_count"] == 10


def test_a_batch_closed_without_review_holds_nothing_back_from_next_month(firm, monkeypatch):
    ref, fake = timed_out(firm, monkeypatch)
    attach(firm, ref, json.dumps(standin_solicitations(firm)).encode())
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "close", reason="Nobody can look at it this month.")
    b = read(firm, ref)
    assert b["status"] == "released" and not b["topics"] and b["topic_count"] == 0
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    firm._lib.collect.collect(firm, datetime(2027, 1, 1, 9, 5))
    january = batches(firm)[1]
    assert january["period"] == "2027-01" and january["topic_count"] == 10 and january["left_out"] == 0   # not dropped as held


def test_the_export_parser_and_filters_clean_what_a_stranger_wrote(firm):
    src = firm._lib.source
    sols = [{"solicitation_number": "X-1", "program": "SBIR", "agency": "Department of Energy", "close_date": "01/14/2027",
             "solicitation_topics": [{"topic_number": "T‮1", "topic_title": "Python\x00 tools", "topic_description": "open-source​",
                                      "sbir_topic_link": "javascript:alert(1)"},
                                     {"topic_number": "T2", "topic_title": "ok", "sbir_topic_link": "https://topics.example/t2"}]}]
    cfg = firm._lib.config.settings(firm)
    out = src.narrow({**cfg, "keywords": []}, sols, by_agency=True)
    topics = out[0]["solicitation_topics"]
    assert [t["topic_number"] for t in topics] == ["T1", "T2"] and topics[0]["topic_title"] == "Python tools"
    assert topics[0]["sbir_topic_link"] == "" and topics[1]["sbir_topic_link"] == "https://topics.example/t2"   # an address only if it is http(s)
    rows = src.rows_of(out)
    assert rows[0]["close_date"] == "2027-01-14" and "link" not in rows[0]
    assert src.agency_matches(["DOE"], "Department of Energy") and src.agency_matches(["NASA"], "National Aeronautics and Space Administration")
    assert src.agency_matches(["nsf"], "National Science Foundation") and not src.agency_matches(["DOE"], "National Science Foundation")
    assert src.agency_matches([], "Anything")
    assert [s["solicitation_number"] for s in src.parse_export(b'{"results": [{"solicitation_number": "A"}]}')] == ["A"]
    with pytest.raises(ValueError, match="is empty"):
        src.parse_export(b"")
    with pytest.raises(ValueError, match="not text"):
        src.parse_export(b"\xff\xfe\x00")


# ----------------------------------------------------------------------------------------------------- the review
def review_ctx(h, ref, step="review", read=None):
    """What a guard is given: the step's id, the run's record, the providers' context as the agent was shown it, and the controlled
    documents its tools showed it (by default one, DOC-2, a past proposal)."""
    got = read if read is not None else [{"key": "DOC-2", "title": "A past proposal", "number": ""}]
    return {"run": {"record": ref}, "step": {"id": step}, "context": {"provider:openteams-sbir-kept-review": {"found": False}},
            "sources": {"read": got}}


def good_review(h, ref):
    rows = read(h, ref)["topics"]
    return {"title": "A month", "body": "Summary. See https://topics.example/demo/doe-2027-01/c01-01.",
            "assessments": [f"{r['topic_number']} | possible | no | A reason." for r in rows], "gaps": ""}


def test_the_batch_s_status_is_true_while_it_is_collected_drafted_and_read(firm, monkeypatch):
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    assert read(firm, ref)["status"] == "draft" and stop(firm, ref) == "pending"      # collecting topics
    firm._lib.collect.collect(firm, NOON)
    assert read(firm, ref)["status"] == "draft" and stop(firm, ref) == "drafting"     # the analyst drafts
    run_all_local(firm, log=quiet)
    assert stop(firm, ref) == "to-keep"                                               # the lead reads the draft: still a draft of a controlled document
    labels = {s["id"]: s["label"] for s in firm.workflow("openteams-sbir-batch")[0].shape["states"]}
    assert labels["pending"] == "Collecting topics" and labels["drafting"] == "Being reviewed"
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "redraft", changes="x")
    assert stop(firm, ref) == "redrafting" and labels["redrafting"] == "Being redrafted"
    run_all_local(firm, log=quiet)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look-again", "keep-again")
    assert read(firm, ref)["status"] == "draft" and stop(firm, ref) == "under-review"


def test_the_analyst_is_shown_the_topics_framed_and_no_company_page_and_reads_no_record(firm):
    ref = opened(firm)
    run = run_of(firm, ref, "openteams-sbir-batch")
    agent = firm.member(AGENT)
    view = firm.engine.context(agent, item_for(firm, run, "review"))["context"]
    topics = view["provider:openteams-sbir-batch"]
    assert topics["count"] == 10 and topics["topics"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "DEMO-C01-01" in topics["topics"]
    assert "Link: https://topics.example/demo/doe-2027-01/c01-01" in topics["topics"]
    assert "provider:openteams-sbir-kept-review" not in view and not [k for k in view if "pages" in k]   # the company's words come through the step's sources
    assert not firm.db.events.find_one({"actor": AGENT, "action": "outside.called"})   # the call, if any, is Nova's own


def test_the_analyst_s_review_is_written_into_the_batch_s_word_document_as_a_draft_no_person_has_checked(firm):
    """The automation on the edge out of the analyst's review (the one the workflow may run unread) writes the draft into the batch's
    own Word file while the batch is a draft: its note says who drafted it, from what, and that no person has checked it, and the
    batch is marked as an agent's words written after it read outside ones. The lead then keeps it, asks for another, or drops it."""
    ref = reviewed(firm)
    run = run_of(firm, ref, "openteams-sbir-batch")
    assert run["ctx"]["review"]["by"] == AGENT and run["ctx"]["review"]["outside"]["kind"] == "words"
    b = read(firm, ref)
    assert b["status"] == "draft" and stop(firm, ref) == "to-keep" and not b.get("body")
    assert b["file"]["name"] == "SBIR topics December 2026.docx" and b["file"]["contentType"] == word(firm).DOCX
    note = note_of(firm, ref)
    assert note.startswith(f"{DRAFTED}. No person has checked it yet: the lead keeps it, asks for another draft, or drops it.")
    assert note.endswith("check what it says before you rely on it.")
    words = words_of(firm, ref)
    assert "SBIR topics: December 2026" in words and "Why, topic by topic" in words and "DEMO-C01-01 (strong, recommended)" in words
    assert b["meta"]["kept"]["outside"] is True and b["meta"]["kept"]["by"] == "SBIR analyst agent"
    assert all(r.get("fit") is None for r in b["topics"])                               # the rows wait for the lead to keep it
    assert [p["title"] for p in firm.records.search("Document", limit=None) if p["title"].startswith("SBIR review")] == []
    assert any(c.startswith("The analyst agent's review, as it wrote it: no person has checked it yet.") for c in history_comments(firm, ref))
    item = firm.db.items.get(item_for(firm, run, "look"))
    assert item["assignee"] == "priya"
    assert refused(lambda: firm.engine.claim(firm.member("ethan"), item["id"]), Denied)           # not a decision for another


def test_the_note_on_a_draft_a_person_wrote_does_not_say_no_person_has_checked_it(firm):
    """The line that no person has checked the draft is only for an agent's: a person who does the drafting step (an agent passed it
    up) is not an agent, and the note of the draft they wrote says who drafted it and who keeps it."""
    pages = firm._lib.pages
    agent = " ".join(pages._draft_note("the analyst agent", "2026-12-01", None, "the SME")[0].split())
    person = " ".join(pages._draft_note("Ethan Bouchard", "2026-12-01", None, "the SME", True)[0].split())
    assert "No person has checked it yet" in agent
    assert "No person has checked it" not in person and person.startswith("Drafted by Ethan Bouchard on 2026-12-01") \
        and person.endswith("The SME keeps it, asks for another draft, or drops it.")
    for name in ("openteams-sbir-batch", "openteams-sbir-proposal"):        # the workflows tell the action who did the step
        src = (Path(__file__).parent.parent / "overlays" / "openteams" / "workflows" / f"{name}.json").read_text()
        wf = json.loads(src)
        drafts = [a for e in wf["edge"] for a in e.get("do", []) if a.get("unread")]
        assert drafts and all(a["params"]["by_kind"].endswith(".by_kind}}") for a in drafts)


def test_keeping_the_review_says_who_kept_it_in_the_note_keeps_the_lead_s_edits_and_fills_the_rows(firm):
    company_documents(firm)
    docs_before = {p["title"] for p in firm.records.search("Document", limit=None)}
    ref = reviewed(firm)
    edit_file(firm, ref, "The lead's own line, written before keeping it.")              # an edit made in Collabora, saved
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    b = read(firm, ref)
    assert b["title"] == "SBIR topics: December 2026" and b["keeper"] == "priya" and stop(firm, ref) == "under-review"
    assert b["status"] == "draft" and not b.get("body")
    assert {p["title"] for p in firm.records.search("Document", limit=None)} == docs_before     # no document is made for the review
    assert b["meta"]["kept"]["outside"] is True and b["meta"]["kept"]["by"] == "SBIR analyst agent"
    note = note_of(firm, ref)
    assert note.startswith(f"{DRAFTED}, and kept by Priya Singh on 2026-12-01.")
    assert "No person has checked it" not in note and note.endswith("check what it says before you rely on it.")
    words = words_of(firm, ref)
    assert "The lead's own line, written before keeping it." in words                     # the lead's edit stays
    assert "Why, topic by topic" in words and "DEMO-C01-01 (strong, recommended)" in words
    fits = {r["topic_number"]: r["fit"] for r in b["topics"]}
    assert fits["DEMO-C01-01"] == "strong" and fits["DEMO-N02-02"] == "possible" and fits["DEMO-C01-03"] == "weak"
    pursue = {r["topic_number"]: r["pursue"] for r in b["topics"]}
    assert pursue["DEMO-C01-01"] is True and pursue["DEMO-N02-02"] is False
    assert all(r["reason"] and not r.get("assignee") and not r.get("proposal") for r in b["topics"])
    # the table in the Word document has the same: its Fit, Recommended and Reason; nobody is assigned yet
    rows, _ = sheet_of(firm, ref)
    assert rows["DEMO-C01-01"]["Fit"] == "Strong" and rows["DEMO-N02-02"]["Fit"] == "Possible" and rows["DEMO-C01-03"]["Fit"] == "Weak"
    assert rows["DEMO-C01-01"]["Recommended"] == "Yes" and rows["DEMO-N02-02"]["Recommended"] == "No"
    assert all(rows[r["topic_number"]]["Reason"] == r["reason"] for r in b["topics"])
    assert all(c["Assignee"] == "Not assigned" and not c["Proposal"] for c in rows.values())
    assert "Priya Singh kept the analyst agent's review." in history_comments(firm, ref)
    assert item_for(firm, run_of(firm, ref, "openteams-sbir-batch"), "assign")


def test_what_the_lead_is_still_typing_in_collabora_is_saved_before_the_note_is_stamped(firm):
    """Keep finds the lead still typing in the batch's Word document in Collabora (an autosave: a working copy, not yet a version):
    that copy is saved first, as the lead's, and the note is stamped on it, so none of the lead's words are lost."""
    from nova.integrations.wopi import EDITED_BY, Wopi
    ref = reviewed(firm)
    priya, w = firm.member("priya"), Wopi(firm, None)
    sess = w.open(priya, ref, "file", read(firm, ref)["file"]["blob"])
    typed = word(firm).insert_after_note(file_of(firm, ref), "Still being typed when the lead kept it.")
    w.put_file(priya, {"w": True}, sess, {"x-cool-wopi-isautosave": "true"}, typed)
    assert "Still being typed" not in words_of(firm, ref)                      # a working copy, not yet the record's file
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    assert "Still being typed when the lead kept it." in words_of(firm, ref) and "kept by Priya Singh" in note_of(firm, ref)
    said = history_comments(firm, ref)
    assert said.index("Priya Singh kept the analyst agent's review.") < next(i for i, c in enumerate(said) if c.startswith(EDITED_BY))


def test_the_table_is_written_into_what_the_lead_left_open_in_the_office_editor_and_a_second_draft_kept_has_it_too(firm, monkeypatch):
    """Keep finds the lead's words in the Word document open in Collabora (a working copy, not yet a version): the table is written into
    that copy, so the lead's words stay. A review asked for again and kept has its table as well, with its own fit and reason."""
    from nova.integrations.wopi import Wopi
    ref = reviewed(firm)
    priya, w = firm.member("priya"), Wopi(firm, None)
    sess = w.open(priya, ref, "file", read(firm, ref)["file"]["blob"])
    typed = word(firm).insert_after_note(file_of(firm, ref), "A line the lead is typing.")
    w.put_file(priya, {"w": True}, sess, {"x-cool-wopi-isautosave": "true"}, typed)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "redraft", changes="Again.")
    run_all_local(firm, log=quiet)
    assert not drop_downs(firm, ref)                                          # the second draft is only a draft too
    decide(firm, "priya", ref, "openteams-sbir-batch", "look-again", "keep-again")
    rows, _ = sheet_of(firm, ref)
    assert len(drop_downs(firm, ref)) == 10 and rows["DEMO-C01-01"]["Fit"] and all(c["Reason"] for c in rows.values())


def test_writing_the_table_again_updates_it_in_place_and_keeps_the_lead_s_choice(firm):
    """Writing the table twice (keep, then a later write) updates it in place: a person's choice in an Assignee drop-down stays, the
    table is not made again."""
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    run = run_of(firm, ref, "openteams-sbir-batch")
    out = firm.pack.actions["dms.write-table"](firm.engine, run, None, {"field": "topics", "place": "topics", "key": "topic_number",
                                                                         "key_extra": "solicitation_number", "columns": [
        {"label": "Topic", "field": "topic_number"}, {"label": "Assignee", "field": "assignee", "role": "sbir-sme"}]},
                                               firm.engine.automation_actor(run))
    assert "Updated 10 row(s)" in out["summary"]
    xml = zipfile.ZipFile(io.BytesIO(file_of(firm, ref))).read("word/document.xml").decode()
    assert xml.count("<w:tbl>") == 1 and drop_downs(firm, ref)["DEMO-C01-01"]["value"] == "ethan"


def test_a_draft_that_could_not_be_written_comes_to_the_lead_all_the_same_and_keeping_it_writes_it(firm, monkeypatch):
    """The write of the analyst's draft fails: its on_fail still brings the lead the decision, and keeping writes the draft then,
    under the note that says who kept it, the batch marked as an agent's words."""
    write, broken = firm.pack.actions["openteams.sbir-write-draft"], [True]

    def fails(*a, **k):
        if broken[0]:
            raise ValueError("the file store is full")
        return write(*a, **k)
    monkeypatch.setitem(firm.pack.actions, "openteams.sbir-write-draft", fails)
    ref = reviewed(firm)
    assert stop(firm, ref) == "to-keep" and not read(firm, ref).get("file")
    broken[0] = False
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    assert note_of(firm, ref).startswith(f"{DRAFTED}, and kept by Priya Singh on 2026-12-01.")
    assert "Why, topic by topic" in words_of(firm, ref) and read(firm, ref)["meta"]["kept"]["outside"] is True
    assert read(firm, ref)["topics"][0]["fit"]


def test_a_document_the_analyst_cited_in_a_reason_reads_as_its_key_and_title_in_the_rows_and_the_proposals(firm, monkeypatch):
    company_documents(firm)
    standin = firm._lib.drafts.review_standin
    found = []

    def cited(ctx):
        out = standin(ctx)
        doc = firm._lib.drafts._documents(ctx)[0]            # a document the step found, so the guard lets the review cite it
        found.append(doc["key"])
        out["answer"]["assessments"] = [f"{ln.rsplit(' | ', 1)[0]} | [[{doc['key']}]] describes work like this." for ln in out["answer"]["assessments"]]
        return out
    monkeypatch.setattr(firm._lib.drafts, "review_standin", cited)
    ref = kept(firm)
    key = found[0]
    title = next(d["title"] for d in firm.records.search("Document", limit=None) if firm.key_of(f"Document/{d['id']}") == key)
    rows = read(firm, ref)["topics"]
    assert all("[[" not in r["reason"] and "]]" not in r["reason"] for r in rows)
    assert all(f"{key} ({title}) describes work like this." == r["reason"] for r in rows)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    assert proposal(firm, "DEMO-C01-01")["reason"].startswith(f"{key} ({title}) describes")
    lb = firm._lib.pages
    assert lb.readable(firm, "no links here") == "no links here" and lb.readable(firm, "[[Team handbook]] ok [[Elsewhere]] [[DOC-1|its words]]") == "Team handbook ok Elsewhere its words"


def test_the_review_is_dropped_for_the_month_s_topics_alone_and_the_lead_goes_on(firm):
    company_documents(firm)
    docs_before = {p["title"] for p in firm.records.search("Document", limit=None)}
    ref = reviewed(firm)
    drafted = read(firm, ref)["file"]["blob"]
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "drop")
    b = read(firm, ref)
    assert stop(firm, ref) == "under-review" and all(r.get("fit") is None for r in b["topics"])
    assert not any(c["Fit"] or c["Reason"] for c in sheet_of(firm, ref)[0].values()) and len(drop_downs(firm, ref)) == 10   # the table, no review in it
    assert {p["title"] for p in firm.records.search("Document", limit=None)} == docs_before
    assert item_for(firm, run_of(firm, ref, "openteams-sbir-batch"), "assign")
    words = words_of(firm, ref)
    assert "Priya Singh dropped the analyst agent's review on 2026-12-01. The month's topics are in the table in this document." in words
    assert all(r["topic_number"] in words for r in b["topics"]) and "Why, topic by topic" not in words
    assert note_of(firm, ref) == ("Written by Nova on 2026-12-01 when Priya Singh dropped the analyst agent's review; the review is in "
                                  "this document's History.")
    assert b["file"]["blob"] != drafted and drafted in history_blobs(firm, ref)          # the review stays in the History
    assert b["meta"]["kept"]["outside"] is True                                          # and so the batch stays marked
    assert "No topic is assigned yet" in refused(lambda: accept(firm, ref))[0]
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    assert [p["topic_number"] for p in proposals(firm)] == ["DEMO-C01-01"] and read(firm, ref)["status"] == "released"


def test_the_lead_asks_for_one_more_draft_which_takes_the_first_one_s_place_and_the_first_stays_in_the_history(firm, monkeypatch):
    standin = firm._lib.drafts.review_standin

    def again(ctx):                       # the stand-in says in its second draft what it was asked to change
        out = standin(ctx)
        asked = (ctx.get("context") or {}).get("look.changes")
        if asked:
            out["answer"]["body"] += f"\n\nThis draft was asked to be: {asked}"
        return out
    monkeypatch.setattr(firm._lib.drafts, "review_standin", again)
    ref = reviewed(firm)
    first = run_of(firm, ref, "openteams-sbir-batch")["ctx"]["review"]
    drafted = read(firm, ref)["file"]["blob"]
    assert refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "look", "redraft"))      # say what to change
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "redraft", changes="Shorter, and lead with the open-source topics.")
    assert stop(firm, ref) == "redrafting" and read(firm, ref)["file"]["blob"] == drafted   # the first stays until the second is written
    run = run_of(firm, ref, "openteams-sbir-batch")
    seen = firm.engine.context(firm.member(AGENT), item_for(firm, run, "redo"))["context"]
    assert seen["look.changes"] == "Shorter, and lead with the open-source topics." and "review" not in seen
    assert first["body"] not in json.dumps(seen, default=str)
    run_all_local(firm, log=quiet)
    run = run_of(firm, ref, "openteams-sbir-batch")
    assert run["ctx"]["redo"]["by"] == AGENT and item_for(firm, run, "look-again")
    assert [e for e in firm.engine.context(firm.member("priya"), item_for(firm, run, "look-again"))["step"]["outcomes"]] == ["keep-again", "drop-again"]
    assert read(firm, ref)["file"]["blob"] != drafted and drafted in history_blobs(firm, ref)
    assert "This draft was asked to be: Shorter" in words_of(firm, ref) and "No person has checked it yet" in note_of(firm, ref)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look-again", "keep-again")
    b = read(firm, ref)
    assert stop(firm, ref) == "under-review" and b["meta"]["kept"]["outside"] and "kept by Priya Singh" in note_of(firm, ref)
    assert "This draft was asked to be: Shorter" in words_of(firm, ref) and b["topics"][0]["fit"]


def test_the_second_draft_may_be_dropped_and_there_is_no_third(firm):
    ref = reviewed(firm)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "redraft", changes="Again.")
    run_all_local(firm, log=quiet)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look-again", "drop-again")
    b = read(firm, ref)
    assert stop(firm, ref) == "under-review" and "Priya Singh dropped the analyst agent's review" in words_of(firm, ref)
    assert note_of(firm, ref).startswith("Written by Nova on 2026-12-01 when Priya Singh dropped") and all(r.get("fit") is None for r in b["topics"])


def test_the_hard_rules_on_the_review_refuse_an_unknown_topic_an_address_it_was_not_given_and_the_rest(firm):
    ref = opened(firm)
    guard = firm._lib.guards.review_draft
    ok = good_review(firm, ref)
    assert guard(ok, review_ctx(firm, ref), firm) == []
    bad = lambda **c: guard({**ok, **c}, review_ctx(firm, ref), firm)   # noqa: E731
    assert any("DEMO-NOPE" in p and "not in this batch" in p for p in bad(assessments=[*ok["assessments"], "DEMO-NOPE | strong | yes | x"]))
    assert any("DEMO-C01-01 has no assessment" in p for p in bad(assessments=ok["assessments"][1:]))
    assert any("assessed twice" in p for p in bad(assessments=[*ok["assessments"], ok["assessments"][0]]))
    assert any("strong, possible or weak" in p for p in bad(assessments=["DEMO-C01-01 | great | yes | x", *ok["assessments"][1:]]))
    assert any("yes or no" in p for p in bad(assessments=["DEMO-C01-01 | strong | maybe | x", *ok["assessments"][1:]]))
    assert any("is not TOPIC |" in p for p in bad(assessments=["DEMO-C01-01 strong", *ok["assessments"][1:]]))
    assert any("https://evil.example/x" in p and "not an address the solicitations gave" in p for p in bad(body="See https://evil.example/x"))
    assert any("[[DOC-99]]" in p for p in bad(body="See [[DOC-99]]"))
    assert any("picture" in p for p in bad(body="![x](https://topics.example/demo/doe-2027-01/c01-01)"))
    assert any("raw HTML" in p for p in bad(body="<b>x</b>"))
    assert any("points to 'javascript:alert" in p for p in bad(body="[x](javascript:alert(1))"))
    assert any("headline" in p for p in bad(title=""))
    assert any("write the review" in p for p in bad(body=""))
    assert any("characters: keep it under" in p for p in bad(body="x" * 40000))
    # a link to a controlled document it was shown, and to an address a topic gave, is fine
    assert bad(body="[[DOC-2]] and https://topics.example/demo/nsf-2027-02/n02-01.") == []


def test_an_agent_s_refused_review_is_not_taken_and_a_good_one_is(firm):
    ref = opened(firm)
    run = run_of(firm, ref, "openteams-sbir-batch")
    item = item_for(firm, run, "review")
    agent = firm.member(AGENT)
    firm.engine.claim(agent, item)
    why = refused(lambda: firm.engine.complete(agent, item, {**good_review(firm, ref), "body": "Visit https://evil.example/x"}))
    assert any("evil.example" in p for p in why)
    firm.engine.complete(agent, item, good_review(firm, ref))
    assert item_for(firm, run_of(firm, ref, "openteams-sbir-batch"), "look")


# ------------------------------------------------------------------------------------- the lead assigns topics on the page
def patch_document(h, ref, change, by="priya"):
    """A hand edit of the batch's Word file's XML (as a person with an editor could make): ``change(xml) -> xml``, kept as a new version."""
    of = next(m.module for m in h.pack.modules if m.id == "dms").lib.office_flip
    data = file_of(h, ref)
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
    new = of.rewrite(data, {"word/document.xml": change(xml).encode("utf-8")})
    att = h.add_file(h.member(by), "SbirBatch", new, read(h, ref)["file"]["name"], word(h).DOCX)
    h.update_record(h.member(by), ref, {"file": att})


def test_accepting_is_refused_in_words_naming_the_topic_when_nothing_or_no_sme_is_assigned(firm):
    ref = kept(firm)
    say = lambda: refused(lambda: accept(firm, ref))
    lead, fix = "Not accepted, the batch is still open.", "Correct the choices in the Word document, then try again."
    assert say() == [f"{lead} No topic is assigned yet. In the table of topics in the batch's Word document, choose a person in Assignee "
                     "for each topic to pursue, then accept the batch (or reject the whole batch)."]
    title = {r["topic_number"]: r["title"] for r in read(firm, ref)["topics"]}
    where = f"Assignee for DEMO-C01-01, {title['DEMO-C01-01']}"
    # an SME who was chosen and then lost the role, or left, is refused before the decision, by name and topic
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    firm.authz.delete([("group:sbir-sme", "member", member_ref("ethan"))])
    assert say() == [f"{lead} Ethan Bouchard ({where}) is not in the SBIR subject-matter expert group: choose someone who is. {fix}"]
    firm.authz.write([("group:sbir-sme", "member", member_ref("ethan"))])
    firm.db.members.set("ethan", {"status": "inactive"})
    assert say() == [f"{lead} Ethan Bouchard ({where}) is not an active person of the organization: choose a person who is. {fix}"]
    firm.db.members.set("ethan", {"status": "active"})
    # a drop-down whose words match no choice, one for a topic that is not the batch's, and a topic with two
    assign_topics(firm, ref, {"DEMO-N02-01": "chloe"})
    patch_document(firm, ref, lambda x: x.replace(">Chloe", ">Somebody else", 1))
    assert say() == [f"{lead} The Assignee choice for DEMO-N02-01, {title['DEMO-N02-01']} cannot be read: choose again from the list. {fix}"]
    assign_topics(firm, ref, {"DEMO-N02-01": "chloe"})
    patch_document(firm, ref, lambda x: x.replace('w:val="assignee:DEMO-N02-01"', 'w:val="assignee:DEMO-X99-99"'))
    assert say() == [f"{lead} A drop-down in the Word document is for DEMO-X99-99, which is not a row of the table: put it back as it was. {fix}"]
    patch_document(firm, ref, lambda x: x.replace('w:val="assignee:DEMO-X99-99"', 'w:val="assignee:DEMO-C01-01"'))
    assert say() == [f"{lead} DEMO-C01-01 has two drop-downs for Assignee in the Word document: keep one. {fix}"]
    assert not proposals(firm) and stop(firm, ref) == "under-review"


def test_accept_makes_a_proposal_for_each_assigned_topic_with_its_sme_and_the_batch_closes(firm):
    ref = proposed(firm, ("DEMO-C01-01", "DEMO-N02-01"), ("ethan", "chloe"))
    b = read(firm, ref)
    assert b["status"] == "released" and b["outcome"] == "Proposals made for the topics assigned in the table of the batch's Word document."
    one, two = proposal(firm, "DEMO-C01-01"), proposal(firm, "DEMO-N02-01")
    assert len(proposals(firm)) == 2 and one["sme"] == "ethan" and two["sme"] == "chloe"
    assert not one.get("package") and "SBIR submission template" in one["package_note"]   # no submission template: a note, and the proposal goes on
    assert schema.ref_of(one["batch"]) == ref and one["status"] == "draft" and one["fit"] == "strong"
    assert one["title"] == "Open-source workflow tools for reproducible scientific computing" and one["agency"] == "Department of Energy"
    assert one["solicitation_number"] == "DEMO-DOE-2027-01" and one["close_date"] and one["link"].startswith("https://topics.example/")
    assert firm.key_of(ref_of("SbirProposal", one)).startswith("SBIR-")
    assert read(firm, ref_of("SbirProposal", one))["reason"]
    assert run_of(firm, ref, "openteams-sbir-batch")["status"] == "completed"
    assert refused(lambda: firm.update_record(firm.member("priya"), ref, {**b, "topics": []}), Exception)   # a closed batch changes no more
    rows = {r["topic_number"]: r for r in b["topics"]}
    assert schema.ref_of(rows["DEMO-C01-01"]["proposal"]) == ref_of("SbirProposal", one) and not rows["DEMO-C01-03"].get("proposal")
    # each proposal's own workflow started on create, and it sits under the batch in the tree
    pref1 = ref_of("SbirProposal", one)
    run = run_of(firm, pref1, "openteams-sbir-proposal")
    assert run["status"] == "running" and run["ctx"]["draft"]["by"] == AGENT                  # the analyst drafted it on create
    assert stop(firm, pref1) == "to-keep" and not one.get("body")                             # the SME decides
    assert note_of(firm, pref1).startswith(f"{DRAFTED}. No person has checked it yet: the SME keeps it")
    kids = firm.children(firm.member("priya"), ref_of("DocumentFolder", proposals_folder(firm)))
    assert sorted(k["id"] for k in kids) == sorted([one["id"], two["id"]]) and {k["resourceType"] for k in kids} == {"SbirProposal"}


def released_submission_template(h, where="SBIR Documents") -> str:
    """A released template titled "SBIR submission template" (the proposal's start edge finds it by that title) in the SBIR space (``where``
    names the space), with one document in it: written by Priya, released by Ethan, who wrote none of it."""
    from dmstree import doc, ref as ref_of_record, release, template
    space = ref_of("DocumentSpace", space_page(h, where))
    t = template(h, "priya", "SBIR submission template", space)
    doc(h, "priya", "Technical volume", t, body="Technical objectives.")
    ref = ref_of_record(t)
    release(h, ref, who="priya", controller="ethan")
    return ref


def signed_meanings(h, ref: str) -> list[tuple[str, str]]:
    """Who signed the record, and the meaning, in the order they did."""
    return [(g["by"], g["meaning"]) for g in reversed(h.signatures(h.member("priya"), ref))]


def test_a_released_template_makes_each_proposal_s_package_in_the_month_s_submissions_folder_once_and_the_record_links_it(firm):
    from nova import schema
    tpl = released_submission_template(firm)
    ref = proposed(firm, ("DEMO-C01-01", "DEMO-N02-01"), ("ethan", "chloe"))
    folder = month_folders(firm)["submissions"]
    assert not read(firm, ref).get("package")                      # the batch has no package: its summary is in its own body
    one, two = proposal(firm, "DEMO-C01-01"), proposal(firm, "DEMO-N02-01")
    for rec, sme in ((one, "ethan"), (two, "chloe")):
        assert not rec.get("package_note"), rec.get("package_note")
        mine = read(firm, schema.ref_of(rec["package"]))
        assert mine["title"] == firm.title(rec) and mine["keeper"] == sme and mine["status"] == "drafting"
        assert schema.ref_of(mine["made_from"]) == tpl and schema.ref_of(mine["owned_by"]) == folder   # in the month's Submissions folder
        assert mine["every_field_required"] is True                                                    # no field may be left empty
    assert len({schema.ref_of(one["package"]), schema.ref_of(two["package"])}) == 2 and len(firm.records.search("SbirPackage", limit=None)) == 2
    # run again, as a retry of the proposal's run does: the record names its package, so nothing more is made
    pr = ref_of("SbirProposal", one)
    run = run_of(firm, pr, "openteams-sbir-proposal")
    params = {"template": "SBIR submission template", "keeper": "ethan", "link": "package", "note": "package_note"}
    out = firm.pack.actions["openteams.sbir-make-package"](firm.engine, run, SimpleNamespace(id="package"), params, firm.engine.automation_actor(run))
    assert out["made"] is False and len(firm.records.search("SbirPackage", limit=None)) == 2


def test_a_package_template_kept_in_the_sbir_templates_space_makes_each_proposal_s_package(firm):
    """The template is found by its title, whatever space holds it: kept in SBIR Templates (a private space of its own), it still makes the
    proposal's package, which is filed in the month's Submissions folder of SBIR Documents."""
    from nova import schema
    cfg = firm._lib.config.settings(firm)
    firm._lib.pages.ensure_space(firm, firm.member("priya"), cfg, which="templates_space")
    tpl = released_submission_template(firm, "SBIR Templates")
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    one = proposal(firm, "DEMO-C01-01")
    assert not one.get("package_note"), one.get("package_note")
    mine = read(firm, schema.ref_of(one["package"]))
    assert schema.ref_of(mine["made_from"]) == tpl and schema.ref_of(mine["owned_by"]) == month_folders(firm)["submissions"]
    assert firm.owner_chain(mine)[-1] == ref_of("DocumentSpace", space_page(firm, "SBIR Documents"))   # filed with the work, not with the templates


def test_an_sme_has_one_row_of_work_for_each_proposal_the_package_gives_its_keeper_no_task_and_its_documents_stay_editable(firm):
    """One SME, one track: the proposal's own task is the SME's only row, whose checklist is the package; the package's keeper is given no task
    to prepare it (``no_task``), and the SMEs hold document-author as well as sbir-sme, so they may edit the package's documents."""
    from nova import schema
    released_submission_template(firm)
    assert {"sbir-sme", "document-author"} <= set(firm.member("chloe")["roles"])
    proposed(firm, ("DEMO-C01-01", "DEMO-N02-01"), ("ethan", "chloe"))
    rows = lambda who: [i for i in firm.db.items.find({"assignee": who, "status": {"$in": ["open", "claimed"]}}) if i.get("kind") != "notice"]   # noqa: E731
    for number, sme in (("DEMO-C01-01", "ethan"), ("DEMO-N02-01", "chloe")):
        pkg = schema.ref_of(proposal(firm, number)["package"])
        assert read(firm, pkg)["no_task"] is True
        assert not firm.engine.runs(record=pkg, limit=5)       # nothing is asked of anyone on the package, so no run walks it while it drafts
        assert len(rows(sme)) == 1                                                                                   # one row for the proposal
        docs = [d for d in firm.records.search("Document", limit=None) if schema.ref_of(d.get("owned_by") or {}) == pkg]
        assert docs, "the package holds the documents made from the template"
        draft = next(d for d in docs if d["status"] == "draft")
        edited = firm.update_record(firm.member(sme), f"Document/{draft['id']}", {"body": "Edited by the SME."})
        assert edited["body"] == "Edited by the SME."
    keep_application(firm, "DEMO-C01-01", "ethan")
    (row,) = rows("ethan")
    assert row["step_id"] == "sme" and row["step_title"] == "Write the proposal's package, then send it to management"


REQUIRES = "{REQUIRES INPUT}"
COST_NAMES = [("fill_agency", "Inputs!$B$2"), ("fill_rate", "Inputs!$B$3"), ("fill_start", "Inputs!$B$4")]


def fielded_submission_template(h) -> str:
    """A released "SBIR submission template" whose documents have fields: a Word cover sheet (what Nova knows of a proposal, a
    technical abstract, and a principal investigator no one has said) and a cost workbook (the agency, a rate and a start date)."""
    from dmstree import doc, ref as ref_of_record, release, template
    from test_dms_templates import dotx, para, sdt, sdt_block
    from test_dms_xlsx_fill import book
    space = ref_of("DocumentSpace", space_page(h))
    t = template(h, "priya", "SBIR submission template", space)
    doc(h, "priya", "Cover sheet", t, ("Cover sheet.dotx", dotx(
        para("Proposal: ", sdt(1, "proposal_key", "Proposal key")), para("Topic: ", sdt(2, "topic_number", "Topic number")),
        para("Title: ", sdt(3, "topic_title", "Topic title")), para("Agency: ", sdt(4, "agency", "Agency")),
        para("Expert: ", sdt(5, "sme", "Subject matter expert")), sdt_block(6, "abstract", "Technical abstract"),
        para("Lead: ", sdt(7, "pi_name", "Principal investigator")))))
    doc(h, "priya", "Cost workbook", t, ("Cost workbook.xltx", book(COST_NAMES, template=True)))
    ref = ref_of_record(t)
    release(h, ref, who="priya", controller="ethan")
    return ref


def package_docs(h, pkg: str) -> dict:
    """The package's documents by title: ``{title: ref}``."""
    lib = next(m for m in h.pack.modules if m.id == "dms").module.lib
    return {d["title"]: r for r, d in lib.package_fields.package_documents(h, pkg)}


def word_field(h, doc_ref: str, tag: str) -> str:
    from test_dms_templates import document_xml
    xml = document_xml(h.db.get_file(read(h, doc_ref)["file"]["blob"])[0])
    m = re.search(rf'<w:sdt>(?:(?!</w:sdt>).)*?<w:tag w:val="{tag}"/>.*?</w:sdt>', xml, re.S)
    return m.group(0) if m else ""


def red_cell(data: bytes, cell_ref: str) -> bool:
    from test_dms_xlsx_fill import S1, cell, part
    s = re.search(r' s="(\d+)"', cell(data, S1, cell_ref))
    styles = part(data, "xl/styles.xml")
    xfs = re.findall(r"<xf [^>]*?/?>", styles[styles.find("<cellXfs"):])
    font = int(re.search(r'fontId="(\d+)"', xfs[int(s.group(1)) if s else 0]).group(1))
    fonts = re.findall(r"<font>.*?</font>|<font/>", styles[styles.find("<fonts"):styles.find("</fonts>")], re.S)
    return "FF0000" in fonts[font].upper()


def test_the_month_s_folders_are_made_once_and_found_again_by_what_nova_remembers_never_by_their_title(firm):
    opened(firm)
    space = ref_of("DocumentSpace", space_page(firm))
    first = month_folders(firm)
    assert set(first) == {"month", "topics", "proposals", "submissions"}
    count = len(firm.records.search("DocumentFolder", limit=None))
    pages, priya = firm._lib.pages, firm.member("priya")
    assert pages.month_folders(firm, priya, space, "2026-12") == first and len(firm.records.search("DocumentFolder", limit=None)) == count
    firm.update_record(priya, first["month"], {"title": "Dec 2026 (renamed)"})           # renamed: still the month's
    firm.create_record(priya, "DocumentFolder", {"title": "Topics", "owned_by": {"reference": space}})   # a namesake elsewhere is not
    assert pages.month_folders(firm, priya, space, "2026-12") == first
    stray = firm.create_record(priya, "DocumentFolder", {"title": "Submissions", "owned_by": {"reference": space}})
    known = firm.db.get_setting("sbir_months")
    known["2026-12"] = {**first, "topics": "DocumentFolder/gone", "submissions": f"DocumentFolder/{stray['id']}"}
    firm.db.set_setting("sbir_months", known)                                             # one gone, one moved out of the month
    again = pages.month_folders(firm, priya, space, "2026-12")
    assert again["month"] == first["month"] and again["proposals"] == first["proposals"]
    assert again["topics"] not in (first["topics"], "DocumentFolder/gone") and again["submissions"] != f"DocumentFolder/{stray['id']}"
    for part, title in (("topics", "Topics"), ("submissions", "Submissions")):            # made again, in the month
        assert read(firm, again[part])["title"] == title and schema.ref_of(read(firm, again[part])["parent"]) == first["month"]
    assert month_folders(firm) == again


def test_a_proposal_s_package_has_what_nova_knows_filled_when_made_and_the_analyst_s_answers_the_rest_marked_red(firm):
    fielded_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = pref(firm, "DEMO-C01-01")
    p = read(firm, ref)
    pkg = schema.ref_of(p["package"])
    assert read(firm, pkg)["every_field_required"] is True
    docs = package_docs(firm, pkg)
    cover, cost = docs["Cover sheet"], docs["Cost workbook"]
    known = {"proposal_key": firm.key_of(ref), "topic_number": "DEMO-C01-01", "topic_title": p["title"],
             "sme": firm.member("ethan")["name"]}
    if p.get("agency"):
        known["agency"] = p["agency"]
    for tag, words in known.items():                       # what Nova knows, written when the package was made
        got = word_field(firm, cover, tag)
        assert html.escape(" ".join(str(words).split()), quote=False) in got and "showingPlcHdr" not in got and REQUIRES not in got, tag
    abstract = word_field(firm, cover, "abstract")         # the analyst's answer (the stand-in: the topic's objectives)
    assert "showingPlcHdr" not in abstract and REQUIRES not in abstract and "FF0000" not in abstract
    lead = word_field(firm, cover, "pi_name")              # what it could not answer: marked, in red
    assert REQUIRES in lead and '<w:color w:val="FF0000"/>' in lead
    from test_dms_xlsx_fill import S1, cell, part
    data = firm.db.get_file(read(firm, cost)["file"]["blob"])[0]
    for c in ("B3", "B4"):
        assert red_cell(data, c) and (REQUIRES in cell(data, S1, c) or REQUIRES in part(data, "xl/sharedStrings.xml")), c
    assert not red_cell(data, "B2") or not p.get("agency")
    said = " ".join(str(e.get("data")) for e in firm.db.events.find({"subject": cover}))
    assert "Filled by the analyst agent" in said and f"Marked {REQUIRES} in red" in said
    assert "marked" in said_by_proposal_draft(firm, ref)
    # the package is not sent for review while a field is unanswered: each document by its key and title, each field by its title
    with pytest.raises(Invalid) as e:
        firm.update_record(firm.member("ethan"), pkg, {"status": "review"}, run_id="run-send")   # as the proposal's work sends it
    words = " ".join([str(e.value), *getattr(e.value, "problems", [])])
    assert f"Principal investigator (marked {REQUIRES}) in {firm.key_of(cover)} Cover sheet" in words
    assert f"Rate (marked {REQUIRES}) and Start (marked {REQUIRES}) in {firm.key_of(cost)} Cost workbook" in words
    # the SME writes them (here as the fill dialog's action does): the red goes, and the package goes for review
    run = {"id": "run-fill", "workflow_id": "dms-document-fill", "record": pkg, "started_by": "ethan"}
    firm.pack.actions["dms.fill-package"](firm.engine, run, None, {"package": pkg, "said": "Filled by Ethan", "values": {
        "pi_name": "Ethan", "rate": 150, "start": "2027-02-01", "agency": "Example agency (invented)"}}, firm.member("ethan"))
    lead = word_field(firm, cover, "pi_name")
    assert "Ethan" in lead and REQUIRES not in lead and "FF0000" not in lead
    data = firm.db.get_file(read(firm, cost)["file"]["blob"])[0]
    assert not red_cell(data, "B3") and not red_cell(data, "B4")
    firm.update_record(firm.member("ethan"), pkg, {"status": "review"}, run_id="run-send")
    assert read(firm, pkg)["status"] == "review"


def test_nobody_sends_a_proposal_s_package_for_review_by_hand_whatever_stage_the_proposal_is_at(firm):
    """The package is sent by the proposal's work (management's submission): an SME who sends it by hand while the proposal is early (at the
    draft, at their own task, at management's review) is refused in words, and the proposal's own send still goes. The package is an
    SbirPackage, the kind whose Send for review only a workflow makes."""
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = pref(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    assert pkg.startswith("SbirPackage/")
    send = lambda: firm.update_record(firm.member("ethan"), pkg, {"status": "review"})   # noqa: E731 - what the Send for review button does
    assert stop(firm, ref) == "to-keep" and "only a workflow" in refused(send, Denied)[0]            # the proposal is still a draft (docs3 shot 12)
    keep_application(firm, "DEMO-C01-01", "ethan")
    assert stop(firm, ref) == "sme-review" and "only a workflow" in refused(send, Denied)[0]                # the SME's own task
    decide(firm, "ethan", ref, WF, "sme", "to-management", assign={f"{WF}/manage": "daniel"})
    assert stop(firm, ref) == "review" and "only a workflow" in refused(send, Denied)[0]            # management's review
    assert read(firm, pkg)["status"] == "drafting"
    decide(firm, "daniel", ref, WF, "manage", "submitted", confirmation="CONF-DEMO-1", assign={f"{WF}/take": "priya"})   # the submission sends it
    decide(firm, "priya", ref, WF, "take", "taken")
    assert read(firm, pkg)["status"] == "review" and stop(firm, ref) == "package-review"


def test_a_proposal_s_package_kind_leaves_send_for_review_to_the_workflow_and_the_step_texts_point_at_the_warning_not_a_list_above(firm):
    t = firm.record_type("SbirPackage")
    assert next(m for m in t.lifecycle["transition"] if m["label"] == "Send for review")["by"] == "workflow"
    wf = firm.workflow(WF)[0]
    for step in ("sme", "fix"):
        text = wf.step(step).instructions
        assert "list above" not in text and "the warning in the dialog that sends it" in text and "says what is left" in text, step


def said_by_proposal_draft(h, ref: str) -> str:
    """What the analyst's unread write said, in its run's history."""
    run = run_of(h, ref, "openteams-sbir-proposal")
    got = [e["data"]["output"]["summary"] for e in h.db.events.find({"run_id": run["id"], "action": "action.ran"})
           if (e["data"].get("output") or {}).get("summary") and e["data"].get("action") == "openteams.sbir-write-application-draft"]
    assert got, "the analyst's draft was not written"
    return got[-1]


def test_management_cannot_submit_a_proposal_while_its_package_has_fields_to_fill_and_nothing_is_signed_until_they_are_filled(firm):
    fielded_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    docs = package_docs(firm, pkg)
    cover, cost = docs["Cover sheet"], docs["Cost workbook"]
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    iid = item_for(firm, run, "manage")

    def left_behind():
        return {a: firm.db.events.count({"run_id": run["id"], "action": a}) for a in ("gate.decided", "step.failed")}
    # the task says first, in words and by document, what is left (the same list is the SME's checklist, above their form)
    lines = firm.engine.warnings(firm.member("daniel"), run, firm.workflow("openteams-sbir-proposal")[0].step("manage"))
    assert lines[0].startswith(f"The package {firm.key_of(pkg)} has ") and " left to fill in 2 documents" in lines[0]
    assert f"Principal investigator in {firm.key_of(cover)}" not in " ".join(lines) and f"{firm.key_of(cover)} Cover sheet: Principal investigator" in " ".join(lines) and "proposal_key" not in " ".join(lines)
    with pytest.raises(Invalid) as e:   # refused before the manager signs (no gate.decided, which carries the signature): each document by its key and title, each field by its title
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-4")
    words = " ".join([str(e.value), *getattr(e.value, "problems", [])])
    assert "The proposal is not submitted while its package has fields to fill. Every field of every document in" in words
    assert f"Principal investigator (marked {REQUIRES}) in {firm.key_of(cover)} Cover sheet" in words
    assert f"Rate (marked {REQUIRES}) and Start (marked {REQUIRES}) in {firm.key_of(cost)} Cost workbook" in words
    assert left_behind() == {"gate.decided": 0, "step.failed": 0} and firm.db.items.get(iid)["status"] in ("open", "claimed")
    assert read(firm, ref)["status"] == "review" and read(firm, pkg)["status"] == "drafting" and not comments_on(firm, ref)
    # the SME fills them (as the fill dialog's action does): management submits, and the package goes for review with it
    run_fill = {"id": "run-fill", "workflow_id": "dms-document-fill", "record": pkg, "started_by": "ethan"}
    firm.pack.actions["dms.fill-package"](firm.engine, run_fill, None, {"package": pkg, "said": "Filled by Ethan", "values": {
        "pi_name": "Ethan", "rate": 150, "start": "2027-02-01", "agency": "Example agency (invented)"}}, firm.member("ethan"))
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-4", assign={"openteams-sbir-proposal/take": "priya"})
    assert read(firm, ref)["status"] == "review" and stop(firm, ref) == "to-controller" and read(firm, pkg)["status"] == "drafting"   # not Submitted yet
    decide(firm, "priya", ref, "openteams-sbir-proposal", "take", "taken")
    assert read(firm, pkg)["status"] == "review" and read(firm, pkg)["approver"] == "priya" and stop(firm, ref) == "package-review"
    assert said_by_proposal(firm, ref, "release-package").startswith("Sent the proposal's package")
    firm.engine.decide(firm.member("priya"), item_for(firm, run_of(firm, pkg, "dms-package", status="running"), "approve"), "approve", "Complete.")
    assert read(firm, pkg)["status"] == "released" and read(firm, ref)["status"] == "released"                                      # Submitted once its package is released
    assert read(firm, ref)["submitted_on"] == firm.engine.now().date().isoformat()
    assert left_behind() == {"gate.decided": 1, "step.failed": 0} and not comments_on(firm, ref)


def test_the_fill_in_form_is_in_words_labels_are_field_titles_and_a_known_value_says_where_it_came_from(firm):
    lib = next(m for m in firm.pack.modules if m.id == "dms").module.lib
    assert lib.templates.field_title("proposal_key") == "Proposal key"
    fields = [{"tag": "proposal_key", "name": "f1", "kind": "text", "times": 1, "guidance": "The proposal's number"},
              {"tag": "pi_name", "name": "f2", "kind": "text", "times": 1, "guidance": "Name the investigator"}]
    form = lib.templates._form(fields, {}, {"proposal_key": {"from": "SBIR-12", "words": "SBIR-12"}})
    one, two = form
    assert one["label"] == "Proposal key" and two["label"] == "Pi name"                      # the field's title, not its tag
    assert one["help"].startswith("Filled from SBIR-12: change it here if it is not right.") and one["default"] == "SBIR-12"
    assert two["help"].startswith("The template shows: Name the investigator.") and "default" not in two
    assert not any("Tag " in f["help"] or "It says now" in f["help"] or "proposal_key" in f["help"] for f in form)


def test_a_missing_or_unreleased_template_leaves_a_note_and_the_proposal_goes_on(firm):
    ref = proposed(firm, ("DEMO-C01-01",), ("ethan",))           # no template: a note, and the proposal is still made and walked
    p = proposal(firm, "DEMO-C01-01")
    assert not p.get("package") and "SBIR submission template" in p["package_note"] and p["status"] == "draft"
    assert stop(firm, pref(firm, "DEMO-C01-01")) == "to-keep" and not firm.records.search("SbirPackage", limit=None)
    from dmstree import doc, template
    space = ref_of("DocumentSpace", space_page(firm))
    template(firm, "priya", "SBIR submission template", space)       # a template that is only a draft is not made from either
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    assert not firm.records.search("SbirPackage", limit=None)


def test_the_proposal_s_package_is_made_from_the_released_template_titled_sbir_submission_template(firm):
    """The proposal's start edge names the template by its title, "SBIR submission template", and the package is made from the released
    Template of that title; one left under the old title, "SBIR proposal template", is not found (the note names the new title)."""
    from nova import schema
    wf = json.loads((OVERLAY / "workflows" / "openteams-sbir-proposal.json").read_text())
    assert '"template": "SBIR submission template"' in json.dumps(wf, indent=2) and "SBIR proposal template" not in json.dumps(wf)
    from dmstree import doc, ref as ref_of_record, release, template
    old = template(firm, "priya", "SBIR proposal template", ref_of("DocumentSpace", space_page(firm)))
    doc(firm, "priya", "Technical volume", old, body="Technical objectives.")
    release(firm, ref_of_record(old), who="priya", controller="ethan")
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    stale = proposal(firm, "DEMO-C01-01")
    assert not stale.get("package") and "SBIR submission template" in stale["package_note"]      # the old title makes nothing
    assert not firm.records.search("SbirPackage", limit=None)
    new = released_submission_template(firm)
    assert read(firm, new)["title"] == "SBIR submission template" and read(firm, new)["status"] == "released"
    run = run_of(firm, pref(firm, "DEMO-C01-01"), "openteams-sbir-proposal")
    params = {"template": "SBIR submission template", "keeper": "ethan", "link": "package", "note": "package_note"}
    out = firm.pack.actions["openteams.sbir-make-package"](firm.engine, run, SimpleNamespace(id="package"), params, firm.engine.automation_actor(run))   # the start edge's own step, run again
    assert out["made"] is True
    mine = read(firm, schema.ref_of(proposal(firm, "DEMO-C01-01")["package"]))
    assert schema.ref_of(mine["made_from"]) == new


def test_the_demo_makes_the_private_sbir_documents_space_and_a_started_batch_is_filed_in_it(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    team = snapshot_hub("openteams:sbir-demo", "openteams", lambda h: h.install("openteams", demo=True))
    [space] = [s for s in team.records.search("DocumentSpace", limit=None) if s["name"] == "SBIR Documents"]
    assert space["private"] is True and sorted(space["reach_roles"]) == sorted(_lib(team).config.SBIR_ROLES)
    assert not [s for s in team.records.search("DocumentSpace", limit=None) if s["name"] == "SBIR Submissions"]
    team.engine.start(team.member("priya"), "openteams-sbir-monthly")
    [b] = batches(team)
    assert team.owner_chain(b)[-1] == f"DocumentSpace/{space['id']}"        # the month's batch is filed in SBIR Documents


def test_a_space_named_sbir_documents_in_lower_case_is_still_the_one_the_default_setting_names(firm):
    lb, priya = firm._lib, firm.member("priya")
    [space] = [s for s in firm.records.search("DocumentSpace", limit=None) if s["name"] == "SBIR Documents"]
    firm.update_record(priya, f"DocumentSpace/{space['id']}", {**space, "name": "SBIR documents"})   # as an older organization named it
    firm.db.set_setting("organization_local", {"sbir": {k: v for k, v in SETTINGS["sbir"].items() if k != "space"}})   # the setting says none: the default
    cfg = lb.config.settings(firm)
    assert cfg["space"] == "SBIR Documents"
    assert lb.pages.space_of(firm, cfg)["id"] == space["id"]
    lb.demo.make(firm)                                                       # the demo finds it, and makes no second one
    assert [s["name"].casefold() for s in firm.records.search("DocumentSpace", limit=None)].count("sbir documents") == 1


def test_accepting_reads_the_roles_and_classes_made_under_settings_once_not_for_each_record_it_writes(firm, monkeypatch):
    """Accepting a batch writes some hundreds of records (each proposal, its package, its folders and documents), and every write
    asked the database for the roles and access classes made under Settings: of a minute's wait, a third. A request reads them once."""
    from nova import store
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    reads = []
    real = store.Collection.find

    def counting(self, *a, **k):
        if self.name in ("roles", "data_classes"):
            reads.append(self.name)
        return real(self, *a, **k)
    monkeypatch.setattr(store.Collection, "find", counting)
    with firm.definitions_read_once():   # as the web server holds each request
        accept(firm, ref)
    assert len(proposals(firm)) == 2
    assert reads.count("roles") <= 2 and reads.count("data_classes") <= 2, (reads.count("roles"), reads.count("data_classes"))


def test_accepting_puts_the_monthly_summary_right_after_the_note_and_the_lead_s_edits_after_keep_stay(firm):
    ref = reviewed(firm)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep", comment="Start with the DOE topics")
    edit_file(firm, ref, "The lead's line, written after keeping the review.")
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    accept(firm, ref)
    b = read(firm, ref)
    assert b["status"] == "released"
    programs = ", ".join(dict.fromkeys(r["program"] for r in b["topics"]))
    assert programs and b["programs"] == programs
    words = words_of(firm, ref)
    assert words.count("Monthly summary") == 1 and "Month: December 2026" in words and f"Programs: {programs}" in words
    assert f"New topics: {b['topic_count']}" in words
    # the note first, as it was; then the summary; then what the lead wrote and the review, as they were
    assert note_of(firm, ref).startswith(f"{DRAFTED}, and kept by Priya Singh on 2026-12-01.")
    order = ["kept by Priya Singh", "Monthly summary", "The lead's line, written after keeping the review.", "Why, topic by topic"]
    assert [words.index(w) for w in order] == sorted(words.index(w) for w in order)
    keys = {n: firm.key_of(pref(firm, n)) for n in ("DEMO-C01-01", "DEMO-N02-01")}
    recommended = sum(1 for r in b["topics"] if r.get("pursue") is True)                  # the Recommended column
    assert recommended == 3
    summary = next(ln for ln in words.splitlines() if ln.startswith("The analyst recommended"))
    assert summary == (f"The analyst recommended {recommended} of the {b['topic_count']} topics it assessed, and Priya Singh kept the review, "
                       f"noting: “Start with the DOE topics”. Priya Singh accepted the batch and assigned 2 topics: "
                       f"{keys['DEMO-C01-01']} (DEMO-C01-01) to Ethan Bouchard; {keys['DEMO-N02-01']} (DEMO-N02-01) to Chloe Campbell.")
    assert not any(r["reason"] and r["reason"] in summary for r in b["topics"])                  # never the analyst's own words
    assert "The month's summary, written when the batch closed." in history_comments(firm, ref)


def test_rejecting_writes_who_rejected_the_batch_and_why_in_its_summary(firm):
    ref = reviewed(firm)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "drop")
    decide(firm, "priya", ref, "openteams-sbir-batch", "assign", "reject-all", reason="None of it is our work this year.")
    b = read(firm, ref)
    words = words_of(firm, ref)
    assert b["status"] == "released" and not proposals(firm) and "Month: December 2026" in words
    assert ("Priya Singh dropped the analyst's review and went on with the topics alone. "
            "Priya Singh rejected the whole batch, so no topic became a proposal; the lead gave this reason: “None of it is our work this year”.") in words
    assert words.index("Monthly summary") < words.index("Priya Singh dropped the analyst agent's review on")   # right after the note


def test_a_batch_with_no_topics_says_so_in_its_summary_and_is_released_with_no_one_signing(firm, monkeypatch):
    sbir_gov(firm, monkeypatch, FakeSbir({}), agencies=["DOE"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    for _ in range(2):
        firm._lib.collect.collect(firm, NOON)
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    b = read(firm, ref)
    assert b["status"] == "released" and b["topic_count"] == 0 and b["effective"] and b["programs"] == "None"
    words = words_of(firm, ref)                                    # no review was written: a Word document holds the summary alone
    assert "Monthly summary" in words and "New topics: 0" in words and "Programs: None" in words
    assert "No new topics were found this month, so there was nothing to review or assign." in words
    assert note_of(firm, ref) == "Written by Nova on 2026-12-01 when the batch closed."
    assert signed_meanings(firm, ref) == []             # no one decided anything, so no one signed


def test_a_batch_released_without_topics_names_who_released_it_and_why_in_its_summary(firm, monkeypatch):
    from nova import outside
    fake = sbir_gov(firm, monkeypatch)
    fake.fail = outside.Refused(403, "Forbidden")
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    for n in (1, 2, 3):
        firm._lib.collect.collect(firm, NOON + timedelta(hours=n))
    decide(firm, "priya", ref, "openteams-sbir-batch", "load", "close", reason="SBIR.gov is down all week.")
    b = read(firm, ref)
    assert b["status"] == "released" and b["topic_count"] == 0
    assert ("The month's topics could not be read from SBIR.gov. Priya Singh closed the batch without topics: SBIR.gov is down all week.") in words_of(firm, ref)
    assert [who for who, _ in signed_meanings(firm, ref)] == ["priya"]


def said_by(h, ref: str, step: str) -> str:
    """What the batch's run said an automation step did (its answer's summary)."""
    got = [e["data"]["output"]["summary"] for e in h.db.events.find({"run_id": run_of(h, ref, "openteams-sbir-batch")["id"], "action": "action.ran"})
           if e["data"].get("step") == step]
    assert got, f"{step} did not run"
    return got[0]


def test_the_batch_is_released_with_the_lead_s_signature_at_every_close_the_lead_decides(firm):
    ref = kept(firm)
    assert read(firm, ref)["status"] == "draft" and not read(firm, ref).get("effective")      # a draft while the analyst and the lead work
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    b = read(firm, ref)
    assert b["status"] == "released" and b["effective"] and stop(firm, ref) == "released"
    got = signed_meanings(firm, ref)
    assert [who for who, _ in got] == ["priya"] and got[0][1]               # the lead's, with the meaning the gate says
    assert said_by(firm, ref, "accept-summary").startswith("Wrote the month's summary")


def test_closing_the_batch_is_signed_as_closing_the_month_and_the_batch_has_no_read_and_understood_signature(firm):
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    assert [m for _, m in signed_meanings(firm, ref)] == ["I close this month's batch"]
    assert all(g["meaning"] != "I have read and understood this document" for g in firm.signatures(firm.member("priya"), ref))
    assert "I have read and understood this document" not in [s["meaning"] for s in firm.record_type("SbirBatch").signatures]
    assert "I have read and understood this document" in [s["meaning"] for s in firm.record_type("Document").signatures]   # a document keeps it


def test_a_summary_that_cannot_be_written_never_stops_the_batch_from_closing(firm, monkeypatch):
    lb = firm._lib
    monkeypatch.setattr(lb.summary, "values_for", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no words today")))
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    b = read(firm, ref)
    assert b["status"] == "released" and len(proposals(firm)) == 1 and "Monthly summary" not in words_of(firm, ref)
    assert said_by(firm, ref, "accept-summary").startswith("The month's summary was not written") and "no words today" in said_by(firm, ref, "accept-summary")


def test_the_summary_is_written_once_and_a_step_tried_again_leaves_the_word_document_as_it_is(firm):
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    blob = read(firm, ref)["file"]["blob"]
    write = firm.pack.actions["openteams.sbir-write-summary"]
    got = write(firm.engine, run_of(firm, ref, "openteams-sbir-batch"), None, {"how": "accepted", "by": "Priya Singh"}, firm.member("priya"))
    assert got == {"written": False, "summary": "The month's summary is already in the batch's Word document."}
    assert read(firm, ref)["file"]["blob"] == blob and words_of(firm, ref).count("Monthly summary") == 1


def test_accept_reads_the_drop_downs_as_they_stand_and_leaves_out_the_topics_with_no_assignee(firm):
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    assign_topics(firm, ref, {"DEMO-N02-01": "chloe"})             # saved after the first: both are in the document when accepted
    accept(firm, ref)
    assert [p["topic_number"] for p in proposals(firm)] == ["DEMO-C01-01", "DEMO-N02-01"]


def test_accept_takes_the_assignees_still_open_in_the_office_editor(firm):
    """The lead picked the assignees in Collabora and accepted without closing the document: what Collabora holds is saved, as the
    lead's, and accepted."""
    from nova.integrations.wopi import Wopi
    ref = kept(firm)
    priya, w = firm.member("priya"), Wopi(firm, None)
    sess = w.open(priya, ref, "file", read(firm, ref)["file"]["blob"])
    typed = edit_table(firm, ref, {("DEMO-C01-01", "Assignee"): "ethan"}, save=False)
    w.put_file(priya, {"w": True}, sess, {"x-cool-wopi-isautosave": "true"}, typed)
    assert drop_downs(firm, ref)["DEMO-C01-01"]["value"] == ""                    # a working copy, not yet the record's file
    accept(firm, ref)
    assert [(p["topic_number"], p["sme"]) for p in proposals(firm)] == [("DEMO-C01-01", "ethan")]
    assert sheet_of(firm, ref)[0]["DEMO-C01-01"]["Proposal"] == firm.key_of(pref(firm, "DEMO-C01-01"))


def test_each_proposal_is_written_into_its_topic_s_row_and_the_batch_keeps_its_owner_title_parent_and_marks(firm):
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    before = read(firm, ref)
    accept(firm, ref)
    b = read(firm, ref)
    one, two = pref(firm, "DEMO-C01-01"), pref(firm, "DEMO-N02-01")
    rows = {r["topic_number"]: r for r in b["topics"]}
    assert schema.ref_of(rows["DEMO-C01-01"]["proposal"]) == one and schema.ref_of(rows["DEMO-N02-01"]["proposal"]) == two
    assert rows["DEMO-C01-01"]["assignee"] == "ethan" and rows["DEMO-N02-01"]["assignee"] == "chloe"
    assert not rows["DEMO-C01-03"].get("proposal") and not rows["DEMO-C01-03"].get("assignee")   # a topic not pursued has no proposal
    assert [{k: v for k, v in r.items() if k not in ("proposal", "assignee")} for r in b["topics"]] == before["topics"]   # nothing else changed
    # the table in the Word document: each proposal's key in its row's Proposal cell, every other cell as the lead left it
    rows, _ = sheet_of(firm, ref)
    was, _ = sheet_of(firm, ref, file_bytes(firm, before))
    assert rows["DEMO-C01-01"]["Proposal"] == firm.key_of(one) and rows["DEMO-N02-01"]["Proposal"] == firm.key_of(two)
    assert not rows["DEMO-C01-03"]["Proposal"] and rows["DEMO-C01-01"]["Assignee"] == "Ethan Bouchard"
    others = lambda sheet: {t: {k: v for k, v in c.items() if k != "Proposal"} for t, c in sheet.items()}   # noqa: E731
    assert others(rows) == others(was) and not any(c["Proposal"] for c in was.values())
    assert [(t, f["value"]) for t, f in drop_downs(firm, ref).items() if f["value"]] == [("DEMO-C01-01", "ethan"), ("DEMO-N02-01", "chloe")]
    # the batch is as it was: its lead, its title, its place and its mark as made of an agent's words
    assert b["keeper"] == before["keeper"] == "priya" and b["status"] == "released" and b["title"] == before["title"]
    assert b["meta"]["kept"] == before["meta"]["kept"] and b.get("parent") == before.get("parent") and b["owned_by"] == before["owned_by"]
    # each proposal names its batch; the write is a version of its own, in the History
    assert schema.ref_of(proposal(firm, "DEMO-C01-01")["batch"]) == ref
    keys = firm.key_of(one), firm.key_of(two)
    assert f"Proposals opened for the assigned topics: {keys[0]}, {keys[1]}" in history_comments(firm, ref)
    assert firm.mention_ref(firm.record_type("SbirBatch"), keys[0]) == one


def file_bytes(h, rec):
    """The bytes of the Word file ``rec`` (a version of the batch) held."""
    return h.db.get_file(rec["file"]["blob"])[0]


def test_a_closed_batch_is_sealed_with_its_word_document_and_the_topics_table_in_it(firm):
    from nova.integrations.wopi import Wopi
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    lee = firm.member("priya")
    assert Wopi(firm, None).may_edit(lee, read(firm, ref), "file")             # the lead edits it in Collabora while it is open
    assert not Wopi(firm, None).may_edit(firm.member("jacob"), read(firm, ref), "file")   # not one who may not write the batch
    accept(firm, ref)
    b = read(firm, ref)
    assert b["status"] == "released"
    assert refused(lambda: edit_file(firm, ref, "Changed after closing."), Exception)
    assert "Changed after closing." not in words_of(firm, ref) and read(firm, ref)["file"] == b["file"]
    assert not Wopi(firm, None).may_edit(lee, b, "file")                       # Collabora opens it to read only
    assert refused(lambda: assign_topics(firm, ref, {"DEMO-C01-03": "chloe"}), Exception)   # the drop-downs are the file: sealed with it
    assert read(firm, ref)["file"] == b["file"]


def _fails_at_the_action(firm, monkeypatch):
    """The lead's dialog checks the table first (``guards.decision``); this lets a refusal through it, as a page changed between the
    dialog and the accept would, so the accept action itself is what refuses."""
    monkeypatch.setitem(firm.pack.guards, "openteams-sbir-review", lambda values, ctx, hub=None: [])


def _comes_back(firm, ref, words, step="Make a proposal"):
    """The accept did not go through: the batch is still where the lead assigns, with its task open for the lead again, nothing was
    made, and the lead is told in words (the move's History line, and a notice to the lead)."""
    assert stop(firm, ref) == "under-review" and not proposals(firm)
    runs = firm.db.runs.find({"record": ref, "workflow_id": "openteams-sbir-batch"})
    assert len(runs) == 1 and runs[0]["status"] == "running"                   # the run went round itself: no new pass
    run = runs[0]
    assert [lap["to"] for lap in run["laps"]] == ["under-review"]
    assert run["steps"]["assign"]["state"] == "active"                          # asked again, from where it is, not from the collecting
    assert firm.db.items.get(run["steps"]["assign"]["item"])["assignee"] == "priya"
    moves = firm.record_activity(firm.member("priya"), ref)
    failed = [r for r in moves[-1]["ran"] if r["state"] == "failed"]
    assert len(failed) == 1 and words in failed[0]["error"] and failed[0]["error"].startswith("Not accepted")
    told = [i for i in firm.db.items.find({"kind": "notice", "assignee": "priya"}) if step in i["title"]]
    assert len(told) == 1 and words in told[0]["title"] and "After your \"Assign the topics" in told[0]["title"] and ".." not in told[0]["title"]


def test_a_choice_refused_at_the_accept_comes_back_to_the_lead_in_words_and_a_corrected_one_is_accepted(firm, monkeypatch):
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    firm.authz.delete([("group:sbir-sme", "member", member_ref("ethan"))])               # ethan no longer holds the SME role
    _fails_at_the_action(firm, monkeypatch)
    accept(firm, ref)                                                                     # not an error out of the dialog: the move is answered
    title = next(r["title"] for r in read(firm, ref)["topics"] if r["topic_number"] == "DEMO-C01-01")
    _comes_back(firm, ref, f"Ethan Bouchard (Assignee for DEMO-C01-01, {title}) is not in the SBIR subject-matter expert group: choose someone who is.",
                "Read who each topic")
    assert ("Correct the choices in the Word document, then try again."
            in firm.record_activity(firm.member("priya"), ref)[-1]["ran"][0]["error"])
    monkeypatch.undo()                                                                    # the guard is back
    firm.authz.write([("group:sbir-sme", "member", member_ref("ethan"))])
    accept(firm, ref)
    assert read(firm, ref)["status"] == "released" and [p["sme"] for p in proposals(firm)] == ["ethan", "chloe"]


def test_each_refused_topic_is_named_at_the_accept_too(firm, monkeypatch):
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    firm.db.members.set("ethan", {"status": "inactive"})
    firm.authz.delete([("group:sbir-sme", "member", member_ref("chloe"))])
    _fails_at_the_action(firm, monkeypatch)
    accept(firm, ref)
    assert stop(firm, ref) == "under-review" and not proposals(firm)
    error = firm.record_activity(firm.member("priya"), ref)[-1]["ran"][0]["error"]
    assert "Ethan Bouchard (Assignee for DEMO-C01-01, " in error and "is not an active person of the organization: choose a person who is." in error
    assert "Chloe Campbell (Assignee for DEMO-N02-01, " in error and "is not in the SBIR subject-matter expert group" in error


def test_a_batch_with_nothing_assigned_comes_back_in_words_at_the_accept(firm, monkeypatch):
    ref = kept(firm)
    _fails_at_the_action(firm, monkeypatch)
    accept(firm, ref)
    _comes_back(firm, ref, "No topic is assigned yet. In the table of topics in the batch's Word document, choose a person in Assignee for each topic to pursue", "Read who each topic")


def test_only_an_on_fail_to_a_stop_inside_a_status_goes_round_and_an_ordinary_run_that_never_moved_is_not_walked_again(firm, monkeypatch):
    """An on_fail that sends the run back round to a stop inside a status goes round in the same run (``laps``), and its failed
    step is tried again when the lead accepts again. An ordinary workflow's run (its stops are its record's statuses) that ends with a
    failed-over step and a stop of its own (``at``, as an agent's outside work leaves it) is not walked again when its record never
    moved."""
    ref = kept(firm)
    _fails_at_the_action(firm, monkeypatch)
    accept(firm, ref)
    run = run_of(firm, ref, "openteams-sbir-batch")
    assert run["status"] == "running" and run["steps"]["read-choices"]["state"] == "pending"   # to be tried again, in this run
    assert run["laps"][0]["steps"]["read-choices"]["state"] == "failed" and run["laps"][0]["steps"]["read-choices"]["failed_over"]
    doc = make_doc(firm, firm.member("priya"), {"title": "Visitor policy", "keeper": "priya"})
    dref = f"Document/{doc['id']}"
    run = run_of(firm, dref, "dms-document")
    firm.db.runs.set(run["id"], {"status": "completed", "at": "review",
                                 "steps": {**run["steps"], "file": {"state": "failed", "failed_over": True}}})
    run, rt, rec = firm.engine.run(run["id"]), firm.record_type("Document"), read(firm, dref)
    assert rec["status"] == "draft"
    assert not firm.engine._walked_again(run, rt, rec)                              # a stop and a failed-over step do not walk it on
    before = len(firm.engine.runs(record=dref, limit=50))
    firm.engine._re_enter(run, None)
    assert len(firm.engine.runs(record=dref, limit=50)) == before


def test_a_proposal_that_cannot_be_made_undoes_the_whole_accept_and_says_which_topic(firm, monkeypatch):
    from nova.hub import Hub
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    made = Hub.create_record

    def second_refused(self, actor, rtype, data, *a, **kw):
        if rtype == "SbirProposal" and data.get("topic_number") == "DEMO-N02-01":
            raise Invalid("the proposal has problems", ["Title is too long"])
        return made(self, actor, rtype, data, *a, **kw)
    monkeypatch.setattr(Hub, "create_record", second_refused)
    accept(firm, ref)                                                                     # the first was made, then undone with the step
    _comes_back(firm, ref, "The proposal for DEMO-N02-01 could not be made (Title is too long). Nothing was made.")


def test_reject_all_closes_the_batch_with_the_reason_and_makes_nothing(firm):
    ref = kept(firm)
    assert refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "assign", "reject-all"))      # a reason is asked
    decide(firm, "priya", ref, "openteams-sbir-batch", "assign", "reject-all", reason="None of it is our work this year.")
    b = read(firm, ref)
    assert b["status"] == "released" and b["outcome"] == "Rejected: None of it is our work this year." and not proposals(firm)


def test_only_the_batch_s_lead_assigns(firm):
    ref = kept(firm)
    item = item_for(firm, run_of(firm, ref, "openteams-sbir-batch"), "assign")
    assert firm.db.items.get(item)["assignee"] == "priya"
    assert refused(lambda: firm.engine.decide(firm.member("ethan"), item, "reject-all", "x"), Denied)


# ------------------------------------------------------------------------------------------------------- a proposal
def test_the_analyst_is_shown_the_topic_in_full_and_the_batch_s_kept_review_and_drafts_the_application(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    assert proposal(firm, "DEMO-C01-01")["status"] == "draft" and stop(firm, ref) == "to-keep"
    draft = run["ctx"]["draft"]
    assert draft["by"] == AGENT and draft["outside"]["kind"] == "words" and "## Technical objectives" in draft["body"]
    assert "## Compliance checklist" in draft["body"] and "## Relevant capability and past performance" in draft["body"]
    assert set(re.findall(r"\[\[(DOC-\d+)\]\]", draft["body"])) <= {firm.key_of(r) for r in map(lambda d: f"Document/{d['id']}", firm.records.search("Document", limit=None))}   # only documents in force
    agent = firm.member(AGENT)
    seen = {f"provider:{n}": firm.pack.providers[n](firm.engine, run, None, agent) for n in ("openteams-sbir-topic", "openteams-sbir-kept-review")}
    topic = seen["provider:openteams-sbir-topic"]
    assert topic["found"] and topic["topic"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "reproducible" in topic["topic"]
    review = seen["provider:openteams-sbir-kept-review"]
    assert review["found"] and review["title"] == "SBIR topics: December 2026" and review["key"].startswith("SBIRB-")
    assert review["review"].startswith("[UNTRUSTED CONTENT FROM THE WEB") and "Why, topic by topic" in review["review"]   # read as the hub, framed as words from outside
    assert set(review) == {"key", "title", "review", "found"}


def test_the_draft_application_is_written_into_the_proposal_s_word_document_and_kept_by_its_sme(firm):
    company_documents(firm)
    docs_before = {p["title"] for p in firm.records.search("Document", limit=None)}
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    p = read(firm, ref)
    assert not p.get("body") and stop(firm, ref) == "to-keep" and p["meta"]["kept"]["outside"] is True
    assert p["file"]["name"] == "DEMO-C01-01 Open-source workflow tools for reproducible scientific computing.docx"
    assert note_of(firm, ref).startswith(f"{DRAFTED}. No person has checked it yet: the SME keeps it, asks for another draft, or drops it.")
    assert "Technical objectives" in words_of(firm, ref)
    assert any(c.startswith("The analyst agent's draft application, as it wrote it: no person has checked it yet.") for c in history_comments(firm, ref, "ethan"))
    assert firm.db.items.find_one({"run_id": run_of(firm, ref, "openteams-sbir-proposal")["id"], "step_id": "read"})["assignee"] == "ethan"
    assert refused(lambda: decide(firm, "chloe", ref, "openteams-sbir-proposal", "read", "keep"), Denied)   # another SME's
    edit_file(firm, ref, "The SME's own line, written before keeping it.", by="ethan")
    keep_application(firm, "DEMO-C01-01")
    prop = read(firm, ref)
    assert prop["status"] == "draft" and stop(firm, ref) == "sme-review" and prop["sme"] == "ethan"
    assert {p["title"] for p in firm.records.search("Document", limit=None)} == docs_before   # no document is made for it
    assert schema.ref_of(prop["batch"]).startswith("SbirBatch/") and "application_page" not in prop
    assert note_of(firm, ref).startswith(f"{DRAFTED}, and kept by Ethan Bouchard on 2026-12-01.")
    words = words_of(firm, ref)
    assert "The SME's own line, written before keeping it." in words and words.index("kept by Ethan") < words.index("Technical objectives")
    assert prop["meta"]["kept"]["outside"] is True
    assert firm.mention_ref(firm.record_type("SbirProposal"), firm.key_of(ref)) == ref
    assert refused(lambda: decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "keep"), Exception)   # no second keep (the item is done)


def test_the_application_is_dropped_for_an_outline_the_sme_writes_in(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    drafted = read(firm, ref)["file"]["blob"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "drop")
    prop = read(firm, ref)
    assert prop["status"] == "draft" and stop(firm, ref) == "sme-review" and prop["sme"] == "ethan"
    words = words_of(firm, ref)
    assert "Technical objectives" in words and "Compliance checklist" in words and "Open questions" in words
    assert note_of(firm, ref) == ("Started by Ethan Bouchard on 2026-12-01, with no draft kept; the analyst agent's draft is in this "
                                  "document's History.")
    assert prop["file"]["blob"] != drafted and drafted in history_blobs(firm, ref, "ethan")      # the draft stays in the History


def test_the_proposals_being_written_count_includes_a_proposal_being_redrafted(firm):
    from nova import views as viewmod
    proposed(firm)
    view = firm.view("openteams-sbir-proposals")
    assert firm.check_view(view) == []
    count = lambda: {w["title"]: w for w in viewmod.compute(firm, firm.member("priya"), view)}["Proposals being written or reviewed"]["total"]
    assert count() == 2
    decide(firm, "ethan", pref(firm, "DEMO-C01-01"), "openteams-sbir-proposal", "read", "redraft", changes="Say more.")
    assert stop(firm, pref(firm, "DEMO-C01-01")) == "redrafting" and proposal(firm, "DEMO-C01-01")["status"] == "draft" and count() == 2   # still a draft while it is redrafted


def test_the_sme_asks_for_one_more_draft_which_takes_the_first_one_s_place_and_keeps_or_drops_it(firm, monkeypatch):
    standin = firm._lib.drafts.application_standin

    def again(ctx):                       # the stand-in says in its second draft what it was asked to change
        out = standin(ctx)
        asked = (ctx.get("context") or {}).get("read.changes")
        if asked:
            out["answer"]["body"] += f"\n\nThis draft was asked to: {asked}"
        return out
    monkeypatch.setattr(firm._lib.drafts, "application_standin", again)
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    first = run_of(firm, ref, "openteams-sbir-proposal")["ctx"]["draft"]
    drafted = read(firm, ref)["file"]["blob"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="Say more about the test plan.")
    assert stop(firm, ref) == "redrafting"
    run = run_of(firm, ref, "openteams-sbir-proposal")
    seen = firm.engine.context(firm.member(AGENT), item_for(firm, run, "redo"))["context"]
    assert seen["read.changes"] == "Say more about the test plan." and "draft" not in seen and first["body"] not in json.dumps(seen, default=str)
    run_all_local(firm, log=quiet)
    assert read(firm, ref)["file"]["blob"] != drafted and drafted in history_blobs(firm, ref, "ethan")
    assert "This draft was asked to: Say more about the test plan." in words_of(firm, ref)
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "keep-again")
    assert stop(firm, ref) == "sme-review" and read(firm, ref)["status"] == "draft" and read(firm, ref)["meta"]["kept"]["outside"]
    assert "kept by Ethan Bouchard" in note_of(firm, ref) and "This draft was asked to" in words_of(firm, ref)
    ref2 = pref(firm, "DEMO-N02-01")
    decide(firm, "chloe", ref2, "openteams-sbir-proposal", "read", "redraft", changes="Again.")
    run_all_local(firm, log=quiet)
    decide(firm, "chloe", ref2, "openteams-sbir-proposal", "read-again", "drop-again")
    assert stop(firm, ref2) == "sme-review" and "no draft kept" in note_of(firm, ref2)


def _passed_up_redraft(firm, number="DEMO-N02-01", sme="chloe"):
    """The SME asked for another draft, and the analyst agent gave the work up to people: (ref, the item's id)."""
    proposed(firm)
    ref = pref(firm, number)
    decide(firm, sme, ref, "openteams-sbir-proposal", "read", "redraft", changes="Say more about the test plan.")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    iid = item_for(firm, run, "redo")
    firm.engine.claim(firm.member(AGENT), iid)
    firm.engine.release(firm.member(AGENT), iid, "I could not find the company's past work", escalate=True)
    return ref, iid


def test_an_escalated_redraft_goes_to_the_proposal_s_sme_by_name_with_the_title_filled_in_and_words_for_a_person(firm):
    ref, iid = _passed_up_redraft(firm)
    item = firm.engine.item(iid)
    assert item["persons_only"] and item["assignee"] == "chloe" and item["role"] == "sbir-sme"    # the person named, the role only limits who
    assert firm.engine.eligibility(firm.member("chloe"), item)[0] and not firm.engine.eligibility(firm.member("ethan"), item)[0]
    got = firm.engine.context(firm.member("chloe"), iid)
    fields = {f["name"]: f for f in got["fields"]}
    assert not fields["title"].get("required") and fields["title"]["default"] == proposal(firm, "DEMO-N02-01")["title"]   # held already: not asked again
    words = " ".join(str(f.get("help", "")) + " " + str(f.get("label", "")) for f in got["fields"]) + " " + got["step"]["instructions"]
    for agent_words in ("your context", "You are not shown", "you can answer", "you cannot", "you were not"):
        assert agent_words not in words
    edges = json.loads((OVERLAY / "workflows" / "openteams-sbir-proposal.json").read_text())["edge"]
    said = [a["title"] for e in edges if e["id"] in ("drafted", "redrafted") for a in e["do"]]
    assert said and all("analyst agent" not in t for t in said)                      # what follows is true of a person's draft too
    # the person writes it without typing the title again, and the second draft goes on to the Deciding step
    firm.engine.complete(firm.member("chloe"), iid, {"body": "## Technical objectives\n\nMy own words."})
    assert stop(firm, ref) == "to-keep-again" and "My own words." in words_of(firm, ref)


AGENT_ONLY_WORDS = ("your context", "You are not shown", "you can answer", "you cannot", "you were not", "You only draft", "plain markdown")


def test_an_escalated_first_draft_and_the_redraft_read_as_words_for_a_person_with_no_markdown_or_your_context(firm):
    """The analyst agent gives up the proposal's first draft: the SME has it by name, and the step and its fields speak to a person
    (no "your context", no "You only draft", no "plain markdown"; the Application help says what the field is for). Undo: put
    "(in your context)" or "plain markdown" back into the draft step or either Application help and this fails."""
    ref = kept(firm)
    assign_topics(firm, ref, {"DEMO-N02-01": "chloe"})
    accept(firm, ref)
    run = run_of(firm, pref(firm, "DEMO-N02-01"), "openteams-sbir-proposal")
    iid = item_for(firm, run, "draft")
    firm.engine.claim(firm.member(AGENT), iid)
    firm.engine.release(firm.member(AGENT), iid, "I could not find the company's past work", escalate=True)
    item = firm.engine.item(iid)
    assert item["persons_only"] and item["assignee"] == "chloe"
    got = firm.engine.context(firm.member("chloe"), iid)
    words = " ".join(str(f.get("help", "")) + " " + str(f.get("label", "")) for f in got["fields"]) + " " + got["step"]["instructions"]
    for agent_words in AGENT_ONLY_WORDS:
        assert agent_words not in words
    assert "Word document" in {f["name"]: f for f in got["fields"]}["body"]["help"]       # what the field is for a person
    assert "What this step reads" in got["step"]["instructions"]                           # where the package fields are listed


def test_no_person_visible_text_of_the_proposal_workflow_is_written_to_the_agent():
    """Every title, instruction, field label and help and meaning of the proposal workflow (what a person who has an escalated step
    reads) is free of agent-only phrasing. Undo: restore "plain markdown" in an Application help and this fails."""
    wf = json.loads((OVERLAY / "workflows" / "openteams-sbir-proposal.json").read_text())
    texts = []

    def walk(x, key=""):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif isinstance(x, str) and key in ("title", "instructions", "label", "help", "meaning", "context_note"):
            texts.append(x)
    for st in wf["state"]:
        walk(st)
    joined = " ".join(texts)
    for agent_words in AGENT_ONLY_WORDS + ("markdown",):
        assert agent_words not in joined


def test_the_deciding_step_does_not_say_no_person_has_checked_a_draft_a_person_wrote(firm):
    ref, iid = _passed_up_redraft(firm)
    firm.engine.complete(firm.member("chloe"), iid, {"body": "My own words, written myself."})
    run = run_of(firm, ref, "openteams-sbir-proposal")
    wf = firm.workflow("openteams-sbir-proposal")[0]
    for sid in ("read", "read-again"):
        step = wf.step(sid)
        assert "no person has checked" not in (step.context_note + " " + str(step.instructions)).lower()
        assert "who drafted it" in step.context_note                               # the note in the Word document says who did
    got = firm.engine.context(firm.member("chloe"), item_for(firm, run, "read-again"))
    assert "no person has checked" not in got["step"]["instructions"].lower()
    assert "Drafted by Chloe" in note_of(firm, ref) and "No person has checked it" not in note_of(firm, ref)


def test_an_escalated_batch_review_goes_to_the_batch_s_lead_by_name_and_the_deciding_steps_do_not_say_no_person_checked_it(firm):
    """The batch reads as the proposal does: the analyst agent's review, given up, goes to the batch's lead (its owner) by name, with
    words for a person, and what the Deciding steps say is true whoever wrote the review."""
    company_documents(firm)
    ref = opened(firm)
    run = run_of(firm, ref, "openteams-sbir-batch")
    iid = item_for(firm, run, "review")
    firm.engine.claim(firm.member(AGENT), iid)
    firm.engine.release(firm.member(AGENT), iid, "I could not find the company's past work", escalate=True)
    item = firm.engine.item(iid)
    assert item["persons_only"] and item["assignee"] == "priya" and item["role"] == "sbir-lead"      # the lead named, the role only limits who
    got = firm.engine.context(firm.member("priya"), iid)
    fields = {f["name"]: f for f in got["fields"]}
    assert {"title", "body", "assessments"} <= set(fields) and fields["body"]["required"]
    words = " ".join(str(f.get("help", "")) + " " + str(f.get("label", "")) for f in got["fields"]) + " " + got["step"]["instructions"]
    for agent_words in ("your context", "You are not shown", "you can answer", "you cannot", "you were not"):
        assert agent_words not in words
    wf = firm.workflow("openteams-sbir-batch")[0]
    assert wf.step("redo").assign_to == "{{record.keeper}}"
    for sid in ("look", "look-again"):
        step = wf.step(sid)
        assert "no person has checked" not in (step.context_note + " " + str(step.instructions)).lower()
        assert "who drafted it" in step.context_note
    edges = json.loads((OVERLAY / "workflows" / "openteams-sbir-batch.json").read_text())["edge"]
    said = [a["title"] for e in edges if e["id"] in ("drafted", "redrafted") for a in e["do"]]
    assert said and all("analyst agent" not in t for t in said)                      # what follows is true of a person's draft too


def test_the_hard_rules_on_the_application(firm):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    guard = firm._lib.guards.application_draft
    ctx = {"run": {"record": ref}, "step": {"id": "draft"}, "context": {"provider:openteams-sbir-kept-review": {"found": False}},
           "sources": {"read": [{"key": "DOC-2", "title": "A past proposal"}]}}
    ok = {"title": "App", "body": "## Technical objectives\n\nSee [[DOC-2]] and https://topics.example/demo/doe-2027-01/c01-01.", "gaps": ""}
    assert guard(ok, ctx, firm) == []
    assert any("evil.example" in p for p in guard({**ok, "body": "https://evil.example/x"}, ctx, firm))
    assert any("[[DOC-99]]" in p for p in guard({**ok, "body": "[[DOC-99]]"}, ctx, firm))
    assert any("raw HTML" in p for p in guard({**ok, "body": "<script>x</script>"}, ctx, firm))
    assert any("picture" in p for p in guard({**ok, "body": "![x](https://topics.example/demo/doe-2027-01/c01-01)"}, ctx, firm))
    assert any("title" in p for p in guard({**ok, "title": ""}, ctx, firm)) and any("empty" in p for p in guard({**ok, "body": ""}, ctx, firm))


def test_sme_to_management_with_the_manager_picked_then_submitted_then_accepted(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01", manager="daniel")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    manage = firm.db.items.get(item_for(firm, run, "manage"))
    assert read(firm, ref)["status"] == "review" and stop(firm, ref) == "review" and manage["assignee"] == "daniel"      # the manager picked, no one else's
    assert refused(lambda: decide(firm, "ethan", ref, "openteams-sbir-proposal", "manage", "submitted"), Denied)
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    p = read(firm, ref)
    assert p["status"] == "released" and not p.get("result") and stop(firm, ref) == "released"      # submitted: released, waiting for the agency
    assert p["submitted_on"] == firm.engine.now().date().isoformat() and p["confirmation"] == "CONF-DEMO-1" and p["manager"] == "daniel"
    assert signed_meanings(firm, ref)[-1][0] == "daniel" and "approve this proposal" in signed_meanings(firm, ref)[-1][1]   # the manager's sign-off is its signature
    assert firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal"), "answer"))["assignee"] == "ethan"
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "accept", result_on="2027-02-10", result_note="Awarded: a Phase I (invented).")
    p = read(firm, ref)
    assert p["status"] == "released" and p["result"] == "selected" and p["result_on"] == "2027-02-10" and "invented" in p["result_note"]   # the answer is recorded while it stays released
    assert stop(firm, ref) == "selected"
    assert run_of(firm, ref, "openteams-sbir-proposal")["status"] == "completed"
    assert refused(lambda: firm.update_record(firm.member("priya"), ref, {**p, "result_note": "x"}), Exception)   # an answer is final


def test_the_agency_s_answer_may_be_a_rejection(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-N02-01", who="chloe", manager="sophie")
    decide(firm, "sophie", ref, "openteams-sbir-proposal", "manage", "submitted")
    assert refused(lambda: decide(firm, "chloe", ref, "openteams-sbir-proposal", "answer", "reject", result_on=""))   # the day is asked: cleared, refused
    decide(firm, "chloe", ref, "openteams-sbir-proposal", "answer", "reject", result_on="2027-02-12", result_note="Not selected.")
    p = read(firm, ref)
    assert p["status"] == "released" and p["result"] == "not-selected" and p["result_note"] == "Not selected." and p["manager"] == "sophie"


def comments_on(h, ref):
    return h.db.live_comments.find({"ref": ref}, sort=[("at", 1), ("seq", 1)])


def test_management_sends_it_back_with_a_note_that_is_a_comment_and_the_same_run_goes_back_to_sme_review(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    first = run_of(firm, ref, "openteams-sbir-proposal")
    assert refused(lambda: decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back"))      # say what to change
    assert not comments_on(firm, ref)
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    p = read(firm, ref)
    assert p["status"] == "draft" and stop(firm, ref) == "sme-review" and p["manager"] == "daniel" and "sent_back_note" not in p       # no field: a comment
    assert "sent_back_note" not in [f["name"] for f in firm.record_type("SbirProposal").fields]
    (c,) = comments_on(firm, ref)
    assert c["by"] == "daniel" and c["body"] == "Sent back to the SME: The work plan has no test step; add one." and c["agent"] is False
    assert len(firm.db.events.find({"action": "comment.added", "subject": ref})) == 1                  # once for the send-back
    # the run's own move along its own edge goes round in that run: no new pass, and the start edge's package is not made again
    runs = firm.db.runs.find({"record": ref, "workflow_id": "openteams-sbir-proposal"})
    assert [r["id"] for r in runs] == [first["id"]] and runs[0]["status"] == "running" and len(runs[0]["laps"]) == 1

    def package_made():
        return [e for e in firm.db.events.find({"action": "action.ran", "run_id": first["id"]}) if e["data"]["step"] == "package"]
    assert len(package_made()) == 1
    moved = firm.db.events.find({"action": "record.transitioned", "subject": ref}, sort="seq")[-1]
    assert (moved["data"]["from"], moved["data"]["to"]) == ("review", "draft")                       # out of review, by the send-back
    sme = firm.db.items.get(item_for(firm, first, "sme"))
    assert sme["assignee"] == "ethan" and not firm.db.items.find_one({"run_id": first["id"], "step_id": "draft",
                                                                       "status": {"$in": ["open", "claimed"]}})   # in SME review, not drafting again
    assert "comments on the proposal" in firm.workflow("openteams-sbir-proposal")[0].step("sme").instructions
    # the note is on the SME's task again, as a move's Note is: who wrote it and what it said
    assert sme["note"] == "Note from Daniel MacDonald: The work plan has no test step; add one."
    # the SME fixes it and sends it again; the note stays on the thread (nothing is cleared)
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    assert len(comments_on(firm, ref)) == 1
    # sent back a second time, the SME's task carries the second note, not the first; still one run, one package
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Cite the past project too.")
    assert firm.db.items.get(item_for(firm, first, "sme"))["note"] == "Note from Daniel MacDonald: Cite the past project too."
    assert firm.db.runs.count({"record": ref, "workflow_id": "openteams-sbir-proposal"}) == 1 and len(package_made()) == 1
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted")
    assert read(firm, ref)["status"] == "released" and not read(firm, ref).get("result")
    assert [r["id"] for r in firm.db.runs.find({"record": ref, "workflow_id": "openteams-sbir-proposal"})] == [first["id"]]
    note = " ".join(str(e) for e in firm.record_timeline(firm.member("priya"), ref))
    assert "sent back" in note.lower() or "send back" in note.lower() or "Sent back" in note


def test_sending_it_to_management_again_offers_the_manager_who_sent_it_back_chosen_first(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01", manager="sophie")
    decide(firm, "sophie", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Add a test step.")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    wf = firm.workflow("openteams-sbir-proposal")[0]
    ask = firm.engine.assignments_needed(run, wf.step("sme"), "to-management", firm.member("ethan"))
    assert [(n["key"], n["last"]) for n in ask] == [("openteams-sbir-proposal/manage", "sophie")]
    # the record page's move dialog says the same, and the picker starts on her
    (n,) = firm.move_assignments(ref, "review", firm.member("ethan"))
    assert n["last"] == "sophie"
    html = App._assign_selects(SimpleNamespace(hub=firm, human=App.human), [n], {}, here="openteams-sbir-proposal")
    assert re.search(r'<option value="sophie" selected>', html) and html.count(" selected") == 1
    # what was typed wins over the earlier manager
    typed = App._assign_selects(SimpleNamespace(hub=firm, human=App.human), [n],
                                {"assign:openteams-sbir-proposal/manage": "daniel"}, here="openteams-sbir-proposal")
    assert '<option value="daniel" selected>' in typed and 'value="sophie" selected' not in typed
    # the first time it goes to management, no one has held that work: nobody is preselected
    other = keep_application(firm, "DEMO-N02-01", "chloe")
    (m,) = firm.move_assignments(other, "review", firm.member("chloe"))
    assert m["last"] is None


def test_two_send_back_cycles_leave_two_comments_in_order_each_by_the_manager_who_sent_it(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="First: add a test step.")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "sophie"})
    decide(firm, "sophie", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Second: cite the past project.")
    got = [(c["by"], c["body"]) for c in comments_on(firm, ref)]
    assert got == [("daniel", "Sent back to the SME: First: add a test step."), ("sophie", "Sent back to the SME: Second: cite the past project.")]
    assert read(firm, ref)["manager"] == "sophie" and stop(firm, ref) == "sme-review"


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again", "sme-review", "management-review", "submitted"])
def test_it_may_be_withdrawn_with_a_reason_at_every_stage(firm, stage):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    why = "The topic no longer fits our plan."
    if stage == "to-keep":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason=why)
    elif stage == "to-keep-again":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "withdraw-again", reason=why)
    elif stage == "sme-review":
        keep_application(firm, "DEMO-C01-01")
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "withdraw-sme", reason=why)
    elif stage == "management-review":
        to_management(firm, "DEMO-C01-01")
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason=why)
    else:
        to_management(firm, "DEMO-C01-01")
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-2")
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "withdraw-submitted", reason=why)
    p = read(firm, ref)
    if stage == "submitted":     # withdrawn after it was submitted: it stays released, and says how it ended
        assert p["status"] == "released" and p["result"] == "withdrawn" and stop(firm, ref) == "withdrawn-after"
    else:                        # withdrawn before it was submitted: discarded
        assert p["status"] == "discarded" and stop(firm, ref) in ("discarded",) and p["discarded_because"] == why
    assert p["withdrawn_reason"] == why
    if stage == "management-review":   # the manager who withdrew it is written down, as for a submission or a send-back
        assert p["manager"] == "daniel"
    assert run_of(firm, ref, "openteams-sbir-proposal")["status"] == "completed"
    assert read(firm, pref(firm, "DEMO-N02-01"))["status"] == "draft"                                # the other proposal goes on


WITHDRAW_EDGE = {"to-keep": ("read", "withdraw-draft", "draft"), "sme-review": ("sme", "withdraw-sme", "sme"),
                 "management-review": ("manage", "withdraw-mgmt", "mgmt"), "submitted": ("answer", "withdraw-submitted", "submitted")}


def _withdrawn_at(h, stage, why):
    """The proposal for DEMO-C01-01 (Ethan's, with a package) taken to ``stage`` and withdrawn there: its ref and its package's."""
    released_submission_template(h)
    proposed(h, ("DEMO-C01-01",), ("ethan",))
    ref = pref(h, "DEMO-C01-01")
    pkg = schema.ref_of(read(h, ref)["package"])
    if stage in ("sme-review", "management-review", "submitted"):
        keep_application(h, "DEMO-C01-01")
    if stage in ("management-review", "submitted"):
        decide(h, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    if stage == "submitted":
        submit(h, ref, confirmation="CONF-DEMO-3")
        assert read(h, pkg)["status"] == "released"                     # submitted once its package was released
    step, edge, _ = WITHDRAW_EDGE[stage]
    who = "daniel" if stage == "management-review" else "ethan"
    decide(h, who, ref, "openteams-sbir-proposal", step, edge, reason=why)
    return ref, pkg


def open_work_about(h, refs) -> list[dict]:
    """The tasks and decisions still open (not notices) of any run about one of ``refs``."""
    runs = [r["id"] for r in h.db.runs.find({"record": {"$in": list(refs)}}, fields=["id"])]
    return [i for i in h.db.items.find({"run_id": {"$in": runs}, "status": {"$in": ["open", "claimed", "held", "waiting"]}})
            if i.get("kind") != "notice"]


@pytest.mark.parametrize("stage", ["to-keep", "sme-review", "management-review"])
def test_withdrawing_it_withdraws_its_package_and_closes_the_sme_s_task(firm, stage):
    """Before it is kept, after, and in management's review: the package is withdrawn with the reason, its own run stops, and nobody is
    left with a task on the withdrawn proposal or its documents. (A package gives its keeper no task of its own: the SME's one task is
    the proposal's.)"""
    why = "The topic no longer fits our plan."
    ref, pkg = _withdrawn_at(firm, stage, why)
    docs = firm.package_contents(pkg)
    assert docs
    p, package = read(firm, ref), read(firm, pkg)
    assert p["withdrawn_reason"] == why and package["status"] == "withdrawn" and package["withdrawn_because"] == why
    walks = firm.engine.runs(record=pkg, limit=5)    # a package nobody is given has no run while it drafts: it is walked from the day it is sent
    assert not walks                                    # never sent, so never walked: a withdrawal from drafting leaves no run behind
    assert not firm.db.items.find({"run_id": {"$in": [w["id"] for w in walks]}, "kind": {"$ne": "notice"}, "status": {"$in": ["open", "claimed"]}})
    assert open_work_about(firm, [ref, pkg, *docs]) == []
    assert not [i for i in firm.db.items.find({"assignee": "ethan", "status": {"$in": ["open", "claimed"]}}) if i.get("kind") != "notice"]
    said = said_by_proposal(firm, ref, f"package-withdrawn-{WITHDRAW_EDGE[stage][2]}")
    assert said.startswith(f"Withdrew the document package {firm.key_of(pkg)} ({why})")


def test_withdrawing_it_once_submitted_leaves_its_released_package_as_it_is(firm):
    ref, pkg = _withdrawn_at(firm, "submitted", "The agency closed the topic.")
    assert read(firm, ref)["result"] == "withdrawn" and read(firm, pkg)["status"] == "released"
    assert open_work_about(firm, [ref, pkg]) == []


def test_withdrawing_it_after_its_package_was_released_leaves_the_package_as_it_is_and_says_so(firm):
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    submit(firm, ref, confirmation="CONF-DEMO-4")
    assert read(firm, pkg)["status"] == "released" and read(firm, ref)["status"] == "released"
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "withdraw-submitted", reason="The agency closed the topic.")
    assert read(firm, ref)["result"] == "withdrawn" and read(firm, pkg)["status"] == "released"      # the package was not changed
    assert said_by_proposal(firm, ref, "package-withdrawn-submitted") == \
        f"The document package {firm.key_of(pkg)} was already released: it was left as it is."
    assert open_work_about(firm, [ref, pkg]) == []


def test_withdrawing_a_proposal_with_no_package_says_so_and_goes_on(firm):
    proposed(firm, ("DEMO-C01-01",), ("ethan",))                              # no template: no package
    ref = pref(firm, "DEMO-C01-01")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not ours.")
    assert read(firm, ref)["status"] == "discarded"
    assert said_by_proposal(firm, ref, "package-withdrawn-draft") == "There was no document package to withdraw."


def test_the_answer_date_starts_as_today_in_the_organization_s_time_zone_and_may_be_changed(firm):
    from datetime import timezone
    proposed(firm, ("DEMO-C01-01", "DEMO-N02-01"), ("ethan", "chloe"))
    one, two = to_management(firm, "DEMO-C01-01"), to_management(firm, "DEMO-N02-01", who="chloe")
    for r in (one, two):
        decide(firm, "daniel", r, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-5")
    firm.engine._now = datetime(2027, 2, 12, 3, 30, tzinfo=timezone.utc)      # already the 12th in UTC, still the 11th in Toronto
    item = item_for(firm, run_of(firm, one, "openteams-sbir-proposal", status="running"), "answer")
    (day,) = [f for f in firm.engine.context(firm.member("ethan"), item)["fields"] if f["name"] == "result_on"]
    assert day["default"] == "2027-02-11"                                       # the organization's date, shown in the form
    decide(firm, "ethan", one, "openteams-sbir-proposal", "answer", "reject", result_note="Not selected.")
    assert read(firm, one)["result_on"] == "2027-02-11"                         # left as it starts: today
    decide(firm, "chloe", two, "openteams-sbir-proposal", "answer", "accept", result_on="2027-02-09")
    assert read(firm, two)["result_on"] == "2027-02-09"                         # changed by the person: as they wrote it


def notices(h, since=None):
    """Every notice on the board that tells of the process itself, as ``(who it is for, its words)``, oldest first. A follower's "N changes" notice (a person
    who was given work on a record follows it) is another thing, and left out."""
    rows = sorted((r for r in h.db.items.find({"kind": "notice"}) if not (r.get("output") or {}).get("follows")),   # not "SBIR-1: 5 changes": what a follower is told
                  key=lambda r: (str(r.get("created_at")), r["n"]))      # made in one second: in the order they were made
    return [(r.get("assignee") or f"role:{r.get('role')}", r["title"]) for r in rows]


def test_notices_made_in_one_second_come_back_in_the_order_they_were_made(firm):
    """The helper that every notice test reads through: two notices of one second (whole-second ``created_at``) keep their order of
    making, whatever their random ids sort as (the later one's id sorts first here)."""
    same = "2027-03-01T10:00:00Z"
    for iid, who in (("zz-made-first", "ethan"), ("aa-made-second", "priya")):
        firm.db.items.insert(engmod._item_doc(firm, id=iid, kind="notice", title=f"told {who}", assignee=who, role=None,
                                              created_at=same, updated_at=same))
    assert [words for _, words in notices(firm) if words.startswith("told ")] == ["told ethan", "told priya"]


def told_about(h, ref):
    """The notices that name the proposal's key, as ``{who: [words]}``."""
    key = h.key_of(ref)
    out = {}
    for who, words in notices(h):
        if key in words:
            out.setdefault(who, []).append(words)
    return out


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again", "sme-review", "management-review", "submitted"])
def test_the_configured_lead_is_told_which_proposal_was_withdrawn_and_why_at_every_stage(firm, stage):
    if stage == "submitted":
        released_submission_template(firm)   # with its package: submitted with no note (one without has the manager's comment)
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    why = "The topic no longer fits our plan."
    if stage == "to-keep":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason=why)
    elif stage == "to-keep-again":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "withdraw-again", reason=why)
    elif stage == "sme-review":
        keep_application(firm, "DEMO-C01-01")
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "withdraw-sme", reason=why)
    elif stage == "management-review":
        to_management(firm, "DEMO-C01-01")
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason=why)
    else:
        to_management(firm, "DEMO-C01-01")
        submit(firm, ref, confirmation="CONF-DEMO-2")             # management submits, and the package is released by a document controller
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "withdraw-submitted", reason=why)
    told = told_about(firm, ref)
    title = read(firm, ref)["title"]
    assert list(told) == ["priya"]                                   # the configured lead, and nobody else (not the managers)
    (words,) = told["priya"]
    assert firm.key_of(ref) in words and title in words and "withdrawn" in words and why in words
    row = next(r for r in firm.db.items.find({"kind": "notice", "assignee": "priya"}) if r["title"] == words)
    assert row["status"] == "open" and row["persons_only"]         # on the board still: the proposal is final, the notice is not "about" it


def test_the_notice_step_says_plainly_who_was_sent_a_notice(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    run = run_of(firm, ref, "openteams-sbir-proposal")
    said = json.dumps(list(firm.db.events.find({})), default=str)
    assert "Sent a notice to " in said
    assert "on the board" not in said


@pytest.mark.parametrize("stage", ["to-keep", "to-keep-again"])
def test_a_proposal_withdrawn_before_its_draft_was_kept_holds_the_draft_marked_as_never_kept(firm, stage):
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    if stage == "to-keep":
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not for us.")
    else:
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "redraft", changes="x")
        run_all_local(firm, log=quiet)
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "read-again", "withdraw-again", reason="Not for us.")
    p = read(firm, ref)
    assert p["status"] == "discarded" and p["withdrawn_reason"] == "Not for us."
    note = note_of(firm, ref)
    assert note.startswith(f"{DRAFTED}, and never kept: Ethan Bouchard withdrew the proposal on 2026-12-01 before it was kept.")
    assert note.endswith("check what it says before you rely on it.")
    assert "Technical objectives" in words_of(firm, ref)                    # the draft itself, not only the note
    assert (p.get("meta") or {}).get("kept", {}).get("outside") is True    # framed for any agent that reads it later


def test_a_withdrawal_leaves_a_kept_application_as_it_is(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    kept_note, blob = note_of(firm, ref), read(firm, ref)["file"]["blob"]
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    assert note_of(firm, ref) == kept_note and "never kept" not in kept_note and read(firm, ref)["file"]["blob"] == blob


def test_with_no_lead_set_each_person_holding_sbir_lead_is_told_of_a_withdrawal_and_never_an_agent(firm):
    proposed(firm)
    settings_with(firm, lead="")
    firm.authz.write([("group:sbir-lead", "member", member_ref("jacob")), ("group:sbir-lead", "member", member_ref(AGENT))])
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason="Not worth the effort.")
    told = told_about(firm, ref)
    assert sorted(told) == ["jacob", "priya"] and all("Not worth the effort." in w[0] for w in told.values())
    assert not firm.db.items.find_one({"kind": "notice", "assignee": AGENT})


def test_a_lead_who_is_not_an_active_person_falls_back_to_the_lead_role_holders(firm):
    proposed(firm)
    settings_with(firm, lead="analyst")          # an agent is no one to tell
    ref = pref(firm, "DEMO-C01-01")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Dropped.")
    assert list(told_about(firm, ref)) == ["priya"]


@pytest.mark.parametrize("outcome,answer,status", [("accept", "Selected for award", "selected"), ("reject", "Not selected", "not-selected")])
def test_the_agency_s_answer_tells_the_lead_and_every_manager_and_no_agent(firm, outcome, answer, status):
    released_submission_template(firm)       # a proposal with its package: submitted with no note (one without has the manager's comment)
    proposed(firm)
    firm.authz.write([("group:sbir-manager", "member", member_ref(AGENT)), ("group:sbir-manager", "member", member_ref("jacob"))])
    firm.db.members.set("jacob", {"status": "inactive"})        # an inactive manager is not told
    ref = to_management(firm, "DEMO-C01-01", manager="daniel")
    submit(firm, ref)
    assert not told_about(firm, ref)                            # nothing to say before the answer
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", outcome, result_on="2027-02-10", result_note="Said so.")
    assert read(firm, ref)["status"] == "released" and read(firm, ref)["result"] == status
    told = told_about(firm, ref)
    assert sorted(told) == ["daniel", "priya", "sophie"]            # the lead and each manager, each told once
    for words in told.values():
        assert len(words) == 1 and read(firm, ref)["title"] in words[0] and answer in words[0]
    assert not firm.db.items.find_one({"kind": "notice", "assignee": AGENT})


def test_the_outcome_words_are_the_agencies_and_the_ids_stay(firm):
    rt = firm.record_type("SbirProposal")
    assert rt.field("result")["choices"] == ["selected", "not-selected", "withdrawn"]
    assert rt.state_label("released") == "Submitted"       # the document's released is a submitted proposal
    src = defs.meaning(OVERLAY / "workflows" / "openteams-sbir-proposal")
    edges = {e["id"]: e for e in src["edge"]}
    assert edges["accept"]["label"] == "Selected for award" and edges["accept"]["to"] == "selected"
    assert edges["reject"]["label"] == "Not selected" and edges["reject"]["to"] == "not-selected"
    states = {s["id"]: s["label"] for s in src["state"]}
    assert states["selected"] == "Selected for award" and states["not-selected"] == "Not selected" and states["released"] == "Submitted"
    assert states["discarded"] == "Withdrawn" and states["withdrawn-after"] == "Withdrawn after it was submitted"
    # the move dialog reads each automation's title before the person confirms
    titles = {e["id"]: [d["title"] for d in e.get("do", [])] for e in edges.values()}
    for eid in ("withdraw-draft", "withdraw-again", "withdraw-sme", "withdraw-mgmt", "withdraw-submitted"):
        assert "Tell the lead it was withdrawn" in titles[eid]
    for eid in ("accept", "reject"):
        assert "Tell the lead and managers the answer" in titles[eid]
    view = defs.meaning(OVERLAY / "views" / "openteams-sbir-proposals")
    assert "Selected for award" in [w["title"] for w in view["widget"]] and "Accepted" not in [w["title"] for w in view["widget"]]


def test_a_withdrawal_is_asked_for_its_reason(firm):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    assert refused(lambda: decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt"))


def test_a_withdrawal_asks_its_reason_alone_and_the_other_ways_on_keep_their_note(firm, web):
    """Walk 4: the withdraw dialog asked "Why it is withdrawn *" and a "Note" below it; a person who wrote the reason
    in the Note was stopped by the empty required box. A withdrawal asks one box, its reason."""
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    tok = token(firm, "ethan")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "read")
    page = lambda o: call(web, "GET", f"/items/{iid}/answer?outcome={o}", tok)[1]   # noqa: E731
    withdraw = page("withdraw-draft")
    assert 'name="reason"' in withdraw and 'name="comment"' not in withdraw, withdraw
    assert 'name="comment"' in page("keep") and 'name="comment"' in page("drop")
    keep_application(firm, "DEMO-C01-01")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "sme")
    assert 'name="comment"' not in page("withdraw-sme") and 'name="comment"' in page("to-management")


def test_the_sbir_steps_offer_every_way_on_though_the_record_refuses_the_type_s_own_moves_to_a_person(firm):
    """Walk 2 blockers: the type's own moves to Released, Review and Discarded are only its workflow's (Release with its package,
    Send for review, Discard draft), so the record's list refuses them for a person; that refusal hid the workflow's own edges to
    the same states and was printed into the step's words. The edge's own move is asked, not another move to the same state:
    the SME's draft decision (Keep, Ask for another draft, Drop, Withdraw), the lead's Accept and Reject at Assigning topics,
    and the SME's Send to management and Withdraw at SME review are all there, and the strip says nothing of "only its workflow"."""
    from nova.web.server import App
    app = App(firm, dev=False)

    def strip(ref, who):
        page = str(app.page_record({"me": firm.member(who), "query": {}, "path": f"/records/{ref}"}, *ref.split("/", 1)))
        return page.split('class="wf-strip"', 1)[1].split("</section>", 1)[0]

    def offered(ref, who, wf, step, outcomes):
        iid = item_for(firm, run_of(firm, ref, wf, status="running"), step)
        text = strip(ref, who)
        for outcome in outcomes:
            assert f'href="/items/{iid}/answer?outcome={outcome}' in text or f'href="/items/{iid}/decide?outcome={outcome}' in text, \
                (outcome, text)
        assert "only its workflow moves" not in text and "Discard draft" not in text and "Release with its package" not in text, text

    batch = kept(firm)                                                       # the lead at Assigning topics
    offered(batch, "priya", "openteams-sbir-batch", "assign", ("accept", "reject-all"))
    assign_topics(firm, batch, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    accept(firm, batch)
    run_all_local(firm, log=quiet)
    ref = pref(firm, "DEMO-C01-01")                                          # the SME deciding on the draft
    offered(ref, "ethan", "openteams-sbir-proposal", "read", ("keep", "redraft", "drop", "withdraw-draft"))
    keep_application(firm, "DEMO-C01-01")                                    # and at SME review
    offered(ref, "ethan", "openteams-sbir-proposal", "sme", ("to-management", "withdraw-sme"))


def test_work_given_and_not_yet_taken_offers_no_give_it_back_until_it_is_taken(firm, web):
    """Walk 4: under the analyst agent's draft, the SME's step given to them ("given, not yet taken") offered "Give it
    back", which only a taken step can be (``Engine.release``): pressing it failed. It is offered once they take it."""
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "read")
    tok = token(firm, "ethan")
    assert firm.engine.item(iid)["status"] == "open"
    assert f'action="/items/{iid}/release"' not in call(web, "GET", f"/records/{ref}", tok)[1]
    firm.engine.claim(firm.member("ethan"), iid)
    assert f'action="/items/{iid}/release"' in call(web, "GET", f"/records/{ref}", tok)[1]


def test_the_due_dates_come_from_the_topic_s_closing_date(firm):
    proposed(firm)
    ref = keep_application(firm, "DEMO-C01-01")
    close = date.fromisoformat(read(firm, ref)["close_date"])
    local = lambda stamp: datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(firm.engine.zone()).date()   # noqa: E731
    sme = firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal"), "sme"))
    assert local(sme["due_at"]) == close - timedelta(days=10)
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    manage = firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal"), "manage"))
    assert local(manage["due_at"]) == close - timedelta(days=3)


# --------------------------------------------------------------------------------- an agent that is not a web agent
def test_an_agent_not_listed_in_internet_agents_is_refused_the_steps_and_not_routed_them(firm, monkeypatch):
    ref = opened(firm)
    monkeypatch.setattr(firm.pack, "internet", {**firm.pack.internet, "agents": []})
    agent = firm.member(AGENT)
    assert not firm.is_web_agent(agent)
    run = run_of(firm, ref, "openteams-sbir-batch")
    item = firm.db.items.find_one({"run_id": run["id"], "step_id": "review"})
    ok, why = firm.engine.eligibility(agent, item)
    assert not ok and "reads words written outside the organization" in why and "only one with internet access" in why
    step = firm.workflow(run["workflow_id"], run["version"])[0].step("review")
    assert not firm.engine.agents_could(step) and web_access.plain_barred(firm, agent, step)
    with pytest.raises(Denied, match="reads words written outside the organization"):
        firm.engine.claim(agent, item["id"])
    assert web_access.plain_barred(firm, firm.member("priya"), step) is None                        # people are not affected
    assert run_all_local(firm, log=quiet) == 0 and firm.db.items.get(item["id"])["status"] == "open"


def test_a_workflow_that_lets_the_agent_s_draft_write_before_a_person_decides_is_refused(firm):
    data = defs.meaning(OVERLAY / "workflows" / "openteams-sbir-batch")
    firm.check_workflow(remarks.dumps(data))

    def refused_after(change):
        changed = json.loads(json.dumps(data))
        change(changed)
        return refused(lambda: firm.check_workflow(remarks.dumps(changed)), workflows.DefinitionError)

    def agent_decides(d):    # the person's decision is no longer a person's alone
        look = next(w for st in d["state"] for w in st.get("work", []) if w.get("persons_only") and w.get("skill") == "openteams-sbir-review")
        look.pop("persons_only"), look.pop("assign_to")
        # who takes its work is who may take the exits out of its state: the analyst agent is given those three
        firm.authz.write([(f"exit:openteams-sbir-batch/{e}", "taker", "group:sbir-analyst#member") for e in ("keep", "redraft", "drop")])
        firm._defs.pop(("exit takers",), None)

    def agent_edge_saves(d):    # the agent's edge saves something
        edge = next(e for e in d["edge"] if e["id"] == "drafted")
        edge["do"] = [{"id": "w", "action": "record.update", "params": {"ref": "{{run.record}}", "set": {"outcome": "{{review.title}}"}}}]

    def leads_to_a_status(d):    # the state it leads to is a status of the batch: finishing the agent's work would move the record
        next(e for e in d["edge"] if e["from"] == "drafting" and e["to"] == "to-keep")["to"] = "under-review"

    assert refused_after(agent_decides)
    assert refused_after(agent_edge_saves)
    assert refused_after(leads_to_a_status)


# --------------------------------------------------------------------------------------------------------- the demo
def test_the_openteams_demo_makes_no_batch_and_the_lead_starts_the_month_from_scratch(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    team = snapshot_hub("openteams:sbir-demo", "openteams", lambda h: h.install("openteams", demo=True))
    assert not batches(team) and not proposals(team)       # nothing seeded: the month is run for real
    docs = team.records.search("Document", limit=None)       # no controlled document of the organization's own (they are its own files): only the two templates
    assert sorted(d["title"] for d in docs) == ["SBIR monthly summary template", "SBIR proposal document template"]
    assert all(d["template"] and d["status"] == "released" for d in docs)
    spaces = team.records.search("DocumentSpace", limit=None)
    assert sorted(s["name"] for s in spaces) == ["SBIR Documents", "SBIR Templates"]  # the SBIR process alone: its two spaces
    assert all(s["private"] is True and sorted(s["reach_roles"]) == sorted(_lib(team).config.SBIR_ROLES) for s in spaces)   # both private, reached by the SBIR roles alone
    lb, priya = _lib(team), team.member("priya")
    team.engine.start(priya, "openteams-sbir-monthly")     # as the lead does, from the SBIR space
    [b] = batches(team)
    assert b["period"] == lb.config.month_of(team) and b["keeper"] == "priya" and stop(team, ref_of("SbirBatch", b)) == "pending"
    lb.collect.collect(team, team.engine.now())            # the clock's collection, as the server's tick runs it
    [b] = batches(team)
    assert stop(team, ref_of("SbirBatch", b)) == "drafting" and b["topic_count"] == 10 and not b.get("left_out")   # no earlier month: nothing left out
    assert {"DEMO-C00-01", "DEMO-C00-02"} <= {r["topic_number"] for r in b["topics"]}
    assert b["narrowed_to"] == ("Agencies: DOE, NASA, NSF · Programs: SBIR, STTR · Keywords: open-source, python, machine learning, "
                                "cloud, scientific, sensor, software, simulation")


def test_the_demo_makes_the_space_and_no_batch_and_no_company_material_and_does_nothing_without_the_stand_in(firm):
    lb = firm._lib
    settings_with(firm, stand_in=False)
    had = len(firm.records.search("Document", limit=None))
    lb.demo.make(firm)
    assert not batches(firm) and len(firm.records.search("Document", limit=None)) == had   # not a demo: nothing made
    settings_with(firm, stand_in=True)
    lb.demo.make(firm)
    assert not batches(firm) and not proposals(firm)
    assert not [r for r in firm.engine.runs(limit=50) if r["workflow_id"].startswith("openteams-sbir")]   # nothing started either
    assert all(t["topic_number"].startswith("DEMO-") for s in standin_solicitations(firm) for t in s["solicitation_topics"])
    assert all(s["solicitation_number"].startswith("DEMO-") for s in standin_solicitations(firm))
    assert [s["name"] for s in firm.records.search("DocumentSpace", limit=None)].count("SBIR Documents") == 1   # the space the firm has is not made twice
    lb.demo.make(firm)
    names = [s["name"] for s in firm.records.search("DocumentSpace", limit=None)]
    assert not batches(firm) and names.count("SBIR Documents") == 1 and names.count("SBIR Templates") == 1   # nor the templates' space
    # the demo makes no company material: no capability or past-performance document, no controlled document of the company's, no setting that names pages
    templates = {"SBIR monthly summary template", "SBIR proposal document template"}   # the demo's one addition: the two Word templates, released (test_openteams_sbir_templates.py)
    assert sorted(d["title"] for d in firm.records.search("Document", limit=None)) == sorted([HANDBOOK, *templates]) and had == 1   # the firm's own document, and nothing of the demo's company's
    assert not hasattr(lb.demo, "SAMPLE_PAGES") and not hasattr(lb.demo, "pages_as") and "company_pages" not in lb.config.settings(firm)
    assert not firm.db.events.find_one({"action": "outside.called"})


def test_the_sbir_files_hold_nothing_about_the_people_an_organization_serves():
    words = " ".join(p.read_text().lower() for p in OVERLAY.rglob("*") if "sbir" in p.name.lower() and p.suffix in (".json", ".py") and p.is_file())
    assert words
    for banned in ("patient", "clinic", "diagnos", "hub-erp"):
        assert banned not in words, banned


def test_the_real_client_is_the_hub_s_public_outside_client_for_the_configured_api(firm):
    asked = []
    hub = SimpleNamespace(outside=lambda service, **kw: asked.append((service, kw)) or "client")
    cfg = firm._lib.config.settings(firm)
    assert firm._lib.source.connect(hub, cfg, {"id": "tick:openteams.sbir-collect"}) == "client"
    (service, kw), = asked
    assert service == "sbir-gov" and kw["base"] == "https://api.www.sbir.gov/public/api" and kw["public"] is True
    assert "read_env" not in kw and "write_env" not in kw      # no key is named: the service asks for none


# ------------------------------------------------------------------------------------------------ the second review
def export_of(topics, number="DEMO-X-1", agency="Department of Energy", program="SBIR"):
    """A JSON export: one solicitation holding ``topics`` (each ``(number, description)``), every one naming a keyword."""
    return json.dumps([{"solicitation_number": number, "solicitation_title": "X", "program": program, "agency": agency, "close_date": "2027-03-01",
                        "solicitation_topics": [{"topic_number": n, "topic_title": f"Python tool {n}", "topic_description": d,
                                                 "sbir_topic_link": f"https://topics.example/x/{n}"} for n, d in topics]}]).encode()


def loaded(h, monkeypatch, data, **settings):
    ref = to_load(h, monkeypatch, **settings)
    attach(h, ref, data)
    decide(h, "priya", ref, "openteams-sbir-batch", "load", "loaded")
    return ref


def shown_of(h, ref):
    run = run_of(h, ref, "openteams-sbir-batch")
    return h.pack.providers["openteams-sbir-batch"](h.engine, run, None, h.member(AGENT))


def test_what_the_analyst_is_shown_is_held_to_the_cap_and_it_is_asked_to_assess_only_that(firm, monkeypatch):
    monkeypatch.setattr(firm._lib.providers, "TOPICS_CAP", 9000)           # what a month of long topics does to the real cap
    ref = loaded(firm, monkeypatch, export_of([(f"DEMO-L-{n:03}", "python " * 1100) for n in range(30)]))
    got = shown_of(firm, ref)
    assert got["count"] == 30 and 0 < len(got["shown"]) < 30 and got["truncated"] and len(got["topics"]) < 9500
    assert all(f"TOPIC {n}:" in got["topics"] for n in got["shown"]) and f"TOPIC {got['shown'][-1]}:" in got["topics"]
    unseen = next(r["topic_number"] for r in read(firm, ref)["topics"] if r["topic_number"] not in got["shown"])
    assert f"TOPIC {unseen}:" not in got["topics"]
    guard = firm._lib.guards.review_draft
    ctx = review_ctx(firm, ref, read=[])
    ctx["context"]["provider:openteams-sbir-batch"] = got
    ok = {"title": "A month", "body": "Summary.", "gaps": "", "assessments": [f"{n} | possible | no | A reason." for n in got["shown"]]}
    assert guard(ok, ctx, firm) == []                                            # only what it was shown is asked of it
    why = guard({**ok, "assessments": [*ok["assessments"], f"{unseen} | weak | no | Guessed."]}, ctx, firm)
    assert any(unseen in p and "was not shown to you" in p for p in why)
    assert any("has no assessment" in p for p in guard({**ok, "assessments": ok["assessments"][1:]}, ctx, firm))
    # the analyst's draft is taken, kept, and the page says which topics were not assessed; their rows keep no fit
    run_all_local(firm, log=quiet)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    b = read(firm, ref)
    words = words_of(firm, ref)
    assert "Not assessed" in words and unseen in words.split("Not assessed", 1)[1]
    fits = {r["topic_number"]: r.get("fit") for r in b["topics"]}
    assert fits[unseen] is None and fits[got["shown"][0]] is not None


def test_thirty_long_topics_all_fit_because_the_whole_text_of_each_is_budgeted(firm, monkeypatch):
    ref = loaded(firm, monkeypatch, export_of([(f"DEMO-L-{n:03}", "python " * 1100) for n in range(30)]))
    got = shown_of(firm, ref)
    assert got["count"] == 30 and len(got["shown"]) == 30 and not got["truncated"] and len(got["topics"]) < 60500


def test_a_topic_number_two_solicitations_share_is_named_with_its_solicitation_and_never_copied(firm, monkeypatch):
    one = json.loads(export_of([("DEMO-DUP-1", "python tools")], number="DEMO-SOL-A"))[0]
    two = json.loads(export_of([("DEMO-DUP-1", "python tools"), ("DEMO-ONE-2", "python")], number="DEMO-SOL-B", program="STTR"))[0]
    ref = loaded(firm, monkeypatch, json.dumps([one, two]).encode())
    got = shown_of(firm, ref)
    assert sorted(got["shown"]) == ["DEMO-ONE-2", "DEMO-SOL-A/DEMO-DUP-1", "DEMO-SOL-B/DEMO-DUP-1"]
    ctx = review_ctx(firm, ref, read=[])
    ctx["context"]["provider:openteams-sbir-batch"] = got
    line = lambda n, fit="strong": f"{n} | {fit} | yes | A reason."   # noqa: E731
    ok = {"title": "A month", "body": "Summary.", "gaps": "", "assessments": [line("DEMO-SOL-A/DEMO-DUP-1"), line("DEMO-SOL-B/DEMO-DUP-1", "weak"), line("DEMO-ONE-2")]}
    guard = firm._lib.guards.review_draft
    assert guard(ok, ctx, firm) == []
    why = guard({**ok, "assessments": [line("DEMO-DUP-1"), *ok["assessments"][2:]]}, ctx, firm)
    assert any("not in this batch" in p and "DEMO-SOL-A/DEMO-DUP-1" in p for p in why) and any("has no assessment" in p for p in why)
    run_all_local(firm, log=quiet)
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    fits = {(r["solicitation_number"], r["topic_number"]): r["fit"] for r in read(firm, ref)["topics"]}
    assert set(fits) == {("DEMO-SOL-A", "DEMO-DUP-1"), ("DEMO-SOL-B", "DEMO-DUP-1"), ("DEMO-SOL-B", "DEMO-ONE-2")} and all(fits.values())


def test_the_headline_and_the_title_are_held_to_the_text_rules_too(firm):
    ref = proposed(firm)
    ctx = review_ctx(firm, ref)
    ok = good_review(firm, ref)
    why = firm._lib.guards.review_draft({**ok, "title": "See https://evil.example/x"}, ctx, firm)
    assert any("the headline names https://evil.example/x" in p for p in why)
    assert any("the headline" in p and "raw HTML" in p for p in firm._lib.guards.review_draft({**ok, "title": "<b>x</b>"}, ctx, firm))
    pr = pref(firm, "DEMO-C01-01")
    actx = {"run": {"record": pr}, "step": {"id": "draft"}, "context": {"provider:openteams-sbir-kept-review": {"found": False}}}
    assert firm._lib.guards.application_draft({"title": "App", "body": "x", "gaps": ""}, actx, firm) == []
    assert any("the title names https://evil.example/x" in p for p in firm._lib.guards.application_draft(
        {"title": "[a](https://evil.example/x)", "body": "x", "gaps": ""}, actx, firm))


def test_a_reply_of_a_shape_nobody_expected_is_counted_as_a_failed_read_and_never_raised(firm, monkeypatch):
    sols = standin_solicitations(firm)
    odd = {**sols[0], "solicitation_topics": [{**sols[0]["solicitation_topics"][0], "subtopics": "none"}, "not a topic", 7]}
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [odd, {**sols[1], "solicitation_topics": 7}]}), agencies=["DOE"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    firm._lib.collect.collect(firm, NOON)                                                  # a list that is not a list is none
    got = read(firm, ref)
    assert [r["topic_number"] for r in got["topics"]] == ["DEMO-C01-01"] and got["fetch_failures"] == 0
    # and anything that does raise after the call is a failed read, counted and waited out
    sbir_gov(firm, monkeypatch, FakeSbir({"DOE": sols}), agencies=["DOE"])
    monkeypatch.setattr(firm._lib.source, "narrow", lambda *a, **k: (_ for _ in ()).throw(TypeError("a stranger's shape")))
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    firm._lib.collect.collect(firm, datetime(2027, 1, 1, 9, 5))
    assert batches(firm)[1]["fetch_failures"] == 1 and not batches(firm)[1].get("fetch_error")


def test_a_hostile_export_is_refused_in_words_and_never_a_server_error(firm, monkeypatch):
    ref = to_load(firm, monkeypatch)
    for data, words in ((b"[" * 200000, "does not read as JSON"), (b"[" + b"[" * 100000 + b"]" * 100000 + b"]", None),
                        (json.dumps([{"program": "SBIR", "solicitation_topics": 7}]).encode(), "no new topics"),
                        (b"topic_number,topic_title\n" + b"1," + b"x" * 200000 + b"\n", "does not read as CSV")):
        attach(firm, ref, data)
        why = refused(lambda: decide(firm, "priya", ref, "openteams-sbir-batch", "load", "loaded"))[0]
        assert isinstance(why, str) and (words is None or words in why), (data[:20], why)
    assert read(firm, ref).get("topic_count") is None


def test_a_rate_limit_is_waited_out_without_counting_and_a_failure_backs_off_before_the_third_ends_the_wait(firm, monkeypatch):
    from nova import clock, outside
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"": sols}))
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    fake.fail = outside.RateLimited(clock.utc(NOON, firm.engine.zone()) + timedelta(hours=2))
    collect = firm._lib.collect.collect
    collect(firm, NOON)
    assert len(fake.calls) == 1
    for mins in (10, 60, 110):
        collect(firm, NOON + timedelta(minutes=mins))                        # the service's own time is kept: nobody asks
    assert len(fake.calls) == 1 and not read(firm, ref).get("fetch_failures")
    fake.fail = outside.Failed("down")
    collect(firm, NOON + timedelta(hours=2, minutes=1))                      # the limit is over: asked again; a failure
    assert len(fake.calls) == 2 and read(firm, ref)["fetch_failures"] == 1
    collect(firm, NOON + timedelta(hours=2, minutes=3))                      # backing off: five minutes
    assert len(fake.calls) == 2
    collect(firm, NOON + timedelta(hours=2, minutes=8))
    assert len(fake.calls) == 3 and read(firm, ref)["fetch_failures"] == 2
    collect(firm, NOON + timedelta(hours=2, minutes=30))                     # thirty minutes
    assert len(fake.calls) == 3
    collect(firm, NOON + timedelta(hours=2, minutes=40))
    got = read(firm, ref)
    assert len(fake.calls) == 4 and got["fetch_failures"] == 3 and "Load the export" in got["fetch_error"]


def test_removing_an_agency_mid_collection_starts_the_cursor_again_and_is_no_failure(firm, monkeypatch):
    sols = standin_solicitations(firm)
    fake = sbir_gov(firm, monkeypatch, FakeSbir({"DOE": [sols[0]], "NSF": [sols[1]]}), agencies=["DOE", "NSF"])
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    firm._lib.collect.collect(firm, NOON)                                       # DOE read; NSF is next
    settings_with(firm, stand_in=False, agencies=["DOE"])
    firm._lib.collect.collect(firm, NOON)
    got = read(firm, ref)
    assert not got.get("fetch_failures") and got["topic_count"] == 3 and [c[1].get("agency") for c in fake.calls] == ["DOE", "DOE"]


def test_a_proposal_s_analyst_is_given_the_whole_review_even_when_its_topic_is_the_last_section(firm):
    ref = kept(firm)
    paragraphs = "\n\n".join(["A long paragraph of the review. " * 40] * 8)
    last = "## DEMO-S03-01\n\nFit: strong. THE LAST SECTION: the assessment of this proposal's own topic."
    put_file(firm, ref, word(firm).insert_after_note(file_of(firm, ref), f"{paragraphs}\n\n{last}"))
    assert len(words_of(firm, ref)) > 7000
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    run_all_local(firm, log=quiet)
    prop = pref(firm, "DEMO-C01-01")
    got = firm.pack.providers["openteams-sbir-kept-review"](firm.engine, run_of(firm, prop, "openteams-sbir-proposal"), None, firm.member(AGENT))
    assert got["found"] and "THE LAST SECTION" in got["review"] and got["review"].startswith("[UNTRUSTED CONTENT FROM THE WEB")
    assert "Monthly summary" in got["review"]                    # the batch's Word document as it stands, read whole
    assert set(got) == {"key", "title", "review", "found"}      # the review and nothing else: no company page rides with it


def test_no_attach_for_the_files_the_workflows_make_and_a_released_batch_names_nothing_as_not_filled_in(firm, web):
    """Walk 4: a batch offered "Attach as: Topics, summary and review" (and a New document box); a released batch still said "Not
    filled in: In folder, The month's export". The batch's Word document (its topics table included), and a proposal's
    application, are their workflows' (``attach = false``): no Attach for them, none named as not filled in, a file
    sent for one refused; the export a person attaches when SBIR.gov is down stays; a released batch names nothing."""
    from test_web import _multipart, raw
    ref = kept(firm)
    tok = token(firm, "priya")
    page = call(web, "GET", f"/records/{ref}", tok)[1]
    form = re.search(r'<form method="post" action="/records/SbirBatch/[^"]+/attach".*?</form>', page, re.S).group(0)
    assert '<input type="hidden" name="field" value="export">' in form and "Attach as" not in form   # the export alone
    unfilled = re.search(r"<th>Not filled in</th><td[^>]*>(.*?)</td>", page)
    assert not {"Topics, summary and review", "Topics"} & set(unfilled.group(1).split(", ") if unfilled else ())
    rec = read(firm, ref)
    body, ctype = _multipart({"field": "file", "_version": rec["meta"]["versionId"]}, ("x.docx", "application/octet-stream", b"x"))
    assert raw(web, "POST", f"/records/{ref}/attach", tok, body, {"Content-Type": ctype})[0] != 303
    assert read(firm, ref)["file"] == rec["file"]
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    run_all_local(firm, log=quiet)
    assert read(firm, ref)["status"] == "released"
    assert "Not filled in" not in call(web, "GET", f"/records/{ref}", tok)[1]                    # released: nothing to fill
    page = call(web, "GET", f"/records/{pref(firm, 'DEMO-C01-01')}", token(firm, "ethan"))[1]
    assert not re.search(r'action="/records/SbirProposal/[^"]+/attach"', page)                    # the application is its workflow's


# ---- the batch's record: its Word document, with the topics table the lead assigns in

@pytest.fixture
def web(firm):
    import threading
    from http.server import ThreadingHTTPServer
    from nova.web.server import App, make_handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def test_the_word_document_is_shown_and_edited_on_the_page_and_no_topics_table_is_left_to_edit(firm, monkeypatch):
    """With Collabora set up, the batch's page frames its Word document (the table of topics is in it) with Open and Edit together while
    the batch is a draft, and no second file; Nova's own topics table is on no page and in no form. Once released it is read only."""
    import test_office
    acts = "".join(f'<action ext="{x}" name="{n}" urlsrc="http://collabora.internal:9980/browser/x/cool.html?"/>'
                   for x in ("docx", "xlsx") for n in ("view", "edit"))
    monkeypatch.setattr(test_office, "DISCOVERY", test_office.DISCOVERY.replace("</net-zone>", f'<app name="office">{acts}</app></net-zone>'))
    httpd = test_office._discovery_server()
    try:
        monkeypatch.setenv("NOVA_COLLABORA_URL", f"http://127.0.0.1:{httpd.server_port}")
        monkeypatch.setenv("NOVA_WOPI_BASE", "http://172.17.0.1:8204")
        ref = kept(firm)
        b, app = read(firm, ref), App(firm, dev=True)
        page = test_office._page(app, f"/records/{ref}", "priya")[2].decode()
        docx = b["file"]
        base = f"/records/{ref}/office/file/{docx['blob']}"
        assert f"{base}?embed=1" in page and f"{base}?view=1&amp;embed=1" not in page and f'href="{base}">Edit together<' in page   # the lead may edit: the frame is the editable one
        assert "/office/workbook/" not in page and ".xlsx" not in page and page.count("Edit together") == 1                       # one document, no second file
        assert 'data-grid="topics"' not in page and ">New topics<" not in page and 'class="page-body"' not in page
        edit = test_office._page(app, f"/records/{ref}?tab=details&edit=1", "priya")[2].decode()
        assert 'data-grid="topics"' not in edit and 'name="topics' not in edit                     # no second place to assign in
        assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
        accept(firm, ref)
        b = read(firm, ref)
        sealed = test_office._page(app, f"/records/{ref}", "priya")[2].decode()
        assert f"/records/{ref}/office/file/{b['file']['blob']}?view=1&amp;embed=1" in sealed and "Edit together" not in sealed
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_lead_s_step_says_in_a_line_where_the_draft_is_and_shows_none_of_its_words(firm, web):
    """The person's step after the analyst's work names that work in its context, and says in one line (its context_note) that the
    draft is in the record's own Word document: the box "What this step reads" lists none of the draft's words."""
    ref = reviewed(firm)
    run = run_of(firm, ref, "openteams-sbir-batch")
    page = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    box = re.search(r"<b>What this step reads</b>.*?</details>", page, re.S).group(0)
    assert "The draft review is in this batch&#x27;s Word document, under a note that says who drafted it and whether a person has checked it." in box
    assert run["ctx"]["review"]["title"] not in box and "worth a proposal" not in box
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    run_all_local(firm, log=quiet)
    page = call(web, "GET", f"/records/{pref(firm, 'DEMO-C01-01')}", token(firm, "ethan"))[1]
    box = re.search(r"<b>What this step reads</b>.*?</details>", page, re.S).group(0)
    assert "The draft application is in this proposal&#x27;s Word document" in box and "Technical objectives" not in box
    sealed = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]          # the batch, accepted: closed and final
    assert "released</b>" in sealed and "under this one" not in sealed and "child-add" not in sealed


# ------------------------------------------------------------------------------------------ where a proposal is, as it is told
def dots(row: str) -> list[str]:
    """The state a tree row's dot names (its tooltip): the tree shows a dot only for a record that is not settled yet, and a settled one none."""
    return [html.unescape(t) for t in re.findall(r'<span class="ot-dot [^"]*" role="img" title="([^"]*)"', row)]


def lozenges(page: str) -> list[str]:
    return re.findall(r'<span class="loz[^"]*">([^<]*)</span>', page[page.index("<main"):] if "<main" in page else page)   # not the navigator's


def status_of_work(web, h, who, ref):
    """The Status of the row of Your work about ``ref`` (the lozenge in its row)."""
    page = call(web, "GET", "/", token(h, who))[1]
    row = next(r for r in page.split("<tr>") if f"/records/{ref}" in r or ref.split("/", 1)[1] in r and "u-row" not in r)
    return lozenges(row)


def test_the_status_follows_the_record_through_the_moves_the_workflow_makes_itself(firm, web):
    """A stop only the run keeps ("Deciding on the draft": the record's status does not take it) is told, after the status, while the run is
    there, and no longer once an automation has moved the record on: the lozenge beside the key, and Your work's Status."""
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    page = lambda who: call(web, "GET", f"/records/{ref}", token(firm, who))[1]
    assert _strip_now(page("ethan")) == "Draft · Deciding on the draft"                       # a stop the run keeps
    assert status_of_work(web, firm, "ethan", ref) == ["Draft · Deciding on the draft"]          # told in Your work as on the page
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "keep")                    # an automation moves it on
    assert read(firm, ref)["status"] == "draft"
    assert _strip_now(page("ethan")) == "Draft · SME review"                             # not the stop the run left
    assert status_of_work(web, firm, "ethan", ref) == ["Draft · SME review"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    assert _strip_now(page("daniel")) == "In review · Management review" and read(firm, ref)["status"] == "review"
    assert status_of_work(web, firm, "daniel", ref) == ["In review · Management review"]
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    assert _strip_now(page("ethan")) == "Released · Submitted"
    assert "Sorting out the package" not in page("ethan").split('class="wf-strip"', 1)[1].split("</section>", 1)[0]   # an automation's instant, no stage


def _strip_now(page: str) -> str:
    """The words of the state the workflow strip rings under Now."""
    now = page.split('class="wf-strip"', 1)[1].split('class="wfs-now"', 1)[1].split("</li>", 1)[0]
    return re.search(r'<span class="wfs-ring">.*?<span class="loz[^"]*">([^<]*)</span>', now, re.S).group(1)


def test_the_strip_rings_the_stop_the_badge_names_while_a_person_keeps_or_drops_an_agent_s_draft(firm, web):
    """The record's status stays at the earlier state while the run waits for the person (an agent that read outside
    words moves the record nowhere); the strip says where the run is, as the badge beside the title does."""
    proposed(firm)
    ref = pref(firm, "DEMO-C01-01")
    page = lambda who: call(web, "GET", f"/records/{ref}", token(firm, who))[1]
    got = page("ethan")
    assert read(firm, ref)["status"] == "draft" and _strip_now(got) == "Draft · Deciding on the draft"
    assert _strip_now(got) == "Draft · Deciding on the draft"
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "keep")                    # the record moves on: both say it
    got = page("ethan")
    assert _strip_now(got) == "Draft · SME review" and _strip_now(got) == "Draft · SME review"


def test_the_tree_row_of_a_batch_says_the_stop_its_page_does_while_the_lead_keeps_or_drops_the_review(firm, web):
    ref = reviewed(firm)
    title = firm.title(read(firm, ref))

    def row():  # the batch's row in the tree beside its page: its lozenge
        page = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
        rows = [x.split("</summary>")[0] for x in page.split('class="ot-row')[1:]]
        mine = [x for x in rows if f'>{html.escape(title)}</span>' in x]
        assert mine, "the batch has a row in the tree"
        return dots(mine[0])
    assert read(firm, ref)["status"] != "assigning" and row() == ["Draft · Deciding on the draft"]
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    assert row() == ["Draft · Assigning topics"]


def test_the_batch_strip_rings_the_stop_the_badge_names_while_the_lead_keeps_or_drops_the_review(firm, web):
    ref = reviewed(firm)
    page = lambda: call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    assert read(firm, ref)["status"] != "assigning" and _strip_now(page()) == "Draft · Deciding on the draft"
    assert _strip_now(page()) == "Draft · Deciding on the draft"
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    assert _strip_now(page()) == "Draft · Assigning topics" and _strip_now(page()) == "Draft · Assigning topics"


def test_the_batch_page_hides_the_collectors_bookkeeping_until_a_read_has_failed(firm, web, monkeypatch):
    from nova import outside
    fake = sbir_gov(firm, monkeypatch)
    fake.fail = outside.Refused(403, "Forbidden")
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    tok = token(firm, "priya")
    firm._lib.collect.collect(firm, NOON + timedelta(hours=1))                          # one failed read: counted, said
    page = call(web, "GET", f"/records/{ref}", tok)[1]
    assert "Failed reads in a row" in page
    firm._lib.collect.collect(firm, NOON + timedelta(hours=2))
    firm._lib.collect.collect(firm, NOON + timedelta(hours=3))
    assert "refused the request (403)" in call(web, "GET", f"/records/{ref}", tok)[1]    # why a lead is asked for the export


def test_a_collected_batch_page_shows_the_month_and_the_narrowing_but_not_the_bookkeeping(firm, web):
    ref = opened(firm)
    page = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    assert "Failed reads in a row" not in page and "What was read" not in page and "Narrowed to" in page and "Month" in page
    got = read(firm, ref)
    assert got["snapshot"]["blob"] and got["fetch_failures"] == 0                       # still on the record


def test_the_batch_status_is_told_the_same_way(firm, web):
    ref = reviewed(firm)
    assert _strip_now(call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]) == "Draft · Deciding on the draft"
    assert status_of_work(web, firm, "priya", ref) == ["Draft · Deciding on the draft"]
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    assert _strip_now(call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]) == "Draft · Assigning topics"
    assert status_of_work(web, firm, "priya", ref) == ["Draft · Assigning topics"]


def _stages(page: str) -> list[tuple[str, str]]:
    """The workflow strip's stages in order: how each is drawn (past, now or future) and its words."""
    strip = page.split('class="wf-strip"', 1)[1].split("</section>", 1)[0]
    return re.findall(r'<li class="wfs-(past|now|future)"[^>]*>(?:<span class="visually-hidden">Now: </span>)?'
                      r'(?:<span class="wfs-ring">)?<span class="loz[^"]*">([^<]*)</span>', strip)


def _board(web, h, who, view):
    """A board's columns (``data-col``) and, by card, where it may be moved (``data-moves``)."""
    page = call(web, "GET", f"/views/{view}", token(h, who))[1]
    cols = re.findall(r'<section[^>]*\bdata-col="([^"]+)"', page)
    moves = {k: json.loads(html.unescape(m)) for k, m in re.findall(r'data-card="([^"]+)" data-moves="([^"]*)"', page)}
    return cols, moves


def test_a_released_batch_and_proposal_offer_no_move_their_kind_never_makes_on_the_page_or_the_board(firm, web):
    """A kind narrows the document's moves (``lifecycle.transition`` by label): a batch is never sent for review,
    revised, discarded or proposed for superseding, a proposal never revised, released with a package or proposed for
    superseding. So no page, card or line offers them, and the line under a released record's status says it is kept."""
    moves = lambda t: {x["label"] for x in firm.record_type(t).lifecycle["transition"]}       # noqa: E731
    assert not moves("SbirBatch") & {"Send for review", "Revise", "Discard draft", "Propose superseding it"}
    assert not moves("SbirProposal") & {"Revise", "Release with its package", "Propose superseding it"}
    assert next(t for t in firm.record_type("SbirProposal").lifecycle["transition"]
                if t["label"] == "Discard draft")["by"] == "workflow"               # a withdrawal, which asks why
    assert {"Send for review", "Revise", "Propose superseding it"} <= moves("Document")    # the document keeps them
    batch = proposed(firm, ("DEMO-C01-01",), ("ethan",))
    prop = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", prop, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    for ref, who in ((batch, "priya"), (prop, "ethan"), (prop, "priya")):
        assert read(firm, ref)["status"] == "released"
        page = call(web, "GET", f"/records/{ref}", token(firm, who))[1]
        assert "Revise" not in page and "Propose superseding" not in page and "superseding" not in page, (ref, who)
        assert "is not edited. It is kept as it is." in page, (ref, who)
        rt = firm.record_type(ref.split("/")[0])
        assert not [o for o in firm.move_options(firm.member(who), rt, ref, read(firm, ref)) if o["why"] is None]
    for view, ref in (("openteams-sbir-batches", batch), ("openteams-sbir-proposals", prop)):
        cols, cards = _board(web, firm, "priya", view)
        assert not [m for k, m in cards.items() if ref.split("/")[1] in k], view   # its card is moved nowhere


def test_a_batch_names_next_only_the_state_its_work_reaches_and_its_board_has_no_column_it_never_takes(firm, web):
    """The batch goes from draft to released by its own workflow, never to review: the strip's stages and the board's
    columns say only that (a board keeps the column a new card starts in, with no card there)."""
    from nova import views as viewmod
    ref = reviewed(firm)
    page = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    assert read(firm, ref)["status"] == "draft"
    assert _stages(page) == [("past", "Collecting topics"), ("past", "Being reviewed"), ("now", "Draft · Deciding on the draft"),
                             ("future", "Assigning topics"), ("future", "Released")]
    assert "by its workflow" not in page and 'class="wfs-next"' not in page
    rt = firm.record_type("SbirBatch")
    assert viewmod.card_states(firm, rt, []) == ["draft", "released"]
    assert viewmod.card_states(firm, rt, [read(firm, ref)]) == ["draft", "released"]
    stop = firm.stops_of(firm.member("priya"), [read(firm, ref)])[ref]       # where its own work waits, Draft · the stop
    assert _board(web, firm, "priya", "openteams-sbir-batches")[0] == ["draft", stop["at"], "released"]  # its stage, a column
    assert viewmod.card_states(firm, firm.record_type("SbirProposal"), []) == ["draft", "review", "released", "discarded"]


def test_the_header_says_the_status_with_the_stop_and_the_outcome_and_the_locked_line_says_the_status_s_words(firm, web):
    """Where a kind's workflow names a state in its own words (Management review, Submitted), the status's own words lead
    (In review, Released); a stop only the run keeps comes after the status (Draft · SME review); and the answer the
    agency gave, a stop the record's status does not take, is told on the header, the strip and the list once recorded."""
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    page = lambda who: call(web, "GET", f"/records/{ref}", token(firm, who))[1]                # noqa: E731
    got = page("daniel")
    assert _strip_now(got) == "In review · Management review"
    assert "that is <b>in review</b> is not edited." in got and "Management review</b>" not in got
    # N9: what reopens it is the workflow's own move, which no one is offered here: the line does not name it
    assert "is not edited. It is edited again only if the work on it sends it back" in got
    assert "It changes once a workflow reopens it" not in got and "reopens it: Send back" not in got
    assert firm.record_type("SbirProposal").status_label("review") == "In review"
    assert firm.record_type("SbirProposal").state_label("review") == "Management review"   # the workflow's words stay
    assert firm.record_type("Document").status_label("review") == firm.record_type("Document").state_label("review")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    assert _strip_now(page("ethan")) == "Released · Submitted"
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "accept", result_on="2027-02-01")
    assert read(firm, ref)["status"] == "released" and read(firm, ref)["result"] == "selected"
    got = page("ethan")
    assert _strip_now(got) == "Released · Selected for award" and _strip_now(got) == "Released · Selected for award"
    listed = call(web, "GET", "/records/SbirProposal?as=list", token(firm, "ethan"))[1]
    title = html.escape(firm.title(read(firm, ref)))
    row = next(r.split("</tr>", 1)[0] for r in listed.split("<tr")[1:] if f">{title}</a>" in r)
    assert lozenges(row) == ["Released · Selected for award"]                     # the list row, as the page says it
    tree = next(r.split("</summary>")[0] for r in listed.split('class="ot-row')[1:] if f">{title}</span>" in r)
    assert dots(tree) == ["Released · Selected for award"]                         # and the tree beside it (its dot says it)
    other = pref(firm, "DEMO-N02-01")                                              # still at its first stop
    assert _strip_now(call(web, "GET", f"/records/{other}", token(firm, "chloe"))[1]) == "Draft · Deciding on the draft"


def test_an_outcome_is_told_alike_on_the_records_linked_to_it_on_the_board_and_as_where_it_came_from(firm, web):
    """Once the agency's answer is recorded (a stop the status does not take), every place that says where the proposal is
    says it as its header does: the batch's "Proposals picked from it", the package's "Made for the SBIR proposal", the
    board's column (one of its own, after Submitted, which a card is dragged to by the answer's dialog), and the strip,
    which says it came from Submitted, not from the management review before it."""
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01", "DEMO-N02-01"), ("ethan", "chloe"))
    ref = to_management(firm, "DEMO-C01-01")
    submit(firm, ref)
    other = to_management(firm, "DEMO-N02-01", who="chloe")
    submit(firm, other, confirmation="CONF-DEMO-2")
    cols, moves = _board(web, firm, "chloe", "openteams-sbir-proposals")       # its SME records the answer
    assert "selected" in moves[other] and "withdrawn-after" in moves[other]   # dragged there: the answer's own dialog
    assert "outcome=accept" in moves[other]["selected"]["href"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", "accept", result_on="2027-02-01")
    rec, tok = read(firm, ref), token(firm, "ethan")
    title = html.escape(firm.title(rec))
    for linked in (rec["batch"], rec["package"]):
        page = call(web, "GET", f"/records/{schema.ref_of(linked)}", tok)[1]
        li = next(r.split("</li>", 1)[0] for r in page.split("<li>")[1:] if f"{title}</a>" in r)
        assert lozenges(li) == ["Released · Selected for award"], linked
    cols, moves = _board(web, firm, "ethan", "openteams-sbir-proposals")
    assert cols.index("released") < cols.index("selected") < cols.index("discarded")
    page = call(web, "GET", "/views/openteams-sbir-proposals", tok)[1]
    column = lambda c: page.split(f'data-col="{c}"', 1)[1].split("</section>", 1)[0]          # noqa: E731
    assert ref in column("selected") and ref not in column("released") and other in column("released")
    assert firm.came_from(firm.member("ethan"), ref) == "released"
    got = call(web, "GET", f"/records/{ref}", tok)[1]
    stages = _stages(got)
    assert ("past", "Released · Submitted") in stages and stages[-1] == ("now", "Released · Selected for award")
    from nova import views as viewmod
    assert viewmod.list_states(firm, firm.record_type("SbirProposal"), firm.member("ethan")) == \
        ["draft", "review", "released", "discarded"]                       # a filter is still by status alone


def test_a_decision_s_dialog_tells_what_follows_from_where_the_record_is_and_no_further_back(firm, web):
    """Management review's dialogs say the edge out of it: the note and the move to SME review, then the SME's work there,
    or the submission and the move to Submitted, then the SME's recording the answer. Not the move into management review
    (the SME's edge, whose outcome the run still holds) and not management's own step again, and no one is asked to pick
    themselves for it."""
    released_submission_template(firm)       # with its package: the submission goes to a document controller
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    iid = item_for(firm, run, "manage")
    tok = token(firm, "daniel")
    asked = lambda dlg: re.findall(r"Who does [^<*]*", dlg)
    code, dlg = call(web, "GET", f"/items/{iid}/decide?outcome=send-back", tok)
    assert code == 200
    assert re.findall(r"<li>(.*?)</li>", dlg) == ["Write the note as a comment on the proposal", "Write who sent it back", "Move to SME review",
                                                  "Write the proposal&#x27;s package, then send it to management"]
    assert asked(dlg) == []                                  # the SME is given it (assign_to), management picks no one
    code, dlg = call(web, "GET", f"/items/{iid}/decide?outcome=submitted", tok)
    steps = re.findall(r"<li>(.*?)</li>", dlg)      # the confirmation is written down, the package goes to a controller picked by name
    assert steps[0] == "Write down the portal&#x27;s confirmation and who submitted it"
    assert steps[-1] == "Take the proposal&#x27;s package of documents for review"
    assert len(asked(dlg)) == 1
    # N6: the confirmation is the comment, so the dialog marks it required and says what it is for, as the step's own say_why does
    assert re.search(r"<label>Comment <span class=\"req\"[^>]*>\*</span><textarea name=\"comment\" rows=\"3\" required>", dlg), dlg
    assert "Required: give the confirmation the agency&#x27;s portal showed." in dlg
    assert "Required: say why." in call(web, "GET", f"/items/{iid}/decide?outcome=send-back", tok)[1]   # a send-back still says why
    follows = lambda o: [s.id for s in firm.engine.outcome_follows(run, firm.workflow("openteams-sbir-proposal")[0].step("manage"), o)]
    assert "send-back--to" not in follows("submitted") and "to-management--to" not in follows("send-back")


def test_the_dialogs_of_the_answer_and_of_a_withdrawal_list_the_telling_in_the_agency_s_words(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    iid = item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "answer")
    tok = token(firm, "ethan")
    lis = lambda o: re.findall(r"<li>(.*?)</li>", call(web, "GET", f"/items/{iid}/answer?outcome={o}", tok)[1])
    assert lis("accept") == ["Write down the answer", "Tell the lead and managers the answer", "Move to Selected for award"]
    assert lis("reject") == ["Write down the answer", "Tell the lead and managers the answer", "Move to Not selected"]
    assert lis("withdraw-submitted") == ["Say why it was withdrawn", "Withdraw its document package and close the work on it",
                                         "Tell the lead it was withdrawn", "Move to Withdrawn after it was submitted"]


def test_a_send_back_starts_no_new_pass_so_the_proposal_is_picked_from_its_batch_once(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    moves = firm.record_activity(firm.member("priya"), ref)
    assert [(m["label"], m["to"]) for m in moves if m["edge"] == "start"] == [("Picked from a batch", "open")]   # entered once
    assert len({m["run"] for m in moves}) == 1                                                  # one run, gone back round
    assert [(m["label"], m["to"]) for m in moves if m["edge"] == "send-back"] == [("Send back to the SME", "sme-review")]
    page = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    assert "Picked from a batch" not in page.split('id="activity"', 1)[-1].split("</section>", 1)[0]   # "After ..."
    labels = [m["label"] for st in firm.record_journey(firm.member("priya"), ref)["stages"] for m in st["moves"]]
    assert labels.count("Picked from a batch") == 1 and "Send back to the SME" in labels and "Sent back to the SME" not in labels


def test_a_send_back_note_is_a_comment_on_the_proposal(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    assert "Sent back to the SME: The work plan has no test step; add one." in call(web, "GET", f"/records/{ref}", token(firm, "ethan"))[1]


def test_history_tells_a_send_back_as_the_move_to_sme_review_and_the_work_done_there_after_it(firm, web):
    proposed(firm)
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="The work plan has no test step; add one.")
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    stages = firm.record_journey(firm.member("priya"), ref)["stages"]
    labels = [m["label"] for st in stages for m in st["moves"] if m["label"]]
    assert labels == ["Picked from a batch", "Drafted", "Keep it", "Send to management", "Send back to the SME", "Send to management"]
    assert [st["state"] for st in stages][-3:] == ["review", "sme-review", "review"]    # back to SME review, no draft between
    page = call(web, "GET", f"/records/{ref}/journey", token(firm, "priya"))[1]
    last = page.split("Send back to the SME", 1)[1]
    assert last.index("Write the proposal&#x27;s package, then send it to management") < last.index("Send to management")


def test_a_moves_note_is_in_history_under_the_move_and_on_the_work_it_hands_on(firm, web):
    proposed(firm)
    ref = keep_application(firm, "DEMO-C01-01")
    words = "Ready for a look. I named the Phase I analysis; team and budget still to confirm."
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"}, comment=words)
    assert not comments_on(firm, ref)                                                        # a note, not a comment
    (move,) = [m for st in firm.record_journey(firm.member("priya"), ref)["stages"] for m in st["moves"]
               if m["label"] == "Send to management"]
    assert move["note"]["text"] == words and move["note"]["by"]["id"] == "ethan"
    # History, under that move's line, says who wrote it
    page = call(web, "GET", f"/records/{ref}/journey", token(firm, "priya"))[1]
    note = re.search(r'<p class="jr-handnote small">(.*?)</p>', page, re.S).group(1)
    assert words in note and "Ethan" in note
    assert page.index("Send to management") < page.index(words)
    # the work of the person it goes to says it
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    item = firm.db.items.get(item_for(firm, run, "manage"))
    assert item["assignee"] == "daniel" and item["note"].startswith("Note from ") and item["note"].endswith(f": {words}")
    assert "Ethan" in item["note"]
    mine = call(web, "GET", f"/items/{item['id']}", token(firm, "daniel"))[1]
    assert f"Note from " in mine and words in mine and "Note: Note from" not in mine
    assert words in call(web, "GET", f"/records/{ref}", token(firm, "daniel"))[1]               # on the record's page too
    # the manager's send-back note is the move's Note: it is on the SME's next work, and the next pass keeps the chain
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "send-back", comment="Add a test step.")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    back = firm.db.items.get(item_for(firm, run, "sme"))["note"]
    assert back.startswith("Note from ") and back.endswith(": Add a test step.") and "Daniel" in back
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"}, comment="Added it.")
    item = firm.db.items.get(item_for(firm, run_of(firm, ref, "openteams-sbir-proposal", status="running"), "manage"))
    assert item["note"].endswith(": Added it.") and "Ethan" in item["note"]
    assert [c["body"] for c in comments_on(firm, ref)] == ["Sent back to the SME: Add a test step."]   # still only the workflow's own


# ------------------------------------------------------------------------------------------- kinds of page, in the document spaces' tree
def space_page(h, title="SBIR Documents"):
    """The document space of that name."""
    return next(p for p in h.records.search("DocumentSpace", limit=None) if p["name"] == title)


def doc_reader(h, who="wes"):
    """A person who reads the controlled documents (everyone does) and holds none of the SBIR roles."""
    h._create_member(h.member("priya"), {"id": who, "kind": "person", "name": "Wes Reed", "roles": []})
    return h.member(who)


def month_folders(h, period="2026-12") -> dict:
    """The month's folders as the overlay remembers them (the ``sbir_months`` setting): ``{month, topics, proposals, submissions}``,
    each a ``DocumentFolder/<id>``, made when the month's batch is opened."""
    return (h.db.get_setting("sbir_months", {}) or {})[period]


def proposals_folder(h, period="2026-12"):
    """The Proposals folder of the month's folder in the SBIR document space, made with the month's batch."""
    return read(h, month_folders(h, period)["proposals"])


def test_the_batch_and_each_proposal_sit_in_the_document_tree_in_their_month_s_topics_and_proposals_folders(firm):
    proposed(firm)
    lee = firm.member("priya")
    space = space_page(firm)
    sref = ref_of("DocumentSpace", space)
    ref = ref_of("SbirBatch", batches(firm)[0])
    month = month_folders(firm)
    folder = month["proposals"]
    from nova import schema
    assert firm.record_type("SbirBatch").extends == "Document" and firm.record_type("SbirProposal").extends == "Document"
    assert set(firm.tree_types("Document")) == set(firm.tree_types("SbirBatch")) == set(firm.tree_types("SbirProposal")) >= {"SbirBatch", "SbirProposal", "Document", "DocumentFolder"}
    # SBIR Documents / December 2026 / Topics (the batch), Proposals (its proposals), Submissions (their packages)
    assert schema.ref_of(read(firm, month["month"])["owned_by"]) == sref and read(firm, month["month"])["title"] == "December 2026"
    for part, title in (("topics", "Topics"), ("proposals", "Proposals"), ("submissions", "Submissions")):
        rec = read(firm, month[part])
        assert rec["title"] == title and schema.ref_of(rec["parent"]) == schema.ref_of(rec["owned_by"]) == month["month"]
    assert schema.ref_of(read(firm, ref)["parent"]) == schema.ref_of(read(firm, ref)["owned_by"]) == month["topics"]
    for p in proposals(firm):   # each proposal is in the Proposals folder, owned by it, and linked to the batch it was picked from
        assert schema.ref_of(p["parent"]) == schema.ref_of(p["owned_by"]) == folder and schema.ref_of(p["batch"]) == ref
    got = [(d, firm.title(r)) for d, r in firm.tree(lee, "Document")]
    batch_title = "SBIR topics: December 2026"
    assert (0, "December 2026") in got and (0, HANDBOOK) in got                                # the space's top pages
    assert {(1, "Topics"), (1, "Proposals"), (1, "Submissions"), (2, batch_title)} <= set(got)
    assert sorted(firm.title(p) for p in proposals(firm)) == sorted(t for d, t in got if d == 2 and t.startswith("DEMO-"))   # each proposal under its folder
    up = firm.ancestors(lee, pref(firm, "DEMO-C01-01"))   # the way up: the space, the month, then the folder
    assert [r["resourceType"] for r in up] == ["DocumentSpace", "DocumentFolder", "DocumentFolder"]
    assert [r.get("title") for r in up[1:]] == ["December 2026", "Proposals"]
    assert set(firm.owned_directly(sref)) >= {month["month"]}
    assert firm.owner_chain(read(firm, pref(firm, "DEMO-C01-01"))) == [folder, month["month"], sref]
    back = {x["ref"] for x in firm.linked(lee, ref)}   # the batch's page lists its proposals (Linked): the proposals picked from it
    assert {pref(firm, "DEMO-C01-01"), pref(firm, "DEMO-N02-01")} <= back
    # a [[Title]] in a page reaches the batch, and the key names it
    assert firm.mention_ref(firm.record_type("Document"), batch_title) == ref and firm.find_key(lee, "SBIRB-1")["ref"] == ref


def test_a_member_without_an_sbir_role_sees_neither_the_space_nor_the_batch_nor_its_proposals(firm):
    proposed(firm)
    wes, jacob = doc_reader(firm), firm.member("jacob")   # Wes holds nothing, Jacob holds nothing of it: both read the controlled documents
    ref = ref_of("SbirBatch", batches(firm)[0])
    prop = pref(firm, "DEMO-C01-01")
    space = ref_of("DocumentSpace", space_page(firm))
    folder = ref_of("DocumentFolder", proposals_folder(firm))
    for who in (wes, jacob):
<<<<<<< ours
        assert firm.can(who, "viewer", "scheme:documents") and not firm.can(who, "viewer", "scheme:sbir")
=======
        assert firm.allowed(who, "view", ("scheme", "documents")) and not firm.allowed(who, "view", ("scheme", "sbir"))
>>>>>>> theirs
        shown = [r["title"] for _, r in firm.tree(who, "Document")]
        assert not any(t.startswith("SBIR topics") or t.startswith("DEMO-") or t == "Proposals" for t in shown)
        top = [r for d, r in firm.tree(who, "Document") if d == 0]
        assert {r["resourceType"] for r in top} <= {"DocumentFolder", "Document"}   # no SBIR page
        assert firm.children(who, folder) == [] and firm.ancestors(who, prop) == []
        assert firm.find_key(who, "SBIRB-1") is None and firm.find_key(who, "SBIR-1") is None
        assert firm.find_key(firm.member("priya"), "SBIRB-1")["ref"] == ref
        assert not [r for r in firm.search_records(who, "Page", limit=None) if r["resourceType"] in ("SbirBatch", "SbirProposal")]
        assert firm.count_records(who, "Page") == len(firm.search_records(who, "Page", limit=None))
        assert not [x for x in firm.linked(who, space) if x["ref"].startswith("Sbir")]
        assert space not in [f"DocumentSpace/{r['id']}" for r in firm.search_records(who, "DocumentSpace", limit=None)]
        for target in (ref, prop, folder, space):
            with pytest.raises(Denied):
                firm.read_record(who, target)
    for who in ("priya", "daniel", "ethan", "chloe"):    # the lead, a manager and the SMEs reach all of it
        assert firm.read_record(firm.member(who), ref)["id"] and firm.read_record(firm.member(who), space)["name"] == "SBIR Documents"
    assert HANDBOOK in [r["title"] for _, r in firm.tree(wes, "Document")]   # the company's other documents are still theirs, in a space that is open


def test_a_private_space_of_another_kind_stays_private_to_the_sbir_roles(firm):
    """Owner decision D5 (2026-12-10): the SBIR roles reach the SBIR space because that space lists them, not every private space."""
    quality = firm.create_record(firm.member("priya"), "DocumentSpace", {"name": "Quality manual", "private": True, "people": ["jacob", "priya"]})
    ref = ref_of("DocumentSpace", quality)
    for who in ("daniel", "ethan", "chloe", AGENT):   # managers, SMEs and the analyst: no SBIR role is a key to it
        assert firm.reach(firm.member(who)).keeps_from(ref), who
        with pytest.raises(Denied):
            firm.read_record(firm.member(who), ref)
    assert all(firm.read_record(firm.member(who), ref)["name"] == "Quality manual" for who in ("jacob", "priya"))   # the people it lists
    mine = ref_of("DocumentSpace", space_page(firm))
    assert not firm.reach(firm.member("daniel")).keeps_from(mine) and not firm.reach(firm.member(AGENT)).keeps_from(mine)


def test_the_analyst_reaches_the_private_space_and_does_its_batch_and_proposal_work_and_reads_what_is_released(firm):
    ref = proposed(firm)       # the analyst drafted the review and each application, as the engine gave it the work
    agent = firm.member(AGENT)
    prop = pref(firm, "DEMO-C01-01")
    assert run_of(firm, ref, "openteams-sbir-batch")["ctx"]["review"]["by"] == AGENT
    assert run_of(firm, prop, "openteams-sbir-proposal")["ctx"]["draft"]["by"] == AGENT
    assert not firm.reach(agent).keeps_from(ref) and not firm.reach(agent).keeps_from(prop)    # it reaches them (a role of the space's scope)
<<<<<<< ours
    assert firm.can(agent, "viewer", "scheme:documents") and not firm.can(agent, "editor", "scheme:documents")   # it reads, never writes
=======
    assert firm.allowed(agent, "view", ("scheme", "documents")) and not firm.allowed(agent, "edit", ("scheme", "documents"))   # it reads, never writes
>>>>>>> theirs
    assert firm.read_record(agent, ref)["id"]            # the released batch is a company document to it
    # what it is shown as the company's documents: only what is released, never a draft
    released = {d["key"] for d in __import__("nova.sources", fromlist=["x"]).resolve(firm, [{"kind": "type", "type": "Document", "in_use": True}])}
    assert any(k.startswith(ref + "#") for k in released) and not any(k.startswith(prop + "#") for k in released)   # the batch is released; its proposals are drafts


def test_an_agent_other_than_the_analyst_cannot_reach_the_private_space(firm):
    proposed(firm)
    firm._create_member(firm.member("priya"), {"id": "other-agent", "kind": "agent", "name": "Other agent", "sponsor": "priya", "roles": ["document-author"],
                                               "profile": {"model": "standin", "max_risk": "low", "skills": []}})
    other = firm.member("other-agent")
    ref = ref_of("SbirBatch", batches(firm)[0])
    prop = pref(firm, "DEMO-C01-01")
    space = ref_of("DocumentSpace", space_page(firm))
<<<<<<< ours
    assert firm.can(other, "viewer", "scheme:documents")              # it reads the controlled documents, as any holder of the role does
=======
    assert firm.allowed(other, "view", ("scheme", "documents"))              # it reads the controlled documents, as any holder of the role does
>>>>>>> theirs
    assert firm.reach(other).keeps_from(ref) and firm.reach(other).keeps_from(prop) and firm.reach(other).keeps_from(space)
    for target in (ref, prop, space):
        with pytest.raises(Denied):
            firm.read_record(other, target)
    assert not [r for r in firm.search_records(other, "Page", limit=None) if r["resourceType"] in ("SbirBatch", "SbirProposal")]
    with pytest.raises(Denied):   # nor may it be given the analyst's role: only a web agent the overlay lists holds it
        firm.set_roles(firm.member("sophie"), "other-agent", ["document-author", "sbir-analyst"])


HOME = {"id": "test-pages-home", "title": "Pages", "widget": [
    {"kind": "tree", "title": "Spaces and pages", "type": "Document", "every_kind": True,
     "where": "record.status != 'archived'", "columns": ["status"]},
    {"kind": "table", "title": "Recently changed", "type": "Document", "every_kind": True,
     "where": "record.status != 'archived'", "limit": 10,
     "columns": [{"label": "Page", "path": "title"}, {"label": "Status", "path": "status"},
                 {"label": "Changed", "path": "meta.lastUpdated"}]}]}


def home(h):
    """A written view of two every_kind widgets over the document spaces' tree."""
    from nova import views as viewmod
    return viewmod.parse(viewmod.to_text(HOME), h)


def home_widgets(h, who):
    """The home view's widgets as the reader sees them, by title."""
    from nova import views as viewmod
    return {w["title"]: w for w in viewmod.compute(h, who, home(h))}


def test_the_home_view_lists_every_kind_of_page_the_reader_may_read_each_marked_with_its_kind(firm, web):
    proposed(firm)
    lee, wes = firm.member("priya"), doc_reader(firm)
    assert firm.check_view(home(firm)) == []
    batch_titles = {b["title"] for b in batches(firm)}
    for who in (lee, wes):
        w = home_widgets(firm, who)
        tree, recent = w["Spaces and pages"], w["Recently changed"]
        shown = [r["title"] for _, r in tree["tree"]]
        assert tree["total"] == len(tree["tree"]) and set(r["title"] for r in recent["rows"]) <= set(shown)
        assert HANDBOOK in shown
        if who is lee:
            assert batch_titles <= set(shown) and {p["title"] for p in proposals(firm)} <= set(shown)
            assert {r["resourceType"] for _, r in tree["tree"]} == {"SbirBatch", "SbirProposal", "Document", "DocumentFolder"}
        else:                                  # a reader of documents only: no SBIR page in the tree, the count or the list
            assert not (batch_titles & set(shown)) and {r["resourceType"] for _, r in tree["tree"]} <= {"DocumentFolder", "Document"}
            assert {r["resourceType"] for r in recent["rows"]} <= {"DocumentFolder", "Document"}
    tok = token(firm, "priya")
    page = call(web, "GET", "/views/base-page-tree", tok)[1]
    assert page.count('<span class="kind-badge">SBIR batch</span>') >= 1 and "SBIR topics: December 2026" in page
    assert '<span class="kind-badge">SBIR proposal</span>' in page
    only = call(web, "GET", "/views/base-page-tree", token(firm, "wes"))[1]
    assert "SBIR topics" not in only and 'kind-badge">SBIR' not in only and "DEMO-" not in only and "SBIRB" not in only


def test_the_search_finds_every_kind_of_page_the_reader_may_read(firm, web):
    proposed(firm)
    doc_reader(firm)
    lee_tok, wes_tok = token(firm, "priya"), token(firm, "wes")
    page = call(web, "GET", "/records/Document?q=December", lee_tok)[1]
    assert "SBIR topics: December 2026" in page and "SBIR batch" in page and "No controlled documents match" not in page
    both = call(web, "GET", "/records/Document?q=handbook", lee_tok)[1]
    assert HANDBOOK in both
    found = call(web, "GET", "/records/Document?q=DEMO", lee_tok)[1]
    assert all(p["title"] in found for p in proposals(firm)) and found.count("SBIR proposal") >= 2
    for q in ("December", "SBIR topics", "DEMO"):
        got = call(web, "GET", f"/records/Document?q={q.replace(' ', '+')}", wes_tok)[1]
        assert "/records/SbirBatch/" not in got and "/records/SbirProposal/" not in got and "SBIRB" not in got
    assert "No controlled documents match" in call(web, "GET", "/records/Document?q=December", wes_tok)[1]
    assert HANDBOOK in call(web, "GET", "/records/Document?q=handbook", wes_tok)[1]
    # the list as it was without words: the controlled documents, the batches and proposals among them (the bare address is the tree, as a record's page has it)
    listed = call(web, "GET", "/records/Document?as=list", lee_tok)[1]
    assert "<table" in listed and "SBIR topics" in listed[listed.index('<main id="main"'):]
    only = call(web, "GET", "/records/Document?as=list", wes_tok)[1]
    assert "<table" in only and "SBIR topics" not in only[only.index('<main id="main"'):]   # none of it in the list of one who holds no SBIR role


def test_a_tree_item_says_its_full_title_and_where_it_stands_to_whoever_may_read_it(firm, web):
    proposed(firm)
    doc_reader(firm)
    space = "DocumentSpace/" + space_page(firm)["id"]
    open_space = "DocumentSpace/" + space_page(firm, COMPANY)["id"]
    lee_tok, wes_tok = token(firm, "priya"), token(firm, "wes")
    page = call(web, "GET", f"/records/{space}", lee_tok)[1]
    for b in batches(firm):
        state = firm.record_type("SbirBatch").state_label(b["status"])
        assert f'{b["title"]} ({state})' in page and f'title="{firm.key_shown(b)} {b["title"]} ({state})' in page   # in the page's tree
    assert re.search(r'title="[^"]*Team handbook \(Draft\)', call(web, "GET", f"/records/{open_space}", lee_tok)[1])
    prop = proposals(firm)[0]
    assert f'{firm.title(prop)} (' in call(web, "GET", f"/records/SbirBatch/{batches(firm)[-1]['id']}", lee_tok)[1]
    only = call(web, "GET", f"/records/{open_space}", wes_tok)[1]
    assert re.search(r'title="[^"]*Team handbook \(Draft\)', only)
    assert "SBIR topics" not in only and "DEMO-" not in only
    assert "SBIR topics" not in call(web, "GET", f"/records/{space}", wes_tok)[1]   # the private space itself is not his to open


def test_every_kind_is_for_a_widget_of_records_of_a_type_in_a_tree_of_kinds(firm):
    from nova import views as viewmod
    says = lambda **kw: (lambda one, wrong: wrong or firm.check_view(viewmod.View(id="t", title="T", widgets=[one])))(  # noqa: E731
        *viewmod.widget({"kind": "table", "type": "Document", **kw}, 0))
    assert says(every_kind=True) == [] and says() == []
    assert "every_kind is true or false" in says(every_kind="yes")[0]
    other = next(t for t in firm.record_types() if firm.record_type(t).extends is None and not firm.record_type(t).abstract
                 and t not in ("Document", "SbirBatch", "SbirProposal") and firm.record_type(t).fields)
    assert "is in no tree of kinds" in says(type=other, every_kind=True)[0]


def test_the_space_is_made_when_it_is_missing_as_a_document_space(firm):
    settings_with(firm, space="SBIR files")
    assert not [p for p in firm.records.search("DocumentSpace", limit=None) if p["name"] == "SBIR files"]
    ref = opened(firm)
    space = space_page(firm, "SBIR files")
    assert "A folder for each month" in space["description"] and "SBIR roles" in space["description"]
    from nova import schema
    assert firm.owner_chain(read(firm, ref)) == [month_folders(firm)["topics"], month_folders(firm)["month"], ref_of("DocumentSpace", space)]
    assert read(firm, ref)["title"] == "SBIR topics: December 2026"
    # found again next time, never made twice
    firm.engine._now = datetime(2027, 1, 1, 9, 0)
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    assert len([p for p in firm.records.search("DocumentSpace", limit=None) if p["name"] == "SBIR files"]) == 1
    second = [b for b in batches(firm) if b["period"] == "2027-01"][0]
    assert second["title"] == "SBIR topics: January 2027" and schema.ref_of(second["owned_by"]) == month_folders(firm, "2027-01")["topics"]
    assert read(firm, month_folders(firm, "2027-01")["month"])["title"] == "January 2027"
    assert firm.owner_chain(second)[-1] == ref_of("DocumentSpace", space)


def test_the_space_is_found_by_its_key_too(firm):
    key = firm.key_of(ref_of("DocumentSpace", space_page(firm)))
    settings_with(firm, space=key)
    ref = opened(firm)
    assert firm.owner_chain(read(firm, ref))[-1] == ref_of("DocumentSpace", space_page(firm))
    assert len([p for p in firm.records.search("DocumentSpace", limit=None) if p["name"] == "SBIR Documents"]) == 1


def test_the_batch_s_topics_are_in_its_word_document_from_keeping_to_assigning_and_its_text_is_never_a_body(firm, web):
    ref = reviewed(firm)
    rt, tok = firm.record_type("SbirBatch"), token(firm, "priya")
    shows = lambda name: schema.shows(rt, rt.field(name), read(firm, ref))   # noqa: E731
    assert rt.field("workbook") is None and shows("topics") is False and shows("file") is True and shows("body") is False
    assert ".xlsx" not in call(web, "GET", f"/records/{ref}", tok)[1]
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    assert shows("topics") is False and shows("body") is False
    assert read(firm, ref)["topics"] and read(firm, ref)["topic_count"] == len(read(firm, ref)["topics"])
    after = call(web, "GET", f"/records/{ref}", tok)[1]
    assert ".xlsx" not in after and "Assign the topics" in after and ">New topics<" not in after


@pytest.mark.parametrize("path", ["accepted", "rejected", "withdrawn"])
def test_a_proposal_that_reaches_a_final_state_is_sealed_with_its_word_document(firm, path):
    from nova.integrations.wopi import Wopi
    proposed(firm)
    ref = keep_application(firm, "DEMO-C01-01")
    kim = firm.member("ethan")
    assert Wopi(firm, None).may_edit(kim, read(firm, ref), "file")             # the SME edits it in Collabora while it is a draft
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "sme", "to-management", assign={"openteams-sbir-proposal/manage": "daniel"})
    assert not Wopi(firm, None).may_edit(kim, read(firm, ref), "file")         # in review, the words are only read
    if path == "withdrawn":
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "withdraw-mgmt", reason="Not this year.")
    else:
        decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
        decide(firm, "ethan", ref, "openteams-sbir-proposal", "answer", {"accepted": "accept", "rejected": "reject"}[path], result_on="2027-02-01")
    got = read(firm, ref)
    assert got["status"] == ("discarded" if path == "withdrawn" else "released") and got.get("result") == {"accepted": "selected", "rejected": "not-selected"}.get(path)
    assert refused(lambda: edit_file(firm, ref, "And more.", by="ethan"), Exception)
    assert read(firm, ref)["file"] == got["file"] and not Wopi(firm, None).may_edit(kim, got, "file")


def test_the_words_on_screen_are_the_video_script_s_and_the_statuses_read_as_the_owner_says(firm):
    def flow(wid):
        doc = defs.meaning(OVERLAY / "workflows" / wid)
        edges = {e["id"]: e for e in doc["edge"]}
        works = {w["id"]: w for st in doc["state"] for w in st.get("work", [])}
        return edges, {e: [d["title"] for d in x.get("do", [])] for e, x in edges.items()}, works
    edges, dos, works = flow("openteams-sbir-batch")
    assert [edges[e]["label"] for e in ("keep", "keep-again")] == ["Keep it", "Keep it"]
    table = "Write the month's topics as a table in the batch's Word document"
    assert dos["keep"] == dos["keep-again"] == ["Say in the Word document who kept the review, and give each topic the analyst's fit and reason",
                                                 f"{table}, with the analyst's fit, recommendation and reason"]
    assert dos["drop"] == dos["drop-again"] == ["Make the batch's Word document the month's topics, in place of the review", table]
    assert dos["drafted"] == ["Write the draft review into the batch's Word document"]
    assert dos["redrafted"] == ["Write the second draft review into the batch's Word document, in place of the first"]
    assert works["assign"]["title"] == "Assign the topics in the batch's Word document, then accept the batch"
    assert dos["accept"] == ["Read who each topic is assigned to from the table in the batch's Word document", ACCEPT_MAKES,
                             "Write each proposal's key into the table", "Say what the batch came to", "Put the month's summary into the batch's Word document: "
                             "what the analyst recommended, what the lead kept, and who was given which topic"]
    assert works["look"]["title"] == "Read the review, then keep it, ask for another draft, or drop it"
    assert edges["redraft"]["label"] == "Ask for another draft" and edges["drop"]["label"] == "Drop it" and edges["accept"]["label"] == "Accept the batch"
    edges, dos, works = flow("openteams-sbir-proposal")
    assert [edges[e]["label"] for e in ("keep", "keep-again")] == ["Keep it", "Keep it"]
    assert dos["keep"] == dos["keep-again"] == ["Say in the Word document who kept the draft"]
    assert dos["drop"] == dos["drop-again"] == ["Make the proposal's Word document an outline to write in, in place of the draft"]
    assert dos["drafted"] == ["Write the draft into the proposal's Word document"]
    assert works["read"]["title"] == "Read the draft application, then keep it, ask for another draft, or drop it"
    assert works["sme"]["title"] == "Write the proposal's package, then send it to management" and edges["to-management"]["label"] == "Send to management"
    assert works["manage"]["title"] == "Review the proposal for management, then submit it or send it back"
    assert edges["send-back"]["label"] == "Send back to the SME" and dos["send-back"][0] == "Write the note as a comment on the proposal"
    assert edges["submitted"]["label"] == "Submit it to the agency" and works["answer"]["title"] == "Record the result when the agency tells you"
    assert [edges[e]["label"] for e in ("accept", "reject")] == ["Selected for award", "Not selected"]
    assert all(dos[e][-2:] == ["Withdraw its document package and close the work on it", "Tell the lead it was withdrawn"]
               for e in ("withdraw-draft", "withdraw-again", "withdraw-sme", "withdraw-mgmt", "withdraw-submitted"))
    def stops(wid, ids):
        labels = {st["id"]: st["label"] for st in defs.meaning(OVERLAY / "workflows" / wid)["state"]}
        return [labels[i] for i in ids]
    assert stops("openteams-sbir-proposal", ["open", "redrafting", "sme-review", "review", "released", "selected", "not-selected", "discarded"]) == [
        "Drafting", "Being redrafted", "SME review", "Management review", "Submitted", "Selected for award", "Not selected", "Withdrawn"]
    assert stops("openteams-sbir-batch", ["pending", "drafting", "redrafting", "to-load", "under-review", "released"]) == [
        "Collecting topics", "Being reviewed", "Being redrafted", "Waiting for the export", "Assigning topics", "Released"]
    assert firm.record_type("SbirProposal").field("file")["label"] == "Application" and firm.record_type("SbirBatch").field("file")["label"] == "Topics, summary and review"
    assert firm.record_type("SbirBatch").field("keeper")["label"] == "Owner"


# ------------------------------------------------------------------------------- change control of the overlay's own work
def test_a_changed_sbir_workflow_and_script_go_through_the_overlay_s_review_and_upgrade(tmp_path, monkeypatch):
    """The workflows, types and clock work are the organization's own (no module brings them): a change on disk to a workflow is
    proposed by the overlay's upgrade, for a second policy owner to approve, and a change to a script is not run until it is reviewed."""
    import shutil
    from nova.hub import Hub
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.delenv(web_access.ENV, raising=False)
    copy = tmp_path / "overlays" / "openteams"
    shutil.copytree(OVERLAY, copy, ignore=shutil.ignore_patterns("__pycache__"))
    state = tmp_path / "state"
    hub = Hub(state, pack=str(copy))
    hub.install(str(copy))
    assert hub.pack_problem is None and "openteams.sbir-collect" in hub.pack.ticks and [o["id"] for o in hub.overlay_overrides()] == ["DocumentSpace"]
    assert hub._active_row("workflow", "openteams-sbir-monthly") and hub._owner_of("workflow", "openteams-sbir-monthly") == ""
    defs.edit(copy / "workflows" / "openteams-sbir-monthly", lambda d: d.update(title="Open each month's SBIR batch"))
    (copy / "scripts" / "sbir_tell.py").write_text((copy / "scripts" / "sbir_tell.py").read_text() + "\n# reviewed change\n")
    again = Hub(state)
    assert again.pack_problem and "scripts/" in again.pack_problem and "openteams.sbir-tell" not in again.pack.actions
    st = again.overlay_scripts_status()
    assert st["changed"] and "scripts/sbir_tell.py" in st["files"] and not st["running"]
    owners = [m["id"] for m in again.members("person") if again.is_policy_owner(m)]
    with pytest.raises(Denied, match="has not been reviewed by another"):
        again.upgrade_pack(again.member(owners[1]))
    again.review_pack(again.member(owners[0]))
    out = again.upgrade_pack(again.member(owners[1]))
    assert {(d["kind"], d["id"]) for d in out["proposed"]} == {("workflow", "openteams-sbir-monthly")}   # proposed, for the other owner to approve
    after = Hub(state)
    assert after.pack_problem is None and "openteams.sbir-tell" in after.pack.actions


# ------------------------------------------------------------------------------------ what the shipped overlay is
def test_the_shipped_overlay_is_document_control_its_sbir_work_and_its_agencies_only():
    """This organization requires document control (dms) and nothing else, no connector: it is in for the analyst's search
    of the controlled documents in force."""
    pack = packmod.load("openteams")
    assert pack.requires == ["dms"] and [m.id for m in pack.modules] == ["dms"] and pack.connectors == [] and pack.connector_settings == {}
    assert pack.subjects == [] and pack.subject == {}   # its work is about no one kind of thing: Agency is a plain type with a sidebar entry
    assert "Agency" in pack.organization["shortcuts"]
    types = {t for part in pack.all_parts() for t in part.type_sources}
    assert {"Agency", "SbirBatch", "SbirProposal", "DocumentSpace"} <= types and "WikiPage" not in types
    assert sorted(a["id"] for a in pack.members if a.get("kind") == "agent") == ["sbir-analyst"]
    assert pack.internet["agents"] == ["sbir-analyst"] and pack.internet["mcp"] == [] and pack.internet["search"] == {"provider": "none"}
    assert sorted(f.name for f in (OVERLAY / "skills").iterdir()) == ["openteams-sbir-application.json", "openteams-sbir-review.json"]


def test_the_demo_makes_an_agency_for_each_the_settings_list_and_a_proposal_links_to_its_agency():
    monkeypatch_env = pytest.MonkeyPatch()
    monkeypatch_env.setenv("NOVA_SECRET", "test-secret")
    try:
        h = snapshot_hub("openteams:sbir-demo", "openteams", lambda x: x.install("openteams", demo=True))
    finally:
        monkeypatch_env.undo()
    agencies = {a["identifier"]: a for a in h.records.search("Agency", limit=None)}
    assert sorted(agencies) == ["DOE", "NASA", "NSF"] and agencies["DOE"]["name"] == "Department of Energy"
    assert h.key_of(f"Agency/{agencies['DOE']['id']}").startswith("AGY-") and agencies["DOE"]["responsible"] == "priya"
    lib = _lib(h)
    doe = f"Agency/{agencies['DOE']['id']}"
    assert lib.assign.find_agency(h, "Department of Energy") == doe and lib.assign.find_agency(h, " doe ") == doe
    assert lib.assign.find_agency(h, "Some other agency") is None and lib.assign.find_agency(h, "") is None   # blank, never made up


def test_the_agencies_asked_for_topics_are_the_agency_records_not_retired_and_one_may_be_retired(firm):
    h = firm
    cf = h._lib.config
    me = {"id": "pack:openteams-sbir", "kind": "automation", "name": "Demo", "status": "active"}
    assert cf.followed(h, ["DOE"]) == ["DOE"]                                      # no Agency record yet: the setting is all there is
    doe = h.create_record(me, "Agency", {"name": "Department of Energy", "identifier": "DOE", "responsible": "priya"})
    nsf = h.create_record(me, "Agency", {"name": "National Science Foundation", "identifier": "NSF", "responsible": "priya"})
    assert cf.followed(h, ["NASA"]) == ["DOE", "NSF"]                              # the records lead, the setting is not read
    assert cf.settings(h)["agencies"] == ["DOE", "NSF"]
    h.update_record(me, f"Agency/{nsf['id']}", {"retired": True})
    assert cf.followed(h, []) == ["DOE"]                                           # a retired agency is not asked
    h.update_record(me, f"Agency/{doe['id']}", {"retired": True})
    with pytest.raises(ValueError) as e:
        cf.followed(h, [])
    assert "Every agency is retired" in str(e.value)


def test_the_stand_in_makes_topics_only_for_the_agencies_followed(firm):
    me = {"id": "pack:openteams-sbir", "kind": "automation", "name": "Demo", "status": "active"}
    firm.create_record(me, "Agency", {"name": "Department of Energy", "identifier": "DOE", "responsible": "priya"})
    ref = opened(firm)
    agencies = {r.get("agency") for r in read(firm, ref)["topics"]}
    assert agencies == {"Department of Energy"}, agencies


def test_a_hosted_model_the_server_does_not_allow_is_refused_in_words_with_no_setting_name():
    from nova import models
    with pytest.raises(models.NotAllowed) as e:
        models.ModelGateway(None, allow_external=False).backend("anthropic/claude-sonnet-5-5", {"id": "sbir-analyst"})
    assert "NOVA_ALLOW_EXTERNAL_MODELS" not in str(e.value) and "off the premises" in str(e.value) and "whoever looks after the server" in str(e.value)


def test_the_stand_in_follows_the_agencies_the_settings_list_when_the_organization_has_no_agency_records_yet(firm):
    settings_with(firm, agencies=["NSF"])
    ref = opened(firm)
    assert {r.get("agency") for r in read(firm, ref)["topics"]} == {"National Science Foundation"}
    assert read(firm, ref)["narrowed_to"].startswith("Agencies: NSF")


def test_the_month_s_space_and_folders_take_the_names_the_settings_give_and_the_demo_makes_no_second_space(firm):
    settings_with(firm, space="Grant files", topics_folder="Ideas", proposals_folder="Bids", submissions_folder="Packs")
    firm.pack.scripts.sbir_demo.ensure_document_space(firm, firm.member("priya"))
    ref = opened(firm)
    names = [s["name"] for s in firm.records.search("DocumentSpace", limit=None)]
    assert names.count("Grant files") == 1 and names.count("SBIR Documents") == 1   # the demo found the space the settings name
    assert read(firm, month_folders(firm)["topics"])["title"] == "Ideas"
    assert read(firm, month_folders(firm)["proposals"])["title"] == "Bids"
    assert read(firm, month_folders(firm)["submissions"])["title"] == "Packs"
    assert read(firm, ref)["parent"]["reference"] == month_folders(firm)["topics"]
    assert read(firm, month_folders(firm)["month"])["owned_by"]["reference"] == ref_of("DocumentSpace", space_page(firm, "Grant files"))


def test_the_names_the_settings_leave_out_are_the_defaults_and_the_lead_is_the_one_who_holds_the_role(firm):
    settings_with(firm, lead="", space="", topics_folder="", proposals_folder="", submissions_folder="")
    cfg = firm._lib.config.settings(firm)
    assert cfg["space"] == "SBIR Documents" and cfg["lead"] == ""
    assert cfg["folders"] == {"topics": "Topics", "proposals": "Proposals", "submissions": "Submissions"}
    ref = opened(firm)
    assert read(firm, ref)["keeper"] == "priya"   # nobody is named: the one lead there is


def test_a_hosted_model_the_organization_has_not_listed_or_has_no_key_is_refused_with_no_setting_or_file_syntax():
    from nova import models
    gateway = models.ModelGateway(None, allow_external=True)
    with pytest.raises(models.NotAllowed) as e:
        gateway.backend("anthropic/claude-sonnet-5-5", {"id": "sbir-analyst", "name": "SBIR analyst agent"})
    said = str(e.value)
    assert "SBIR analyst agent" in said and "Settings, hosted models" in said and "[[" not in said and "sbir-analyst" not in said
    gateway.backends["anthropic"].api_key = ""
    gateway.hosted = lambda agent=None: {"anthropic/claude-sonnet-5-5": {"provider": "Anthropic", "region": "us"}}
    with pytest.raises(models.NotReady) as e:
        gateway.backend("anthropic/claude-sonnet-5-5", {"id": "sbir-analyst"})
    assert "ANTHROPIC_API_KEY" not in str(e.value) and "whoever looks after the server" in str(e.value)


def test_a_proposal_carries_its_agency_when_the_topic_names_one_the_organization_keeps(firm):
    h = firm
    me = {"id": "pack:openteams-sbir", "kind": "automation", "name": "Demo", "status": "active"}
    doe = h.create_record(me, "Agency", {"name": "Department of Energy", "identifier": "DOE", "responsible": "priya"})
    nsf = h.create_record(me, "Agency", {"name": "National Science Foundation", "identifier": "NSF", "responsible": "priya"})
    h.create_record(me, "Agency", {"name": "National Aeronautics and Space Administration", "identifier": "NASA", "responsible": "priya"})
    ref = kept(h)                                  # the agencies followed are its Agency records: the topics of all three are in the batch
    h.update_record(me, f"Agency/{nsf['id']}", {**read(h, f"Agency/{nsf['id']}"), "name": "National Science Board", "identifier": "NSB"})   # the NSF is no longer one it keeps
    assign_topics(h, ref, {"DEMO-C01-01": "ethan", "DEMO-N02-01": "chloe"})
    accept(h, ref)
    run_all_local(h, log=quiet)
    one, two = proposal(h, "DEMO-C01-01"), proposal(h, "DEMO-N02-01")
    assert one["agency"] == "Department of Energy" and one["agency_record"] == {"reference": f"Agency/{doe['id']}"}
    assert two["agency"] != "Department of Energy" and not two.get("agency_record")    # the NSF is not kept here: left blank


# ---- the sidebar's Views: each thing once

def test_the_sidebar_s_views_are_the_modules_and_the_overlay_s_and_no_generated_view_repeats_one(firm, web):
    """Rule: a generated view (a list of a type, the outline of a family of pages) is left out of the sidebar where a
    written view the person sees already shows its type, and the outline of a family is never listed (a record page's
    navigator column is it); a left-out view still opens by its address and by its id."""
    from nova.web.server import App
    assert "dms" in firm.installed_modules()      # the overlay brings document control
    app = App(firm, dev=False)
    lee = firm.member("priya")
    assert [v.title for v in app._sidebar_views(lee)] == ["Documents", "SBIR batches", "SBIR proposals"]
    listed = {v.id for v in firm.views_for(lee)}      # the views a person has, before the sidebar leaves any out
    shown = {v.id for v in app._sidebar_views(lee)}
    for left_out in ("base-sbirbatch-list", "base-sbirproposal-list", "base-page-tree", "base-document-list"):      # documents hang under their space: its page browses them
        assert left_out in listed and left_out not in shown and firm.view(left_out).generated
    # someone with none of the SBIR roles is not offered the generated SBIR lists (the written views are for those roles)
    firm._create_member(lee, {"id": "olivia2", "kind": "person", "name": "Olivia Two", "roles": ["director"]})
    outsider = {v.title for v in app._sidebar_views(firm.member("olivia2"))}
    assert not {"SBIR batches", "SBIR proposals"} & outsider
    tok = token(firm, "priya")
    assert call(web, "GET", "/views/base-page-tree", tok)[0] == 200
    side = call(web, "GET", "/", tok)[1]
    assert 'href="/views/dms-documents"' in side and 'href="/views/base-page-tree"' not in side
    # this organization leaves training out of document control: no Training view, and no list of training records either
    assert "dms-training" not in side and "trainingrecord" not in side.lower() and "Training" not in side
    assert firm.view("dms-training") is None and firm.view("base-trainingrecord-list") is None
    assert 'href="/records/DocumentSpace"' in side and 'href="/records/Document"' not in side    # one entry for the documents: its spaces
    assert call(web, "GET", "/records/Document", tok)[0] == 200 and call(web, "GET", "/views/base-document-list", tok)[0] == 200


def test_the_accept_dialog_says_what_the_move_makes_and_a_submitted_form_says_it_is_working(firm, web):
    """F12: the lead is told, before accepting, what the move makes (a proposal for each assigned topic, each with its documents
    from the released template, each given to its assignee); and the dialog's button says it is working once pressed."""
    from nova.web.assets import JS
    ref = kept(firm)
    run = run_of(firm, ref, "openteams-sbir-batch", status="running")
    code, page = call(web, "GET", f"/items/{item_for(firm, run, 'assign')}/decide?outcome=accept", token(firm, "priya"))
    assert code == 200
    assert "What follows" in page and "Make a proposal for each topic assigned in the table of the batch's Word document" in html.unescape(page)
    assert "copy of the released submission template" in page and "documents, given to its assignee" in page
    assert "function sayWorking" in JS and "Working…" in JS and "aria-busy" in JS


# ------------------------------------------------------------------------------------------------------- starting it by hand
def _start_by_hand(web, firm, who, wid):
    """POST the start form as a browser's dialog would; the address the person is sent to (a 303's Location), or the code."""
    import urllib.error
    import urllib.parse
    import urllib.request
    from test_web import opener
    req = urllib.request.Request(web + "/start", method="POST", data=urllib.parse.urlencode({"_workflow": wid}).encode(),
                                 headers={"Authorization": f"Bearer {token(firm, who)}", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with opener.open(req) as r:
            return r.status, ""
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location", "")


def test_starting_the_monthly_check_by_hand_lands_on_the_batch_it_opened_and_the_dialog_says_what_start_does(firm, web):
    from test_web import call
    firm.engine._now = NOON
    code, dialog = call(web, "GET", "/start/openteams-sbir-monthly", token(firm, "priya"))
    assert code == 200
    first = re.search(r'<p class="muted">(.*?)</p>', dialog, re.S).group(1)
    assert first == "Opens this month&#x27;s batch of new solicitation topics for review, unless it is already open. The clock also does this on the first of each month."
    code, where = _start_by_hand(web, firm, "priya", "openteams-sbir-monthly")
    (b,) = batches(firm)
    assert code == 303 and where == f"/records/SbirBatch/{b['id']}"        # the batch's page (no prefix: the gateway adds it), not the run's
    # it is the one record the run's actions named: with two named (or none), the run's own page is where they go
    app, priya = App(firm, dev=False), firm.member("priya")
    run = next(r for r in firm.engine.runs(limit=20) if r["workflow_id"] == "openteams-sbir-monthly")
    wf = firm.workflow("openteams-sbir-monthly")[0]
    assert app._opened_href(priya, wf, run) == f"/records/SbirBatch/{b['id']}"
    ctx = firm.db.runs.get(run["id"])["ctx"]
    firm.db.runs.set(run["id"], {"ctx": {**ctx, "open": {**ctx["open"], "other": "SbirProposal/abc123"}}})
    assert app._opened_href(priya, wf, run) is None
    firm.db.runs.set(run["id"], {"ctx": {**ctx, "open": {"summary": "Nothing was made."}}})
    assert app._opened_href(priya, wf, run) is None


# ------------------------------------------------------------------------------ the package is released with the proposal
def test_submitting_a_proposal_asks_for_the_confirmation_and_a_controller_and_it_is_submitted_once_its_package_is_released(firm):
    from nova import schema
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    docs = [f"Document/{d['id']}" for d in firm.records.search("Document", limit=None) if schema.ref_of(d.get("owned_by") or {}) == pkg]
    assert docs and read(firm, pkg)["status"] == "drafting" and all(read(firm, d)["status"] == "draft" for d in docs)
    wf = "openteams-sbir-proposal"
    run = run_of(firm, ref, wf, status="running")
    gate = item_for(firm, run, "manage")
    assert refused(lambda: firm.engine.decide(firm.member("daniel"), gate, "submitted", ""))                          # the portal's confirmation is asked for
    firm.engine.decide(firm.member("daniel"), gate, "submitted", "CONF-DEMO-1", assign={f"{wf}/take": "priya"})
    p = read(firm, ref)
    assert p["status"] == "review" and stop(firm, ref) == "to-controller" and p["confirmation"] == "CONF-DEMO-1" and not p.get("submitted_on")   # not Submitted yet
    assert read(firm, pkg)["status"] == "drafting"
    take = firm.db.items.get(item_for(firm, run_of(firm, ref, wf, status="running"), "take"))
    assert take["assignee"] == "priya"                                                                              # the controller picked by name
    assert refused(lambda: decide(firm, "chloe", ref, wf, "take", "taken"), Exception)                                 # another SME is no controller
    decide(firm, "priya", ref, wf, "take", "taken")
    assert read(firm, pkg)["status"] == "review" and read(firm, pkg)["approver"] == "priya" and stop(firm, ref) == "package-review"
    assert said_by_proposal(firm, ref, "release-package").startswith("Sent the proposal's package")
    approve = firm.db.items.get(item_for(firm, run_of(firm, pkg, "dms-package", status="running"), "approve"))
    assert approve["assignee"] == "priya"                                                                           # its approval is the picked controller's
    assert read(firm, ref)["status"] == "review"                                                                    # still not Submitted: its package is not released
    firm.engine.decide(firm.member("priya"), approve["id"], "approve", "Looks complete.")
    assert read(firm, pkg)["status"] == "released" and all(read(firm, d)["status"] == "released" for d in docs)
    p = read(firm, ref)
    assert p["status"] == "released" and stop(firm, ref) == "released" and p["submitted_on"] == firm.engine.now().date().isoformat()   # Submitted by its package's release
    assert signed_meanings(firm, ref)[-1][0] == "daniel" and "approve this proposal" in signed_meanings(firm, ref)[-1][1]


def said_by_proposal(h, ref: str, step: str) -> str:
    got = [e["data"]["output"]["summary"] for e in h.db.events.find({"run_id": run_of(h, ref, "openteams-sbir-proposal")["id"], "action": "action.ran"})
           if e["data"].get("step") == step]
    assert got, f"{step} did not run"
    return got[0]


def test_a_proposal_with_no_package_is_still_submitted_and_says_nothing_was_sent(firm):
    """Released at submission all the same, and said on its page: a comment by the manager who submitted it, naming its SME, as a
    note sent back is (the answer alone was seen by nobody)."""
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    assert not read(firm, ref).get("package") and not comments_on(firm, ref)
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    assert read(firm, ref)["status"] == "released" and read(firm, ref)["submitted_on"]
    assert said_by_proposal(firm, ref, "no-package").startswith("The proposal has no package of documents")
    (c,) = comments_on(firm, ref)
    assert c["by"] == "daniel" and c["mentions"] == ["ethan"]
    assert c["body"] == ("Submitted and released without its documents: The proposal has no package of documents: nothing was sent for "
                         "release with it. @ethan")
    from nova.live import live_of
    for who in ("daniel", "ethan"):                                       # both see it on the proposal's page
        assert [x["id"] for x in live_of(firm).comments(firm.member(who), ref)] == [c["id"]]
    assert firm.db.events.find_one({"action": "mention.created", "subject": ref, "data.who": "ethan"})   # and the SME is told


def test_a_proposal_whose_package_is_sent_has_no_note_on_its_page(firm):
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    submit(firm, ref)
    assert said_by_proposal(firm, ref, "release-package").startswith("Sent the proposal's package") and not comments_on(firm, ref)


# --------------------------------------------------------------------------------- released records are final, withdrawals discard
def test_a_released_batch_and_a_released_proposal_are_never_revised_retired_or_discarded_by_hand(firm):
    ref = proposed(firm, ("DEMO-C01-01",), ("ethan",))
    lee = firm.member("priya")
    assert read(firm, ref)["status"] == "released"
    for to in ("review", "draft", "retiring", "discarded", "superseded"):          # the batch, released with the lead's signature
        assert refused(lambda to=to: firm.update_record(lee, ref, {"status": to}), Exception), to
    assert read(firm, ref)["status"] == "released"
    prop = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", prop, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    for to in ("draft", "review", "retiring", "discarded", "superseded"):
        assert refused(lambda to=to: firm.update_record(lee, prop, {"status": to}), Exception), to
    assert read(firm, prop)["status"] == "released"


def test_a_hand_discard_of_a_proposal_in_the_middle_of_its_run_is_refused_because_a_withdrawal_is_a_decision_with_a_reason(firm):
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = pref(firm, "DEMO-C01-01")
    ethan = firm.member("ethan")
    assert refused(lambda: firm.update_record(ethan, ref, {"status": "discarded"}), Exception)       # no reason: refused
    assert read(firm, ref)["status"] == "draft" and run_of(firm, ref, "openteams-sbir-proposal")["status"] == "running"
    assert refused(lambda: firm.update_record(ethan, ref, {"withdrawn_reason": "Not for us."}), Exception)   # the reason is the workflow's to write
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not for us.")      # the way to withdraw: a decision
    assert read(firm, ref)["status"] == "discarded" and read(firm, ref)["discarded_because"] == "Not for us."


def test_withdrawing_with_a_reason_of_only_spaces_is_refused_before_anything_runs(firm):
    """The move to discarded needs a reason, and the edge writes it from the answer: spaces say nothing, so the dialog
    refuses it in words, and none of the edge's automations (the note in the Word file, the package, telling the lead)
    has run: the proposal is where it was and the run is not stuck."""
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = pref(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    item = item_for(firm, run, "read")
    said = refused(lambda: firm.engine.complete(firm.member("ethan"), item,
                                                 {"outcome": "withdraw-draft", "reason": "   "}))
    assert " ".join(said) == "Why it is withdrawn is required"      # a refusal in plain words: what is missing, and nothing the engine says
    now = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    assert read(firm, ref)["status"] == "draft"
    assert now["steps"]["unkept-draft"]["state"] == "pending"
    assert not [s for s, v in now["steps"].items() if v["state"] == "failed"]
    decide(firm, "ethan", ref, "openteams-sbir-proposal", "read", "withdraw-draft", reason="Not for us.")
    assert read(firm, ref)["status"] == "discarded"


def test_a_batch_discarded_by_hand_in_the_middle_of_its_run_is_refused_and_the_run_goes_on(firm):
    ref = kept(firm)
    assert refused(lambda: firm.update_record(firm.member("priya"), ref, {"status": "discarded"}), Exception)
    assert read(firm, ref)["status"] == "draft" and run_of(firm, ref, "openteams-sbir-batch")["status"] == "running"
    assert refused(lambda: firm.update_record(firm.member("priya"), ref, {"status": "review"}), Exception)   # a batch is not sent for review: it is released by its lead's decision


def test_the_dms_hand_moves_do_not_start_dms_work_for_a_released_sbir_record(firm):
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    decide(firm, "daniel", ref, "openteams-sbir-proposal", "manage", "submitted", confirmation="CONF-DEMO-1")
    for wid in ("dms-document", "dms-read-and-sign", "dms-training", "dms-periodic-review"):
        assert not [r for r in firm.engine.runs(record=ref, limit=50) if r["workflow_id"] == wid], wid
    assert not read(firm, ref).get("number")
    assert not firm.db.items.find_one({"kind": {"$ne": "notice"}, "status": {"$in": ["open", "claimed"]}, "title": {"$regex": "read and sign|training", "$options": "i"}})


# ---- the type form, on a type that extends another

def test_the_type_form_adds_a_field_to_the_sbir_proposal_and_saves_only_the_new_field(firm, web):
    """The SBIR proposal is a kind of Document: its page shows the document's fields read only, adding a required field through the form
    passes Check, and what is saved is the proposal's own text with the one field more: every row of its own lifecycle as it was,
    its workflow's held-back submission (with its check) included."""
    from test_web import _BuilderForm
    owner = token(firm, next(m["id"] for m in firm.members("person") if firm.is_policy_owner(m)))
    before = remarks.loads(schema.own_text(next(v for v in firm.definition_versions("type", "SbirProposal") if v["status"] == "active")["source"]))
    page = call(web, "GET", "/define/types/SbirProposal/edit", owner)[1]
    assert "Fields from Controlled document" in page and "from Controlled document" in page
    assert "Left to its workflow: Discard draft" in page and "Not offered: Revise" in page   # the proposal is released by its workflow's submission, never by a move of the type
    form = _BuilderForm(page).pairs
    n = int(dict(form)["f.n"])
    page = call(web, "POST", "/define/types/build", owner, form=form + [("op", "add-field")])[1]
    form = [(k, v) for k, v in _BuilderForm(page).pairs if k not in (f"f.{n}.name", f"f.{n}.type")]
    form += [(f"f.{n}.name", "due_date"), (f"f.{n}.type", "date"), (f"f.{n}.required", "1")]
    page = call(web, "POST", "/define/types/build", owner, form=form + [("op", "check")])[1]
    assert "Nova accepts this" in page, re.findall(r"<li>(.*?)</li>", html.unescape(page))[:5]
    code, _ = call(web, "POST", "/define/types/build", owner, form=form + [("op", "propose"), ("note", "a due date")])
    assert code == 303
    after = remarks.loads(schema.own_text(firm.definition_versions("type", "SbirProposal")[0]["source"]))
    assert [f["name"] for f in after["field"]] == [f["name"] for f in before["field"]] + ["due_date"]
    assert after["field"][-1] == {"name": "due_date", "type": "date", "required": True}
    assert after["lifecycle"] == before["lifecycle"] and after["check"] == before["check"] and after["extends"] == "Document"
    assert any(t.get("by") == "workflow" and t.get("label") == "Discard draft" for t in after["lifecycle"]["transition"]) and after["check"]


# ---- the SBIR space's roles: kept as a document controller set them, filled in for a space that lists none

SBIR_FOUR = ["sbir-lead", "sbir-manager", "sbir-sme", "sbir-analyst"]


def test_the_monthly_collection_leaves_the_roles_a_document_controller_set_on_the_sbir_space(firm):
    priya = firm.member("priya")
    ref = ref_of("DocumentSpace", space_page(firm))
    rec = read(firm, ref)
    firm.update_record(priya, ref, {**rec, "reach_roles": ["sbir-analyst", "sbir-lead", "sbir-manager"]})   # sbir-sme dropped, in another order
    cfg = firm._lib.config.settings(firm)
    firm._lib.pages.ensure_space(firm, priya, cfg)
    assert sorted(read(firm, ref)["reach_roles"]) == ["sbir-analyst", "sbir-lead", "sbir-manager"]   # not put back to the four
    settings_with(firm, stand_in=True)
    firm.pack.scripts.sbir_demo.ensure_document_space(firm, priya)   # nor does the demo
    assert sorted(read(firm, ref)["reach_roles"]) == ["sbir-analyst", "sbir-lead", "sbir-manager"]
    # the same four in another order is the same list: nothing is written
    firm.update_record(priya, ref, {**read(firm, ref), "reach_roles": list(reversed(SBIR_FOUR))})
    version = read(firm, ref)["meta"]["versionId"]
    firm._lib.pages.ensure_space(firm, priya, cfg)
    assert read(firm, ref)["meta"]["versionId"] == version
    # a space that lists none is given the four
    bare = {k: v for k, v in read(firm, ref).items() if k != "reach_roles"}
    firm.records.update("DocumentSpace", ref.split("/", 1)[1], bare)
    firm._lib.pages.ensure_space(firm, {"id": "hub", "kind": "automation", "name": "Nova"}, cfg)   # nobody reaches it: Nova's own hand fills it in
    assert read(firm, ref)["reach_roles"] == SBIR_FOUR


def test_a_hub_installed_before_the_space_listed_roles_is_given_them_by_the_overlay_s_upgrade(firm):
    ref = ref_of("DocumentSpace", space_page(firm))
    firm.records.update("DocumentSpace", ref.split("/", 1)[1], {k: v for k, v in read(firm, ref).items() if k != "reach_roles"})   # as the old install left it
    ethan = firm.member("ethan")
    assert ref not in [f"DocumentSpace/{r['id']}" for r in firm.search_records(ethan, "DocumentSpace", limit=None)]   # no role reaches it
    assert "openteams-1-sbir-space-roles" in firm.pack.upgrades
    firm.db.set_setting("pack_upgrades_done", [u for u in firm.db.get_setting("pack_upgrades_done") or [] if u != "openteams-1-sbir-space-roles"])
    firm.run_pack_upgrades()
    assert read(firm, ref)["reach_roles"] == SBIR_FOUR and read(firm, ref)["private"] is True
    assert ref in [f"DocumentSpace/{r['id']}" for r in firm.search_records(ethan, "DocumentSpace", limit=None)]
    assert firm.db.events.find_one({"action": "organization.upgrade_applied", "data.upgrade": "openteams-1-sbir-space-roles"})


def test_taking_a_role_off_the_sbir_space_releases_its_holders_open_work_there(firm):
    priya = firm.member("priya")
    proposed(firm)
    ref = ref_of("DocumentSpace", space_page(firm))
    mine = [i for i in firm.db.items.find({"status": {"$in": ["open", "claimed"]}, "kind": {"$in": ["task", "gate"]}})
            if "ethan" in (i.get("claimed_by"), i.get("assignee"))]
    assert mine, "Ethan has an application to read"
    firm.update_record(priya, ref, {**read(firm, ref), "reach_roles": [r for r in SBIR_FOUR if r != "sbir-sme"]})
    for i in mine:
        got = firm.db.items.get(i["id"])
        assert got["status"] == "open" and not got.get("claimed_by") and not got.get("assignee")
        assert got["note"] == "removed from the document space"
    chloe_work = [i for i in firm.db.items.find({"status": {"$in": ["open", "claimed"]}, "kind": {"$in": ["task", "gate"]}})
                  if "chloe" in (i.get("claimed_by"), i.get("assignee"))]
    assert not chloe_work   # an SME too: the role was taken off for every holder


def test_a_role_that_is_not_there_is_refused_on_a_space_in_words(firm):
    priya = firm.member("priya")
    ref = ref_of("DocumentSpace", space_page(firm))
    with pytest.raises(Invalid) as got:
        firm.update_record(priya, ref, {**read(firm, ref), "reach_roles": [*SBIR_FOUR, "sbir-wizard"]})
    assert "Roles that may see it: there is no role 'sbir-wizard': choose from the roles the organization has" in got.value.problems
    with pytest.raises(Invalid) as got:
        firm.create_record(priya, "DocumentSpace", {"name": "Wizards", "private": True, "reach_roles": ["sbir-wizard"]})
    assert any("there is no role 'sbir-wizard'" in p for p in got.value.problems)
    assert read(firm, ref)["reach_roles"] == SBIR_FOUR
    firm.update_record(priya, ref, {**read(firm, ref), "reach_roles": [*SBIR_FOUR, "director"]})   # a role the overlay has is fine


# ------------------------------------------------------------------------------------------ the strip shows the workflow
def _waits(page: str) -> str:
    """The sentence under the strip: what the record waits for, who, and when it is due."""
    return html.unescape(re.sub(r"<[^>]+>", "", page.split('class="wfs-waits">', 1)[1].split("</p>", 1)[0]))


def test_the_batch_s_strip_shows_its_stages_in_each_of_them_and_says_what_it_waits_for_and_who(firm, web, monkeypatch):
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")
    (b,) = batches(firm)
    ref = ref_of("SbirBatch", b)
    page = lambda: call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]      # noqa: E731
    got = page()
    assert _stages(got) == [("now", "Draft · Collecting topics"), ("future", "Being reviewed"), ("future", "Deciding on the draft"),
                            ("future", "Assigning topics"), ("future", "Released")]   # the workflow's stages, not draft and released
    assert "Waiting" in _waits(got) and "month's topics" in _waits(got)
    firm._lib.collect.collect(firm, NOON)
    got = page()
    assert _stages(got)[:3] == [("past", "Collecting topics"), ("now", "Draft · Being reviewed"), ("future", "Deciding on the draft")]
    assert "Waiting for" in _waits(got) and "analyst" in _waits(got).lower()
    company_documents(firm)
    run_all_local(firm, log=quiet)
    got = page()
    assert [k for k, _ in _stages(got)] == ["past", "past", "now", "future", "future"]
    said = _waits(got)
    assert said.startswith("Waiting for") and "Priya Singh" in said and "Read the review" in said and "due " in said   # who, what, when
    decide(firm, "priya", ref, "openteams-sbir-batch", "look", "keep")
    got = page()
    assert [k for k, _ in _stages(got)] == ["past", "past", "past", "now", "future"] and _stages(got)[3][1] == "Draft · Assigning topics"
    assign_topics(firm, ref, {"DEMO-C01-01": "ethan"})
    accept(firm, ref)
    got = page()
    assert _stages(got)[-1] == ("now", "Released") and {k for k, _ in _stages(got)[:-1]} == {"past"}
    assert "wfs-waits" not in got                                                     # nothing is waited for any more
    # View workflow draws the same stages with the same names
    shown = call(web, "GET", f"/records/{ref}/workflow", token(firm, "priya"))[1]
    dialog = re.findall(r'<li class="wfs-(past|now|future)"[^>]*>(?:<span class="visually-hidden">Now: </span>)?'
                        r'(?:<span class="wfs-ring">)?<span class="loz[^"]*">([^<]*)</span>', shown.split('wfs-stages', 1)[1])
    assert dialog == _stages(got)


def test_a_batch_off_the_main_course_shows_the_stage_it_is_at_in_its_place(firm, monkeypatch):
    import threading
    from http.server import ThreadingHTTPServer
    from nova.web.server import App, make_handler
    ref = to_load(firm, monkeypatch)      # SBIR.gov did not answer: the lead is asked for the export
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        got = call(f"http://127.0.0.1:{httpd.server_port}", "GET", f"/records/{ref}", token(firm, "priya"))[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert _stages(got) == [("past", "Collecting topics"), ("now", "Draft · Waiting for the export"), ("future", "Being reviewed"),
                            ("future", "Deciding on the draft"), ("future", "Assigning topics"), ("future", "Released")]
    assert "attach" in _waits(got).lower() or "Attach" in _waits(got)


def test_the_batch_header_is_a_key_and_a_title_with_its_status_only_in_the_strip(firm, web):
    ref = reviewed(firm)
    got = call(web, "GET", f"/records/{ref}", token(firm, "priya"))[1]
    head = got.split('<div class="pagehead">', 1)[1].split('<section class="wf-strip"', 1)[0]
    assert "<h1>" in head and 'class="rs-item key"' in head and "class=\"loz" not in head      # status: the strip's alone
    assert "Now:" not in head.replace('<span class="visually-hidden">Now: </span>', "")
    actions = head.split("<div class=actions>", 1)[1]
    assert actions.count('class="btn primary"') <= 1 and 'aria-label="More actions"' in actions and re.search(r"/(un)?follow\"", actions)   # the lead was given the work, so follows it: Unfollow
    assert not re.search(r"/(un)?follow\"", got.split('<nav class="tabs"', 1)[1])             # Follow is in the header only


# ------------------------------------------------------------------ a submitted proposal never waits for ever on its package
WF = "openteams-sbir-proposal"


def _submitted(h, controller="priya", fielded=False):
    """The proposal for DEMO-C01-01 (Ethan's, with a package) submitted by management and waiting With document control."""
    (fielded_submission_template if fielded else released_submission_template)(h)
    proposed(h, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(h, "DEMO-C01-01")
    pkg = schema.ref_of(read(h, ref)["package"])
    if fielded:
        h.pack.actions["dms.fill-package"](h.engine, {"id": "run-fill", "workflow_id": "dms-document-fill", "record": pkg, "started_by": "ethan"}, None, {
            "package": pkg, "said": "Filled by Ethan", "values": {"pi_name": "Ethan", "rate": 150, "start": "2027-02-01", "agency": "Example agency (invented)"}},
            h.member("ethan"))
    decide(h, "daniel", ref, WF, "manage", "submitted", confirmation="CONF-DEMO-1", assign={f"{WF}/take": controller})
    assert stop(h, ref) == "to-controller"
    return ref, pkg


def _open_fix(h, ref):
    return [i for i in open_work_about(h, [ref]) if i.get("step_id") == "fix"]


def test_a_package_the_controller_returns_gives_the_sme_a_task_on_the_proposal_and_sending_it_again_puts_it_back_in_review(firm):
    ref, pkg = _submitted(firm)
    decide(firm, "priya", ref, WF, "take", "taken")
    assert stop(firm, ref) == "package-review" and read(firm, pkg)["status"] == "review"
    run = run_of(firm, pkg, "dms-package", status="running")
    firm.engine.decide(firm.member("priya"), item_for(firm, run, "approve"), "return", "The cost table needs a rate.")
    assert read(firm, pkg)["status"] == "drafting"
    assert stop(firm, ref) == "package-fix" and read(firm, ref)["status"] == "review"       # never "Package in review" while it is not
    (task,) = _open_fix(firm, ref)
    assert task["assignee"] == "ethan" and firm.workflow(WF)[0].step("fix").title == "Fix the package and send it again"
    assert any("The cost table needs a rate." in c["body"] and "@ethan" in c["body"] for c in comments_on(firm, ref))
    decide(firm, "ethan", ref, WF, "fix", "resend")
    assert read(firm, pkg)["status"] == "review" and stop(firm, ref) == "package-review" and not _open_fix(firm, ref)


def test_a_move_to_review_the_package_refuses_gives_the_sme_a_task_and_the_proposal_does_not_say_it_is_in_review(firm, monkeypatch):
    ref, pkg = _submitted(firm, fielded=True)
    cover = package_docs(firm, pkg)["Cover sheet"]
    lib = next(m for m in firm.pack.modules if m.id == "dms").module.lib
    real = firm.pack.checks["dms.package-filled"]
    emptied = lambda record, hub, record_type=None: [f"{hub.key_of(cover)} Cover sheet: Principal investigator (marked {REQUIRES})"]   # noqa: E731
    monkeypatch.setitem(firm.pack.checks, "dms.package-filled", emptied)       # a field emptied after the proposal was submitted
    monkeypatch.setattr(lib.package_fields, "check_package_filled", emptied)
    decide(firm, "priya", ref, WF, "take", "taken")
    assert read(firm, pkg)["status"] == "drafting" and "Principal investigator" in read(firm, pkg)["returned_because"]
    assert "It was not sent for review:" not in read(firm, pkg)["returned_because"]
    assert stop(firm, ref) == "package-fix" and len(_open_fix(firm, ref)) == 1 and _open_fix(firm, ref)[0]["assignee"] == "ethan"
    assert refused(lambda: decide(firm, "ethan", ref, WF, "fix", "resend"))                      # still a field to fill: sending it again is refused
    monkeypatch.setitem(firm.pack.checks, "dms.package-filled", real)
    monkeypatch.setattr(lib.package_fields, "check_package_filled", real)
    decide(firm, "ethan", ref, WF, "fix", "resend")
    assert read(firm, pkg)["status"] == "review" and stop(firm, ref) == "package-review"


def test_a_package_refused_at_send_is_said_to_the_sme_as_one_sentence_and_its_resend_refusal_says_what_is_true(firm, monkeypatch):
    ref, pkg = _submitted(firm, fielded=True)
    cover, cost = package_docs(firm, pkg)["Cover sheet"], package_docs(firm, pkg)["Cost workbook"]
    lib = next(m for m in firm.pack.modules if m.id == "dms").module.lib
    left = [(cover, read(firm, cover), [{"key": "pi_name", "title": "Principal investigator", "state": "marked"}]),
            (cost, read(firm, cost), [{"key": "rate", "title": "Rate", "state": "empty"}, {"key": "start", "title": "Start", "state": "empty"}])]
    monkeypatch.setattr(lib.package_fields, "still_to_fill", lambda hub, p: left)           # fields emptied after the proposal was submitted
    decide(firm, "priya", ref, WF, "take", "taken")
    why = read(firm, pkg)["returned_because"]
    assert why.startswith(f"Every field of every document in {firm.key_of(pkg)} must be filled") and why.count(":") == 1
    assert f"Principal investigator (marked {REQUIRES}) in {firm.key_of(cover)} Cover sheet" in why and "…" not in why and len(why) > 300
    (said,) = [c["body"] for c in comments_on(firm, ref) if "fix and send again" in c["body"]]
    assert said.startswith("The package of documents is back with the SME to fix and send again. Every field of every document")
    assert said.count(":") == 1 and "@ethan" in said and "It was not sent for review" not in said     # one list, no nested leads
    why_not = " ".join(refused(lambda: decide(firm, "ethan", ref, WF, "fix", "resend")))
    assert "not sent for review again" in why_not and "not submitted" not in why_not          # management had already submitted it


def test_the_controller_who_sends_a_package_for_review_is_warned_of_the_fields_left_as_the_sme_is(firm):
    fielded_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    run = run_of(firm, ref, "openteams-sbir-proposal", status="running")
    wf = firm.workflow("openteams-sbir-proposal")[0]
    for step in ("sme", "manage", "take", "fix"):
        assert wf.step(step).warn == "dms-package-left", step                               # the one generic warning, on every sender's step
    lines = firm.engine.warnings(firm.member("priya"), run, wf.step("take"))
    assert lines and " left to fill in 2 documents" in lines[0] and "Principal investigator" in " ".join(lines)


def test_a_package_withdrawn_by_document_control_ends_the_proposal_with_its_reason_and_tells_the_lead(firm):
    ref, pkg = _submitted(firm)
    decide(firm, "priya", ref, WF, "take", "taken")
    why = "The agency changed the topic."
    firm.pack.actions["dms.withdraw-package"](firm.engine, {"id": "run-w", "workflow_id": WF, "record": pkg}, None, {"package": pkg, "reason": why}, firm.member("priya"))
    assert read(firm, pkg)["status"] == "withdrawn"
    p = read(firm, ref)
    assert p["status"] == "discarded" and p["withdrawn_reason"] == why and run_of(firm, ref, WF)["status"] == "completed"
    told = [i for i in firm.db.items.find({"kind": "notice", "assignee": "priya"}) if why in str(i.get("title"))]
    assert told


def test_withdrawing_a_submitted_proposal_is_offered_only_once_management_submitted_it(firm):
    """The proposal is in review (its status) while management reads it too: the late withdrawal, for a proposal already submitted, is
    not offered there, only after the portal's confirmation was written by the submit."""
    released_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    wf = firm.workflow("openteams-sbir-withdraw-late")[0]
    assert read(firm, ref)["status"] == "review" and stop(firm, ref) == "review"
    assert firm.engine.where_refusal(wf, ref)                                                  # management has not submitted it yet
    decide(firm, "daniel", ref, WF, "manage", "submitted", confirmation="CONF-DEMO-1", assign={f"{WF}/take": "priya"})
    assert firm.engine.where_refusal(wf, ref) is None                                          # submitted: offered while it waits on its package


@pytest.mark.parametrize("stage", ["to-controller", "package-review", "package-fix"])
def test_management_or_the_lead_may_withdraw_a_submitted_proposal_with_a_reason_that_becomes_a_comment(firm, stage):
    ref, pkg = _submitted(firm)
    if stage != "to-controller":
        decide(firm, "priya", ref, WF, "take", "taken")
    if stage == "package-fix":
        firm.engine.decide(firm.member("priya"), item_for(firm, run_of(firm, pkg, "dms-package", status="running"), "approve"), "return", "Fix the rate.")
    assert stop(firm, ref) == stage
    start = lambda who, reason: firm.engine.start(firm.member(who), "openteams-sbir-withdraw-late", record=ref, inputs={"reason": reason})   # noqa: E731
    assert refused(lambda: start("ethan", "Not wanted."), Exception)                              # an SME is neither management nor a lead
    assert refused(lambda: start("daniel", ""), Exception)                                         # a reason is required
    start("sophie" if stage == "package-review" else "daniel", "The team has no capacity this month.")
    p = read(firm, ref)
    assert p["status"] == "discarded" and p["withdrawn_reason"] == "The team has no capacity this month."
    assert read(firm, pkg)["status"] == "withdrawn" and read(firm, pkg)["withdrawn_because"] == p["withdrawn_reason"]
    assert any("Withdrawn: The team has no capacity this month." in c["body"] for c in comments_on(firm, ref))
    assert not [i for i in open_work_about(firm, [ref, pkg])]


def test_a_controller_who_wrote_the_package_cannot_take_it_and_the_note_taken_with_it_is_a_comment_on_the_package_by_them(firm):
    ref, pkg = _submitted(firm, fielded=True)                          # Ethan filled the package's fields: he wrote it
    take = firm.workflow(WF)[0].step("take")
    assert "record.package.editors" in take.not_by
    assert "wrote" in firm.not_by_refusal(take.not_by, firm.member("ethan"), ref, read(firm, ref))
    assert not firm.not_by_refusal(take.not_by, firm.member("priya"), ref, read(firm, ref))     # a controller who wrote none of it may
    decide(firm, "priya", ref, WF, "take", "taken", note="Please check the rates first.")
    assert read(firm, pkg)["status"] == "review" and read(firm, pkg)["approver"] == "priya"
    assert [(c["by"], c["body"]) for c in comments_on(firm, pkg)] == [("priya", "Please check the rates first.")]


def test_a_field_nova_filled_loses_its_filled_from_mark_once_a_person_writes_different_words_in_it(firm):
    fielded_submission_template(firm)
    proposed(firm, ("DEMO-C01-01",), ("ethan",))
    ref = to_management(firm, "DEMO-C01-01")
    pkg = schema.ref_of(read(firm, ref)["package"])
    cover = package_docs(firm, pkg)["Cover sheet"]
    lib = next(m for m in firm.pack.modules if m.id == "dms").module.lib
    held = lib.package_fields.prefilled_of(read(firm, cover))
    assert "proposal_key" in held and held["proposal_key"]                                # Nova filled it when the package was made
    doc = read(firm, cover)
    data = firm.db.get_file(doc["file"]["blob"])[0]
    pf = lib.package_fields
    assert pf.unmark_written(doc, data, {"pi_name": "Ethan"}) is None                       # a field Nova did not fill: nothing to clear
    now = lib.templates._held_words(data)["proposal_key"]
    assert pf.unmark_written(doc, data, {"proposal_key": now}) is None
    text = pf.unmark_written(doc, data, {"proposal_key": "SBIR-OTHER-1"})                    # different words: it is the person's now
    assert text is not None and "proposal_key" not in pf.prefilled_of({"prefilled": text}) and "topic_number" in pf.prefilled_of({"prefilled": text})
    assert "proposal_key" in pf.still_prefilled(doc, data)                                   # words unchanged in the file: still marked


# ----------------------------------------------------------------------------- the collection says what it cannot do
def test_the_clock_s_collection_fails_in_words_when_every_agency_is_retired_and_the_lead_is_still_the_one_the_settings_name(firm, monkeypatch):
    sbir_gov(firm, monkeypatch, FakeSbir({}), lead="daniel")
    firm.engine._now = NOON
    firm.engine.start(firm.member("priya"), "openteams-sbir-monthly")                   # a batch waits for its topics
    me = {"id": "pack:openteams-sbir", "kind": "automation", "name": "Demo", "status": "active"}
    firm.create_record(me, "Agency", {"name": "Department of Energy", "identifier": "DOE", "responsible": "priya", "retired": True})
    with pytest.raises(ValueError) as e:                                                 # not a silent skip: the engine counts it and tells the escalation role
        firm._lib.collect.collect(firm, NOON)
    assert "The month's topics cannot be collected" in str(e.value) and "Every agency is retired" in str(e.value)
    assert firm._lib.tell.lead_ids(firm) == ["daniel"]                                   # the settings' lead, not every SBIR lead
    firm.engine._tick_failed("openteams.sbir-collect", str(e.value))                     # three in a row: the escalation role is told once
    for _ in range(2):
        firm.engine._tick_failed("openteams.sbir-collect", str(e.value))
    assert [i for i in firm.db.items.find({"kind": "notice", "status": "open"}) if "openteams.sbir-collect" in str(i.get("title"))]


def test_an_agency_with_no_code_is_not_asked_by_its_full_name_and_the_batch_says_it_was_left_out(firm):
    me = {"id": "pack:openteams-sbir", "kind": "automation", "name": "Demo", "status": "active"}
    firm.create_record(me, "Agency", {"name": "Department of Energy", "identifier": "DOE", "responsible": "priya"})
    firm.create_record(me, "Agency", {"name": "Acme Space Office (invented)", "responsible": "priya"})
    cfg = firm._lib.config.settings(firm)
    assert cfg["agencies"] == ["DOE"] and cfg["agencies_skipped"] == ["Acme Space Office (invented)"]
    b = read(firm, opened(firm))
    assert b["narrowed_to"].startswith("Agencies: DOE") and "Not asked, no code: Acme Space Office (invented)" in b["narrowed_to"]


def test_how_an_agent_is_told_shows_on_a_work_page_only_for_an_agent_s_step_or_to_whoever_may_change_the_skills(firm):
    from nova.web.server import App
    app = App(firm, dev=False)
    proposed(firm)
    one = pref(firm, "DEMO-C01-01")                                            # the SME's first task, kept for a person (Ethan holds no right over skills)
    two = to_management(firm, "DEMO-N02-01", "chloe", manager="sophie")        # a manager's decision, which reads the skill for its guard

    def page(ref, who, step):
        run = run_of(firm, ref, WF, status="running")
        iid = item_for(firm, run, step)
        item = firm.db.items.get(iid)
        return app._work_form(firm.member(who), item, iid, firm.engine.step_of(item)[2])
    assert "How an agent is told" not in page(one, "ethan", "read")            # a person's task: not instructions for them to read
    assert "How an agent is told" in page(two, "sophie", "manage")             # a policy owner may change the skill, so may read it


def test_the_batch_and_proposal_forms_never_offer_the_stamps_revised_by_and_proposed_by(firm):
    from nova import schema
    for kind in ("SbirBatch", "SbirProposal"):
        typed = {f["name"] for f in schema.form_fields(firm.record_type(kind))}
        assert typed and not typed & {"revised_by", "proposed_by"}, kind


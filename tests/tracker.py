"""The tracker organization (tests/packs/tracker, Fernhill Studio, invented) and the helpers the core's tests use on it.

Projects keyed by a code (WEB-1, OPS-1); issues (epics, stories, bugs, tasks, subtasks) that walk the workflow their
project chooses (tracker-simple, or tracker-review with someone else's review); an epic's own workflow (tracker-epic:
the assistant drafts its stories, the lead keeps them); sprints, releases, components and work logs. A test-only
organization that requires no module: the record pages, boards, views and charts, keys, owner chains, scope membership,
workflows chosen by a scope, edges as dialogs, work and History are tested on it.

Lee leads and works (and is the one policy owner); Kim and Ana work issues; Pat holds no tracker role. Import the
fixtures with the helpers: ``from tracker import firm, web, project, issue, do  # noqa: F401 - fixtures``."""

import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import item_for, quiet, snapshot_hub
from nova.agents.runner import run_all_local
from nova.hub import Invalid, member_ref
from nova.web.server import App, make_handler

PACK = str(Path(__file__).parent / "packs" / "tracker")
INSTALLER = {"id": "installer", "kind": "installer", "name": "Installer", "status": "active"}
RELEASED = "I release this version: nothing open is left in it"
SIMPLE, REVIEW, EPIC, SPRINT = "tracker-simple", "tracker-review", "tracker-epic", "tracker-sprint"
ISSUE_FLOWS = (SIMPLE, REVIEW, EPIC)


def _build(h):
    h.install(PACK)


@pytest.fixture
def firm(monkeypatch):
    """Fernhill Studio with no project yet. Lee leads and works; Kim and Ana work issues; Pat holds no tracker role."""
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("tracker:firm", PACK, _build)


@pytest.fixture
def web(firm):
    """The firm's pages, served on a port of their own."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


@pytest.fixture
def walled(firm):
    """Two projects: SEC is private to Lee (its lead) and Kim; OPN is open. Ana is a reader outside SEC; Pat holds
    tracker-admin. Each has a task, a component, a release and a sprint."""
    lee = firm.member("lee")
    firm.authz.write([("role:tracker-admin", "assignee", member_ref("pat"))])
    sec = project(firm, lee, "SEC", members=["lee", "kim"], private=True)
    opn = project(firm, lee, "OPN", members=["lee"], private=False)
    out = {"sec": sec, "opn": opn}
    for key, proj in (("sec", sec), ("opn", opn)):
        out[f"{key}_issue"] = issue(firm, lee, proj, f"Issue in {key}", kind="ProjectTask")
        for kind in ("Component", "Release", "Sprint"):
            firm.create_record(lee, kind, {"owned_by": {"reference": proj}, "name": f"{kind} in {key}"})
    return out


# ------------------------------------------------------------------------------------------------------- records
def today(h):
    return h.engine.now().date().isoformat()


def project(h, who, code, flow=SIMPLE, **more):
    """A project keyed ``code``, its issues walked by ``flow``; open (not private) unless said, with Lee (or ``who``),
    Kim, Ana and the agent ``worker`` (when made) as its members."""
    data = {"name": f"Project {code}", "code": code, "workflow": flow, "lead": who["id"], "private": False,
            "members": list(dict.fromkeys([who["id"], "kim", "ana",
                                           *(a for a in ("worker",) if h.db.members.exists({"_id": a}))])),
            **more}
    return f"Project/{h.create_record(who, 'Project', data)['id']}"


def plan_of(h, who, proj):
    """The epic the stories of a project are put under when a test is not about epics: one per project, made once, its
    run stopped (a place, nothing walks it)."""
    found = h.db.records.find_one({"type": "Epic", "data.title": "Plan", "data.owned_by.reference": proj})
    if found:
        return f"Epic/{found['_id']}" if "/" not in found["_id"] else found["_id"]
    ref = f"Epic/{h.create_record(who, 'Epic', {'title': 'Plan', 'owned_by': {'reference': proj}})['id']}"
    for r in h.db.runs.find({"record": ref, "status": "running"}):
        h.engine.stop(who, r["id"], "a place for stories", None)
    return ref


def project_of(h, rec):
    """The project an issue (or anything owned) is in: the end of its owners, from a reference or a record read."""
    if isinstance(rec, str):
        rec = h.records.read(*rec.split("/", 1))
    chain = h.owner_chain(rec)
    return chain[-1] if chain else None


def issue(h, who, proj, title="Checkout", kind="Story", **more):
    """An issue under its owner: ``parent`` names the epic (a story's) or the story (a subtask's); with none given a story
    goes under its project's Plan epic and anything else under the project."""
    owner = (more.pop("parent", None) or {}).get("reference") or (plan_of(h, who, proj) if kind == "Story" else proj)
    return f"{kind}/{h.create_record(who, kind, {'title': title, 'owned_by': {'reference': owner}, **more})['id']}"


def under(h, who, proj, parent, title, kind="Story", **more):
    return issue(h, who, proj, title, kind=kind, parent={"reference": parent}, **more)


def sprint(h, who, proj, name="Sprint 1", **more):
    return f"Sprint/{h.create_record(who, 'Sprint', {'owned_by': {'reference': proj}, 'name': name, **more})['id']}"


def release(h, who, proj, name="2.0", **more):
    return f"Release/{h.create_record(who, 'Release', {'owned_by': {'reference': proj}, 'name': name, **more})['id']}"


def state(h, ref):
    return h.read_record(h.member("lee"), ref)["status"]


def seen(h, who, rtype="Issue"):
    """The titles (or names) of the records of ``rtype`` that ``who`` is shown, as a list shows them."""
    return sorted((r.get("title") or r.get("name")) for r in h.search_records(who, rtype, limit=None)
                  if not (r.get("meta") or {}).get("withheld"))


def history(h, ref):
    """The words the record's History carries on its moves (a version's comment), oldest first."""
    t, i = ref.split("/", 1)
    return [v["comment"] for v in h.db.record_versions.find({"type": t, "id": i}, sort="version") if v.get("comment")]


# --------------------------------------------------------------------------------------------------------- work
def run_of(h, ref):
    """The running run of the issue's own workflow: its project's, or an epic's own."""
    return next(r for r in h.engine.runs(record=ref) if r["status"] == "running" and r["workflow_id"] in ISSUE_FLOWS)


def run_of_done(h, ref):
    return next(r for r in h.engine.runs(record=ref) if r["status"] == "completed")["id"]


def runs_of(h, ref, wid):
    return [r for r in h.engine.runs(record=ref) if r["workflow_id"] == wid]


def open_work(h, ref):
    """(step, assignee, role) of the work open on the issue now."""
    row = h.db.items.find_one({"run_id": run_of(h, ref)["id"], "status": {"$in": ["open", "claimed"]},
                               "kind": {"$ne": "notice"}})
    return row["step_id"], row["assignee"], row["role"]


def open_item(h, ref):
    return h.db.items.find_one({"run_id": run_of(h, ref)["id"], "status": {"$in": ["open", "claimed"]}})["id"]


def name_people(h, ref, who="kim"):
    """A person picked for each of an epic's draft stories that has none (who each made story goes to)."""
    kind, _, rid = ref.partition("/")
    rows = (h.records.read(kind, rid) or {}).get("breakdown") or []
    if any(r and not r.get("assignee") for r in rows):
        h.update_record(h.member("lee"), ref, {"breakdown": [{**r, "assignee": r.get("assignee") or who} if r else r
                                                             for r in rows]})


def do(h, who, ref, step, outcome, **answer):
    """The issue's open work done as ``who`` would on its page; ``assign`` is who does the work it sets going. Approving an
    epic's draft stories first has a person picked for each row that has none (``bare=True``: leave them as they are)."""
    assign = answer.pop("assign", None)
    if step == "review" and outcome == "approved" and not answer.pop("bare", False):
        name_people(h, ref, answer.get("assignee") or "kim")
    return h.engine.complete(who, item_for(h, run_of(h, ref), step), {"outcome": outcome, **answer},
                             assign=assign, assign_required=assign is not None)


def finish(h, who, ref, reviewer=None):
    """The issue worked from To do to Done as its assignee would, by its project's workflow: through a review by
    ``reviewer`` (not the one who did the work) where its project has one."""
    do(h, who, ref, "begin", "started", assignee=who["id"])
    if h.read_record(who, ref)["meta"]["workflow"] == REVIEW:
        reviewer = reviewer or ("lee" if who["id"] != "lee" else "kim")
        do(h, who, ref, "work", "finished", note="Done", assign={f"{REVIEW}/review": reviewer})
        do(h, h.member(reviewer), ref, "review", "approved", comment="Read it")
    else:
        do(h, who, ref, "work", "finished", note="Done")


def drop(h, who, ref):
    do(h, who, ref, "begin", "dropped", reason="Not needed")


def refused(fn, exc=Invalid):
    """What the problems said when ``fn`` is refused (``Invalid.problems``, else the one message)."""
    with pytest.raises(exc) as e:
        fn()
    return getattr(e.value, "problems", None) or [str(e.value)]


def start(h, who, wid, ref):
    return h.engine.start(who, wid, record=ref)


def sprint_work(h, who, ref, step, outcome, **answer):
    """The sprint's open work (``start``, then ``complete``) done as ``who``."""
    run = next(r for r in h.engine.runs(record=ref) if r["workflow_id"] == SPRINT and r["status"] == "running")
    return h.engine.complete(who, item_for(h, run, step), {"outcome": outcome, **answer})


def begin_epic(h, ref, assignee="kim", lead="lee"):
    """An epic walked to In progress the way its workflow has it, for tests about what comes after: the assistant (made
    here when there is none) drafts, the lead takes the rows off (the stories under the epic are the work) and approves,
    naming who has the epic."""
    if not h.db.members.exists({"_id": "assist"}):
        assistant(h)
    if state(h, ref) == "drafting-stories":
        run_all_local(h, log=quiet)
    who = h.member(lead)
    h.update_record(who, ref, {"breakdown": []})
    do(h, who, ref, "review", "approved", assignee=assignee)
    return ref


# ------------------------------------------------------------------------------------------------------- agents
def assistant(h, sponsor="lee"):
    """The agent that drafts an epic's stories (tracker-assistant: it reads; the lead keeps what it drafts)."""
    h._create_member(h.member(sponsor), {
        "id": "assist", "kind": "agent", "name": "Project assistant", "sponsor": sponsor, "roles": ["tracker-assistant"],
        "profile": {"model": "standin", "max_risk": "low", "skills": ["tracker-breakdown"]}})
    return h.member("assist")


def worker(h, sponsor="lee"):
    """An agent that is a project member: an issue may be assigned to it, and it does its work in progress."""
    h._create_member(h.member(sponsor), {
        "id": "worker", "kind": "agent", "name": "Project agent", "sponsor": sponsor, "roles": ["tracker-member"],
        "profile": {"model": "standin", "max_risk": "low", "skills": ["tracker-work"]}})
    return h.member("worker")


# ------------------------------------------------------------------------------------------------------ shapes
def three_levels(h):
    """Epic > story (5 points, done) and story (3) > two subtasks (2 and 4): the epic's subtree is four issues deep.
    Returns (project, epic, {"first", "second", "task", "bug"})."""
    lee, kim = h.member("lee"), h.member("kim")
    proj = project(h, lee, "WEB")
    epic = issue(h, lee, proj, "Checkout", kind="Epic", points=50)  # the epic's own points are never its subtree's
    first = issue(h, lee, proj, "Pay by card", kind="Story", parent={"reference": epic}, points=5, assignee="kim")
    second = issue(h, lee, proj, "Saved carts", kind="Story", parent={"reference": epic}, points=3)
    task = issue(h, lee, proj, "Keep the cart", kind="Subtask", parent={"reference": second}, points=2)
    bug = issue(h, lee, proj, "Cart is empty", kind="Subtask", parent={"reference": second}, points=4)
    other = issue(h, lee, proj, "Search", kind="Epic")
    issue(h, lee, proj, "Index titles", kind="Story", parent={"reference": other}, points=8)  # not under the epic
    do(h, kim, first, "begin", "started")
    do(h, kim, first, "work", "finished", note="Done")
    return proj, epic, {"first": first, "second": second, "task": task, "bug": bug}


_three_levels = three_levels

"""The tracker organization's code: what its types and workflows name that the core does not do by itself.

- checks: an epic is closed only when nothing under it is open (``tracker.epic-open-under``); nothing is put under a
  closed epic (``tracker.owner-is-open``); an issue's component, release and sprint are its own project's
  (``tracker.same-project``); a project has one active sprint (``tracker.one-active-sprint``);
- actions: the agent's drafted lines become the epic's Draft stories (``tracker.draft-breakdown``); completing a sprint
  moves its unfinished issues on (``tracker.close-sprint``);
- providers: the run's issue, as an agent reads it (``tracker-issue``); the planned sprints an unfinished issue may go
  to (``tracker-sprints``);
- stand-ins: the deterministic answers of the ``tracker-breakdown`` and ``tracker-work`` skills.

A test-only organization: small on purpose."""

import re

from nova import schema
from nova.natural import natural_sorted

OPEN = ("drafting-stories", "reviewing-stories", "todo", "in-progress", "in-review")
MAX_ROWS = 20


def _project_ref(hub, rec) -> str | None:
    """The project a record belongs to: itself when it is one, else the project at the root of its owners."""
    if not rec:
        return None
    if rec.get("resourceType") == "Project":
        return f"Project/{rec['id']}" if rec.get("id") else None
    chain = hub.owner_chain(rec)
    return chain[-1] if chain and chain[-1].startswith("Project/") else None


def _run_record(hub, run):
    ref = run.get("record") or ""
    if "/" not in ref:
        return None, None
    return ref, hub.records.read(*ref.split("/", 1))


def _under(hub, ref: str) -> list[dict]:
    """Every issue below ``ref`` in the issues' tree, at any depth, nearest first: found by the links index."""
    kinds = []
    for kt in hub.tree_types(ref.partition("/")[0]):
        krt = hub.record_type(kt)
        f = krt.field(krt.parent)
        kinds.append((kt, f["rel"] or krt.parent))
    found: list[str] = []
    seen, frontier = {ref}, [ref]
    while frontier and len(seen) < 20000:
        below = []
        for kt, rel in kinds:
            for x in hub.db.links.find({"to_ref": {"$in": frontier}, "rel": rel,
                                        "from_ref": {"$regex": f"^{re.escape(kt)}/"}}, sort=[("from_ref", 1)]):
                if x["from_ref"] not in seen:
                    seen.add(x["from_ref"])
                    below.append(x["from_ref"])
                    found.append(x["from_ref"])
        frontier = below
    got = hub.records.read_many(found)
    return [got[r] for r in found if got.get(r)]


# ---------------------------------------------------------------------------------------------------------- checks
def check_epic_open_under(record: dict, hub, record_type) -> list[str]:
    """On the moves into done and won't do (written on Issue; every kind but an epic passes at once): an epic is closed
    only when nothing under it, at any level, is still open. Its own sentence, so the refusal says it as it is."""
    kind = record.get("resourceType") or getattr(record_type, "id", "")
    if not kind or not hub.is_a(kind, "Epic") or not record.get("id"):
        return []
    open_ = [r for r in _under(hub, f"{kind}/{record['id']}") if r.get("status") in OPEN]
    if not open_:
        return []
    keys = [(r.get("meta") or {}).get("key") or r["id"] for r in open_]
    n, shown = len(keys), natural_sorted(keys)[:5]
    named = ", ".join(shown) + (f" and {n - len(shown)} more" if n > len(shown) else "")
    return [schema.Sentence(f"This epic can't be closed yet: {n} issue{' under it is' if n == 1 else 's under it are'} "
                            f"still open: {named}.")]


def check_owner_is_open(record: dict, hub, before=None) -> list[str]:
    """A rule of every write of an issue: it is not put under an epic that is done or won't do (made there, or moved
    there); one already under it when it closed stays."""
    up = schema.ref_of(record.get("owned_by"))
    if not up or "/" not in up or (before and schema.ref_of(before.get("owned_by")) == up):
        return []
    kind, rid = up.split("/", 1)
    if not hub.is_a(kind, "Epic"):
        return []
    epic = hub.records.read(kind, rid)
    if not epic or epic.get("status") not in ("done", "wont-do"):
        return []
    how = "done" if epic.get("status") == "done" else "closed as won't do"
    name = f"{(epic.get('meta') or {}).get('key') or kind} {epic.get('title', '')}".strip()
    return [schema.Sentence(f"{name} is {how}, so nothing is put under it. Choose an epic that is still open.")]


def check_same_project(record: dict, hub, before=None) -> list[str]:
    """A rule of every write of an issue: the component, release and sprint it names are its own project's. Only what a
    write changes is looked at, unless the issue is given to another project: then each is looked at again."""
    mine = _project_ref(hub, record) if record.get("owned_by") else None
    if not mine:
        return []
    moved = bool(before and before.get("owned_by") and _project_ref(hub, before) != mine)
    out = []
    for field in ("component", "release", "sprint"):
        ref = schema.ref_of(record.get(field))
        if not ref or "/" not in ref or (before and not moved and schema.ref_of(before.get(field)) == ref):
            continue
        other = hub.records.read(*ref.split("/", 1))
        if other is not None and schema.ref_of(other.get("owned_by")) != mine:
            out.append(schema.Sentence(f"{other.get('name') or ref} is not a {field} of this issue's project: "
                                       f"choose one of its own, or none."))
    return out


def check_one_active_sprint(record: dict, hub, record_type) -> list[str]:
    """On the move that starts a sprint: no other sprint of its project is active."""
    proj = schema.ref_of(record.get("owned_by"))
    me = record.get("id")
    for r in hub.records.search("Sprint", limit=None):
        if r.get("status") == "active" and r["id"] != me and schema.ref_of(r.get("owned_by")) == proj:
            return [f"{r.get('name') or r['id']} of this project is still active"]
    return []


# --------------------------------------------------------------------------------------------------------- actions
POINTS_WORD = re.compile(r"(\d+(?:\.\d+)?)\s*(?:story\s+points?|points?|pts?|sp)?\.?", re.I)
TITLE_HEADS = ("title", "story", "story title", "name", "stories")
POINTS_HEADS = ("points", "point", "pts", "story points", "estimate", "size", "sp")


def _plain_title(text: str) -> str:
    """A title as a person reads it: the emphasis a model puts round it is not part of it."""
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text.strip())
    text = re.sub(r"^\*(?!\s)(.+?)\*$", r"\1", text)
    return re.sub(r"^[*_`~\s]+|[*_`~\s]+$", "", text)


def _story_line(line) -> dict | None:
    """One drafted story, ``Title | points | what it is``, as a row of the epic's Draft stories. A bullet or a number
    before it is dropped; a markdown table row is the same line; a header row and a divider are no story; emphasis
    round the title is taken off; the points may say so (``3 pts``)."""
    text = str(line or "").strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    text = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s+", "", text).strip()
    if not text:
        return None
    bits = [b.strip() for b in text.split("|")]
    if all(re.fullmatch(r":?-{2,}:?", b) or not b for b in bits):
        return None
    head = _plain_title(bits[0]).lower()
    if head in TITLE_HEADS and len(bits) > 1 and _plain_title(bits[1]).lower() in POINTS_HEADS:
        return None
    row = {"title": _plain_title(bits[0])[:200]}
    if len(bits) > 1 and POINTS_WORD.fullmatch(bits[1]):
        n = POINTS_WORD.fullmatch(bits[1]).group(1)
        row["points"] = float(n) if "." in n else int(n)
        bits = [bits[0], *bits[2:]]
    elif len(bits) > 1 and not bits[1]:
        bits = [bits[0], *bits[2:]]
    if len(bits) > 1 and bits[1]:
        row["description"] = " | ".join(b for b in bits[1:] if b)[:2000]
    return row if row["title"] else None


def _word_cut(text: str, size: int) -> str:
    """``text`` in at most ``size`` characters, cut at a word (and then ended with an ellipsis); whole if it fits."""
    text = " ".join(str(text or "").replace("|", "/").split())
    if len(text) <= size:
        return text
    return text[:size - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "\u2026"


def draft_breakdown(engine, run, step, params, actor):
    """The agent's lines, as the epic's Draft stories: the rows the project lead then keeps, changes or drops."""
    lines = params.get("stories")
    if isinstance(lines, str):
        lines = lines.splitlines()
    rows = [r for r in (_story_line(x) for x in lines or []) if r][:MAX_ROWS]
    if not rows:
        raise ValueError("there is no story in what the agent drafted")
    engine.hub.update_record(actor, run["record"], {"breakdown": rows}, run_id=run["id"])
    return {"rows": len(rows), "reference": run["record"]}


def close_sprint(engine, run, step, params, actor):
    """The sprint's unfinished issues go to the sprint chosen (``carry_to``: a planned sprint of the project), or back
    to the backlog; the issues done or won't do stay with the sprint. The sprint keeps what was carried and where."""
    hub = engine.hub
    ref = run["record"]
    to = str(params.get("carry_to") or "").strip() or None
    if to and "/" not in to:
        raise ValueError(f"where the issues go is a sprint, not {to!r}")
    moved = []
    for t in hub.concrete(["Issue"]):
        for r in hub.records.search(t, limit=None):
            if schema.ref_of(r.get("sprint")) == ref and r.get("status") in OPEN:
                hub.update_record(actor, f"{t}/{r['id']}", {"sprint": {"reference": to} if to else None},
                                  run_id=run["id"])
                moved.append(f"{t}/{r['id']}")
    if moved:
        hub.update_record(actor, ref, {"carried": [{"reference": m} for m in moved],
                                       "carried_to": {"reference": to} if to else None}, run_id=run["id"])
    return {"moved": moved, "count": len(moved), "to": to or "backlog"}


# ------------------------------------------------------------------------------------------------------- providers
def provide_issue(engine, run, step, member):
    """The run's issue as an agent reads it: its key, kind, title and description (no person, no ids)."""
    _, rec = _run_record(engine.hub, run)
    if not rec:
        return []
    return [{"key": (rec.get("meta") or {}).get("key", ""), "kind": rec.get("resourceType", ""),
             "title": rec.get("title", ""), "description": rec.get("description") or ""}]


def provide_sprints(engine, run, step, member):
    """The planned sprints of the run's sprint's project, other than itself: where its unfinished issues may go."""
    hub = engine.hub
    me, rec = _run_record(hub, run)
    proj = _project_ref(hub, rec)
    return [{"value": f"Sprint/{r['id']}", "label": r.get("name") or r["id"]}
            for r in hub.records.search("Sprint", limit=None)
            if proj and schema.ref_of(r.get("owned_by")) == proj and r.get("status") == "planned"
            and f"Sprint/{r['id']}" != me]


# ------------------------------------------------------------------------------------------------------- stand-ins
def _ctx_issue(ctx):
    c = ctx.get("context") or {}
    return next((r for r in (c.get("provider:tracker-issue") or []) + (c.get("record:tracker-work") or [])
                 if isinstance(r, dict) and r.get("title")), None)


def standin_breakdown(ctx):
    """A story for each sentence of the epic's description, else three steps named after the epic."""
    rec = _ctx_issue(ctx)
    if not rec:
        return {"answer": {}, "escalate": True, "reason": "there is no epic to break down"}
    text = str(rec.get("description") or "")
    parts = [p.strip(" -*") for p in re.split(r"[.\n]+", text) if len(p.strip(" -*")) > 8][:6]
    title = rec.get("title") or "the epic"
    if not parts:
        parts = [f"Plan {title}", f"Build {title}", f"Check {title}"]
    return {"answer": {"stories": [f"{_word_cut(p, 120)} | {3 if i else 5} | {p.replace('|', '/')}."
                                   for i, p in enumerate(parts)]},
            "reason": "a story for each part of the epic's description"}


def standin_work(ctx):
    """It says it did the issue and finishes it; an issue that needs a decision or a conversation goes to a person."""
    rec = _ctx_issue(ctx)
    if not rec:
        return {"answer": {}, "escalate": True, "reason": "there is no issue to work"}
    if any(w in f"{rec.get('title')} {rec.get('description') or ''}".lower() for w in ("decide", "call ", "visit")):
        return {"answer": {}, "escalate": True, "reason": "it needs a person's decision or a conversation"}
    return {"answer": {"outcome": "finished", "note": f"Worked on “{rec.get('title')}” and finished it.",
                       "deliverable": f"Notes on “{rec.get('title')}”: what the issue asks for, written out."},
            "reason": "did what the issue asks"}


CHECKS = {"tracker.epic-open-under": check_epic_open_under, "tracker.owner-is-open": check_owner_is_open,
          "tracker.same-project": check_same_project, "tracker.one-active-sprint": check_one_active_sprint}
ACTIONS = {"tracker.draft-breakdown": draft_breakdown, "tracker.close-sprint": close_sprint}
PROVIDERS = {"tracker-issue": provide_issue, "tracker-sprints": provide_sprints}
STANDINS = {"tracker-breakdown": standin_breakdown, "tracker-work": standin_work}

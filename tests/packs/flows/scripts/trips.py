"""Ridgeback Trail Outfitters' own automations (a test-only organization, tests/packs/flows): the actions its workflows
run, what its agents are shown, and the two literal tables the core's check of outside work reads (``OUTSIDE``: the
provider whose words a stranger wrote; ``UNREAD``: the one action that may send an agent's words before a person reads
them). The tests read what the workflows say of these (nova/web/flow_details.py); each also does what its first line
says."""

from nova import web_access

MAX_ROWS = 20   # rows of Draft legs one draft may give


def _ref(run) -> tuple[str, str]:
    return tuple(run["record"].split("/", 1))


# ----------------------------------------------------------------------------------------------------------- actions
def _leg_row(line) -> dict | None:
    """``Leg | days | what it is`` as a row of the trip's Draft legs; None for a line with no leg."""
    parts = [p.strip() for p in str(line or "").lstrip("-* ").split("|")]
    if not parts[0]:
        return None
    row = {"title": parts[0][:200]}
    if len(parts) > 1 and parts[1].isdigit():
        row["days"] = int(parts[1])
    if len(parts) > 2 and " | ".join(parts[2:]).strip():
        row["description"] = " | ".join(parts[2:]).strip()
    return row


def draft_legs(engine, run, step, params, actor):
    """The agent's lines, as the trip's Draft legs: the rows the trip lead then keeps, changes or drops."""
    lines = params.get("legs")
    if isinstance(lines, str):
        lines = lines.splitlines()
    rows = [r for r in (_leg_row(x) for x in lines or []) if r][:MAX_ROWS]
    if not rows:
        raise ValueError("there is no leg in what the agent drafted")
    engine.hub.update_record(actor, run["record"], {"legs": rows}, run_id=run["id"])
    return {"rows": len(rows), "reference": run["record"]}


def trip_settled(engine, run, step, params, actor):
    """Whether the trip is complete already: every leg under it walked, and it has one. It only reads: ``ready`` are
    the trips to close and ``moves`` the moves that close each (its edge to Done)."""
    hub = engine.hub
    ref = run["record"]
    legs = [hub.records.read(*x["from_ref"].split("/", 1))
            for x in hub.db.links.find({"to_ref": ref, "rel": "owned_by", "from_ref": {"$regex": "^Leg/"}})]
    legs = [x for x in legs if x]
    if not legs or not all(x.get("walked") for x in legs):
        return {"ready": [], "moves": []}
    say = f"Closed by Nova: every leg under it was walked ({len(legs)})"
    return {"ready": [ref], "moves": [{"ref": ref, "to": "done", "answer": {"note": say}, "say": say}]}


def close_trip(engine, run, step, params, actor):
    """Makes the moves ``flows.trip-settled`` worked out, each by the trip's own edge (``record.advance``)."""
    from nova.engine import CORE_ACTIONS
    moved = []
    for mv in params.get("moves") or []:
        got = CORE_ACTIONS["record.advance"](engine, run, step, {
            "ref": mv["ref"], "to": mv["to"], "answer": mv.get("answer") or {}, "assign": {}, "say": mv.get("say") or ""},
            actor)
        if isinstance(got, dict) and got.get("advanced", True):
            moved.append(mv["ref"])
    return {"moved": moved}


def send_answer(engine, run, step, params, actor):
    """Sends the agent's answer to whoever asked, as it wrote it: it is the enquiry's Reply sent, which they read."""
    text = str(params.get("text") or "").strip()
    if not text:
        raise ValueError("the answer is empty: nothing was sent")
    engine.hub.update_record(actor, run["record"], {"reply": text[:4000]}, run_id=run["id"])
    return {"sent": True}


def answer_recorded(engine, run, step, params, actor):
    """Notes on the enquiry that it was answered."""
    engine.hub.update_record(actor, run["record"], {"answered": bool(params.get("sent"))}, run_id=run["id"])
    return {"noted": True}


ACTIONS = {"flows.draft-legs": draft_legs, "flows.trip-settled": trip_settled, "flows.close-trip": close_trip,
           "flows.send-answer": send_answer, "flows.answer-recorded": answer_recorded}


# --------------------------------------------------------------------------------------------------------- providers
def provide_trip(engine, run, step, member):
    """The trip, as the planning agent is shown it: its words, the legs drafted so far and what the lead asked to change."""
    rec = engine.hub.records.read(*_ref(run)) or {}
    return {"trip": rec.get("title") or "", "description": rec.get("description") or "",
            "legs": rec.get("legs") or [], "asked": rec.get("legs_note") or ""}


def provide_enquiry(engine, run, step, member):
    """The enquiry's words, framed as a stranger's."""
    rec = engine.hub.records.read(*_ref(run)) or {}
    return {"enquiry": web_access.framed(SOURCE, f"{rec.get('title') or ''}\n{rec.get('question') or ''}")}


SOURCE = "an enquiry someone sent in"

PROVIDERS = {"flows-trip": provide_trip, "flows-enquiry": provide_enquiry}

# What the core's check of outside work reads (nova/web_access.py), as literal tables: read with ast, never run.
OUTSIDE = {"flows-enquiry": "the words of an enquiry, written by whoever sent it in"}

UNREAD = {"flows.send-answer": {
    "params": ["text"],
    "words": "sends the agent's answer, as it wrote it, to whoever sent the enquiry in"}}

"""Accepting a batch: an SBIR submission for each topic assigned in the batch's Word document.

Each topic of the batch is a row of the table in its Word document, with the analyst's fit, whether it recommends the topic and why,
once the lead kept its review. The lead picks a person in the Assignee drop-down of each topic to pursue (the people who hold
``sbir-sme``: the list offers no one else). Accepting the batch (``openteams.sbir-accept-batch``) comes after the edge's
``dms.read-table-choices``, which read those choices into the ``assignee`` of each row of the batch's ``topics`` and refused, in words
naming the topic, a choice that is wrong (the edge's params say which; ``guards.decision`` says it before the lead's decision is
taken): each topic with an assignee becomes one SBIR submission (an ``SbirPackage``: a package of the released submission template's
documents, that person its SME), the submission is written into its row, and the edge's ``dms.write-table`` then writes each
submission's key into the table's Submission column. The submission's own workflow starts at once, so the analyst agent begins to
fill its documents straight away."""

import types


NOT_ACCEPTED = "Not accepted, the batch is still open."
TEMPLATE = "SBIR submission template"   # the template a submission is made from, when the accept step names none


def _lb():
    """The overlay's SBIR scripts by their short names (``config``, ``source``...)."""
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


# ----------------------------------------------------------------------------------------------------- accepting
SUBMISSION_FIELDS = ("topic_number", "solicitation_number", "agency", "branch", "program", "phase", "close_date", "link", "fit", "reason")


def _one(text) -> str:
    return " ".join(str(text or "").split())


def find_agency(hub, said) -> str | None:
    """``Agency/<id>`` of the agency a topic names (by its name or its code, case aside), or None: a topic whose agency is not one the
    organization keeps is left blank, never made up."""
    want = _one(said).casefold()
    if not want or hub.record_type("Agency") is None:
        return None
    for rec in hub.records.search("Agency", limit=None):
        if want in {_one(rec.get(k)).casefold() for k in ("name", "identifier")}:
            return f"Agency/{rec['id']}"
    return None


def known_values(hub, row: dict, sme: str) -> dict:
    """What Nova already knows of a topic, by the tag of the template's field it fills (a Word content control's tag, or a
    workbook's named cell): the topic's number and title, the agency, the solicitation, the program and phase, the date the topic
    closes and the SME's name. ``row``: the topic's row of the batch; ``sme``: the member id of the person it is assigned to. A value
    Nova does not know is left out, for the analyst agent to fill or mark."""
    who = (hub.db.members.get(sme) or {}) if sme else {}
    words = {"topic_number": row.get("topic_number"), "topic_title": row.get("title"),
             "agency": row.get("agency"), "solicitation_number": row.get("solicitation_number"),
             "program_phase": _one(f"{row.get('program') or ''} {row.get('phase') or ''}"),
             "close_date": row.get("close_date"), "sme": who.get("name") or sme}
    return {k: _one(v) for k, v in words.items() if v not in (None, "") and _one(v)}


def fill_own_key(hub, actor, run, package: str) -> int:
    """The field tagged ``proposal_key`` (the proposal's key in Nova) in each document of a submission just made is the submission's own
    key ("SBIR-3"): there is no step that makes a proposal first. It is known only once the package exists, so it is written after it
    is made, each document's history saying it was filled from the submission's own key (as the other known values say where they came
    from). A field that already holds words is left as it is. How many fields were filled."""
    key = hub.key_of(package)
    if not key:
        return 0
    fields = next(m.module for m in hub.pack.modules if m.id == "dms").lib.package_fields
    return fields.fill_package(hub, actor, package, {"proposal_key": key}, run_id=run.get("id"),
                               said=f"Filled from the submission's own key ({key})", source="the submission's own key")["filled"]


def act_accept_batch(engine, run, step, params, actor):
    """``openteams.sbir-accept-batch``: the accept edge of the batch. Refuses in words what the rules above refuse, and makes one SBIR
    submission for each assigned topic, by document control's own ``dms.make-package`` code: a package of the released submission
    template's documents (the edge's ``template`` param, "SBIR submission template" when it names none) kept in the Submissions folder
    of the batch's month, as an ``SbirPackage`` whose own fields come from the batch's row (its topic, fit and reason; ``sme`` the
    assignee, who also keeps it; ``lead`` the person who made the accept move (the batch's keeper when no person did), who submits it; ``batch`` this batch), every field of every document required, the fields Nova already knows filled
    in (``known_values``, each saying it was filled from the batch; ``fill_own_key`` adds the submission's own key, once it has one), and no task for its keeper (the submission's workflow gives it
    work when the analyst agent is done). The package's workflow starts at once. Each submission is written into its row of the
    batch's topics (the table in its Word document is written by the edge's next step).

    ``dms.make-package`` never fails a workflow on its own: it says what went wrong in a note. Here a submission that is not made
    raises instead, in words naming the topic and the reason, so the whole step is undone and nothing is left half made."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirBatch/") else None
    if not batch:
        raise ValueError("openteams.sbir-accept-batch: the run is about a batch")
    lb = _lb()
    ids = lb.source.row_ids(batch.get("topics") or [])
    picks = [(k, str(r["assignee"]), ids[k]) for k, r in enumerate(batch.get("topics") or []) if r.get("assignee")]
    if not picks:
        raise ValueError(f"{NOT_ACCEPTED} No topic is assigned: choose a person in the Assignee of each topic to pursue in the batch's Word document.")
    space = lb.pages.space_ref_of(hub, batch)
    if not space:
        raise ValueError(f"{NOT_ACCEPTED} The batch is not kept in a document space, so there is no Submissions folder to keep its submissions in.")
    period = str(batch.get("period") or "") or lb.config.month_of(hub)
    into = lb.pages.month_folders(hub, actor, space, period, run.get("id"))["submissions"]
    template = _one(params.get("template")) or TEMPLATE
    make = hub.pack.actions.get("dms.make-package")
    rows = [dict(r) for r in batch.get("topics") or []]
    mover = _one(params.get("by")).removeprefix("member:") or (str(actor.get("id") or "") if actor.get("kind") == "person" else "")
    lead = mover if (hub.db.members.get(mover) or {}).get("kind") == "person" else str(batch.get("keeper") or "")   # who made the accept move: they submit each one
    made, keys = [], []
    for k, sme, ident in picks:
        row = rows[k]
        fields = {f: row[f] for f in SUBMISSION_FIELDS if row.get(f) not in (None, "")}
        fields.update({"batch": {"reference": ref}, "sme": sme, **({"lead": lead} if lead else {})})
        agency = find_agency(hub, row.get("agency"))
        if agency:
            fields["agency_record"] = {"reference": agency}
        title = _one(f"{row.get('topic_number') or ident} {row.get('title') or ''}")[:200]
        got = make(engine, run, step, {"template": template, "into": into, "kind": "SbirPackage", "keeper": sme, "title": title,
                                       "every_field_required": True, "no_task": True,
                                       "values": known_values(hub, row, sme), "values_from": hub.key_of(ref) or "",
                                       "fields": fields}, actor)
        pref = str((got or {}).get("package") or "")
        if not pref:
            why = _one((got or {}).get("summary")) or "nothing said why"
            raise ValueError(f"{NOT_ACCEPTED} The submission for {ident} could not be made. {why} Nothing was made.")
        made.append(pref)
        fill_own_key(hub, actor, run, pref)
        keys.append(hub.key_of(pref) or pref.split("/", 1)[1])
        row.update({"assignee": sme, "submission": {"reference": pref}})
    shown = ", ".join(keys)
    hub.update_record(actor, ref, {"topics": rows}, run_id=run["id"], comment=f"Submissions made for the assigned topics: {shown}")
    return {"made": made, "summary": f"Made {len(made)} submission(s): {shown}."}

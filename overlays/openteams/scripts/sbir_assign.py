"""Assigning a month's topics in the batch's topics workbook, and accepting the batch.

Each topic of the batch is a row of its topics workbook (``workbook.py``), with the analyst's fit, whether it recommends the topic and
why, once the lead kept its review. The lead picks a person in the Assignee of each topic to pursue (a person who holds ``sbir-sme``:
the column's drop-down offers no one else, and accepting refuses anyone else, naming the row), then accepts the batch
(``openteams.sbir-accept-batch``): each topic with an assignee becomes one proposal (that person its SME), the proposal's key is
written into its row's Proposal column, and the batch closes. The rules on what is accepted (``problems``) are the product's own:
they refuse in words before anything is made, at the lead's decision (``guards.decision``) and again here."""

import types


NOT_ACCEPTED = "Not accepted, the batch is still open."
FIX = "Correct the Assignee column of the topics workbook, then accept the batch again."


def _lb():
    """The overlay's SBIR scripts by their short names (``config``, ``source``...)."""
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


# ----------------------------------------------------------------------------------------------------- the rules
def problems(hub, batch: dict) -> tuple[list[tuple[int, str, str]], list[str]]:
    """``(assignments, problems)`` for accepting ``batch``, read from its topics workbook as the lead left it (a copy still open in
    the office editor included): the assignments are ``(row index of the batch's topics, member id, the topic's id)`` in the batch's
    order, and the problems say, in words naming the workbook's row, what is wrong (nothing is assigned, an assignee is not an active
    person holding ``sbir-sme``, a row's topic is not the batch's). A batch with no workbook is read as the one its topics make."""
    wb = _lb().workbook
    data = wb.current(hub, batch)
    return wb.assignments(hub, batch, data if data is not None else wb.make(hub, batch))


# ----------------------------------------------------------------------------------------------------- accepting
PROPOSAL_FIELDS = ("topic_number", "title", "solicitation_number", "agency", "branch", "program", "phase", "close_date", "link",
                   "fit", "reason")


def find_agency(hub, said) -> str | None:
    """``Agency/<id>`` of the agency a topic names (by its name or its code, case aside), or None: a topic whose agency is not one the
    organization keeps is left blank, never made up."""
    want = " ".join(str(said or "").split()).casefold()
    if not want or hub.record_type("Agency") is None:
        return None
    for rec in hub.records.search("Agency", limit=None):
        if want in {" ".join(str(rec.get(k) or "").split()).casefold() for k in ("name", "identifier")}:
            return f"Agency/{rec['id']}"
    return None


FOLDER = "Proposals"   # the folder of the batch's document space where every proposal is kept, beside its package of documents


def _ref(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else ""


def space_ref(hub, batch: dict) -> str:
    """The document space the batch is kept in: its owner, or, for a batch in a folder, the space the folder is kept in."""
    ref, seen = _ref(batch.get("owned_by")), set()
    while ref.startswith("DocumentFolder/") and ref not in seen:
        seen.add(ref)
        up = hub.records.read(*ref.split("/", 1))
        ref = _ref((up or {}).get("owned_by"))
    return ref if ref.startswith("DocumentSpace/") else ""


def proposals_folder(hub, actor: dict, batch: dict, run_id=None) -> str:
    """``DocumentFolder/<id>``: the folder called Proposals at the top of the batch's document space, made when the space has none.
    Every proposal of the space is kept in it, beside its package of documents."""
    space = space_ref(hub, batch)
    if not space:
        raise ValueError("the batch is not kept in a document space, so there is no Proposals folder to keep its proposals in")
    for r in sorted(hub.records.search("DocumentFolder", limit=None), key=lambda r: str(r["id"])):
        if _ref(r.get("owned_by")) == space and not _ref(r.get("parent")) and " ".join(str(r.get("title") or "").split()).casefold() == FOLDER.casefold():
            return f"DocumentFolder/{r['id']}"
    made = hub.create_record(actor, "DocumentFolder", {"title": FOLDER, "owned_by": {"reference": space}}, run_id=run_id)
    return f"DocumentFolder/{made['id']}"


def act_accept_batch(engine, run, step, params, actor):
    """``openteams.sbir-accept-batch``: the accept edge of the batch. Refuses in words what the rules above refuse, makes one proposal
    for each assigned topic (its topic, fit and reason from the batch's row, ``sme`` the assignee, ``batch`` this batch: the proposal's
    own workflow starts as for any proposal, and each is kept in the space's Proposals folder, linked to the batch), and writes each
    proposal's key into its row's Proposal column of the topics workbook."""
    from nova.hub import Denied, Invalid, NotFound
    hub = engine.hub
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirBatch/") else None
    if not batch:
        raise ValueError("openteams.sbir-accept-batch: the run is about a batch")
    _lb().pages.save_open_edits(hub, ref)   # the workbook as the lead left it in the office editor is the one accepted
    batch = hub.records.read(*ref.split("/", 1))
    picks, bad = problems(hub, batch)
    if bad:
        raise ValueError(f"{NOT_ACCEPTED} {' '.join(bad)} {FIX}")
    origin = {"step": step.id, "edge": getattr(step, "on_edge", None)}
    folder = proposals_folder(hub, actor, batch, run.get("id"))
    rows = [dict(r) for r in batch.get("topics") or []]
    made, keys = [], []
    for k, sme, ident in picks:
        row = rows[k]
        data = {f: row[f] for f in PROPOSAL_FIELDS if row.get(f) not in (None, "")}
        data.update({"batch": {"reference": ref}, "sme": sme, "keeper": sme, "parent": {"reference": folder}})
        agency = find_agency(hub, row.get("agency"))
        if agency:
            data["agency_record"] = {"reference": agency}
        try:
            rec = hub.create_record(actor, "SbirProposal", data, run_id=run["id"], origin=origin)
        except (Invalid, Denied, NotFound) as exc:   # all of it is undone with the step: no proposal is left half made
            why = "; ".join(getattr(exc, "problems", None) or [str(exc)])
            raise ValueError(f"{NOT_ACCEPTED} The proposal for {ident} could not be made ({why}). Nothing was made. {FIX}") from None
        pref = f"SbirProposal/{rec['id']}"
        made.append(pref)
        keys.append(hub.key_of(pref) or rec["id"])
        row.update({"assignee": sme, "proposal": {"reference": pref}})
    shown = ", ".join(keys)
    note = ""
    try:
        wb = _lb().workbook
        data = wb.current(hub, batch)
        data = wb.write_proposals(hub, data if data is not None else wb.make(hub, batch),
                                  [(ident, pref, key) for (_, _, ident), pref, key in zip(picks, made, keys)])
        hub.update_record(actor, ref, {"topics": rows, wb.FIELD: wb.attach(hub, actor, ref, batch, data)}, run_id=run["id"],
                          comment=f"Proposals opened for the assigned topics: {shown}")
    except (Invalid, Denied, NotFound, ValueError) as exc:   # the proposals stand; the workbook only misses their keys
        note = f" The topics workbook could not be given its proposals ({exc})."
    return {"made": made, "summary": f"Made {len(made)} proposal(s): {shown}.{note}"}

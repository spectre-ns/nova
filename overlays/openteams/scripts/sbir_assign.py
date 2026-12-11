"""Accepting a batch: a proposal for each topic assigned in the batch's Word document.

Each topic of the batch is a row of the table in its Word document, with the analyst's fit, whether it recommends the topic and why,
once the lead kept its review. The lead picks a person in the Assignee drop-down of each topic to pursue (the people who hold
``sbir-sme``: the list offers no one else). Accepting the batch (``openteams.sbir-accept-batch``) comes after the edge's
``dms.read-table-choices``, which read those choices into the ``assignee`` of each row of the batch's ``topics`` and refused, in words
naming the topic, a choice that is wrong (the edge's params say which; ``guards.decision`` says it before the lead's decision is
taken): each topic with an assignee becomes one proposal (that person its SME), the proposal is written into its row, and the edge's
``dms.write-table`` then writes each proposal's key into the table's Proposal column."""

import types


NOT_ACCEPTED = "Not accepted, the batch is still open."


def _lb():
    """The overlay's SBIR scripts by their short names (``config``, ``source``...)."""
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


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


def proposals_folder(hub, actor: dict, batch: dict, run_id=None, cf=None) -> str:
    """``DocumentFolder/<id>``: the Proposals folder of the batch's month in the batch's document space (``sbir_pages.month_folders``:
    the month's folder, "December 2026", holds Topics, Proposals and Submissions, each made when it is not there). Every proposal
    picked from the batch is kept in it; its package of documents is kept in the month's Submissions."""
    space = space_ref(hub, batch)
    if not space:
        raise ValueError("the batch is not kept in a document space, so there is no Proposals folder to keep its proposals in")
    period = str(batch.get("period") or "") or (cf or _lb().config).month_of(hub)
    return _lb().pages.month_folders(hub, actor, space, period, run_id)["proposals"]


def act_accept_batch(engine, run, step, params, actor):
    """``openteams.sbir-accept-batch``: the accept edge of the batch. Refuses in words what the rules above refuse, makes one proposal
    for each assigned topic (its topic, fit and reason from the batch's row, ``sme`` the assignee, ``batch`` this batch: the proposal's
    own workflow starts as for any proposal, and each is kept in the Proposals folder of the batch's month, linked to the batch), and
    writes each into its row of the batch's topics (the table in its Word document is written by the edge's next step)."""
    from nova.hub import Denied, Invalid, NotFound
    hub = engine.hub
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirBatch/") else None
    if not batch:
        raise ValueError("openteams.sbir-accept-batch: the run is about a batch")
    ids = _lb().source.row_ids(batch.get("topics") or [])
    picks = [(k, str(r["assignee"]), ids[k]) for k, r in enumerate(batch.get("topics") or []) if r.get("assignee")]
    if not picks:
        raise ValueError(f"{NOT_ACCEPTED} No topic is assigned: choose a person in the Assignee of each topic to pursue in the batch's Word document.")
    origin = {"step": step.id, "edge": getattr(step, "on_edge", None)}
    folder = proposals_folder(hub, actor, batch, run.get("id"), cf=_lb().config)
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
            raise ValueError(f"{NOT_ACCEPTED} The proposal for {ident} could not be made ({why}). Nothing was made.") from None
        pref = f"SbirProposal/{rec['id']}"
        made.append(pref)
        keys.append(hub.key_of(pref) or rec["id"])
        row.update({"assignee": sme, "proposal": {"reference": pref}})
    shown = ", ".join(keys)
    hub.update_record(actor, ref, {"topics": rows}, run_id=run["id"], comment=f"Proposals opened for the assigned topics: {shown}")
    return {"made": made, "summary": f"Made {len(made)} proposal(s): {shown}."}

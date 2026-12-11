"""A submitted proposal's package of documents goes for release with it.

The proposal's package (the folder of Word documents made from the released proposal template when the proposal was made
(``openteams.sbir-make-package``), kept in the Submissions folder of its month and held by its SME) is released by document control's own path: its keeper sends it for
review, a document controller who wrote none of it approves it (one signature over everything in it), and approving it releases each
document in it (``dms.release-package``), the documents being moved by the package alone. Submitting the proposal is what sends the package
for review (``openteams.sbir-release-package``, the submit edge of ``openteams-sbir-proposal``): the manager's decision releases and signs
the proposal, and from that moment the documents are with the controllers to approve and release together.

It never stops a proposal from being submitted: a proposal with no package, or a package that is no longer a draft (already in review or
released, or withdrawn), is left as it is, and the answer says so. So that this is seen where the work is, it is also written on the
proposal as a comment by the manager who submitted it (``by``), naming its SME, as a note sent back is."""


def _ref(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else ""


def _member(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return str(v or "").removeprefix("member:").removeprefix("Member/")


def _not_sent(engine, run, params, out: dict) -> dict:
    """The answer when nothing was sent, written on the proposal too: a comment by the manager who submitted it (``by``, else the
    record's ``manager``), @naming its SME, so both see on the proposal that it went without its documents. Never raises."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    who = _member(params.get("by")) or _member((rec or {}).get("manager"))
    member = hub.db.members.get(who) if who else None
    if rec is None or member is None or member.get("kind") not in ("person", "agent"):
        return out
    sme = _member(rec.get("sme"))
    body = (f"Submitted and released without its documents: {out['summary']}"
            + (f" @{sme}" if sme and sme != who else ""))
    try:
        from nova.live import live_of
        out["comment"] = live_of(hub).comment(member, ref, body)["id"]
    except Exception:  # noqa: BLE001 - the proposal is submitted whatever happens here; the answer still says it
        pass
    return out


# ------------------------------------------------------------------------------------------------------------ making it
def _lb():
    """The overlay's SBIR scripts by their short names (``config``, ``pages``...)."""
    import types
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


def known_values(hub, ref: str, prop: dict) -> dict:
    """What Nova already knows of the proposal, by the tag of the template's field it fills (a Word content control's tag, or a
    workbook's named cell): its key, the topic's number and title, the agency, the solicitation, the program and phase, the date
    the topic closes and the SME's name. A value Nova does not know is left out, for the analyst agent to fill or mark."""
    sme = _member(prop.get("sme"))
    who = (hub.db.members.get(sme) or {}) if sme else {}
    words = {"proposal_key": hub.key_of(ref) or "",
             "topic_number": prop.get("topic_number"), "topic_title": prop.get("title"),
             "agency": prop.get("agency"), "solicitation_number": prop.get("solicitation_number"),
             "program_phase": " ".join(str(prop.get(k) or "").strip() for k in ("program", "phase")).strip(),
             "close_date": prop.get("close_date"), "sme": who.get("name") or sme}
    return {k: " ".join(str(v).split()) for k, v in words.items() if v not in (None, "") and str(v).strip()}


def act_make_package(engine, run, step, params, actor):
    """``openteams.sbir-make-package``: the proposal's package of documents, made by document control's ``dms.make-package`` (the
    template, keeper, title, link and note are its params, said in the workflow) in the Submissions folder of the proposal's month
    (``sbir_pages.month_folders``: the month of the batch it was picked from, in the space the proposal is kept in), with every
    field of every document required (``every_field_required``: it cannot go for review, approval or release while one is empty,
    shows the template's guidance or is marked ``{REQUIRES INPUT}``) and the fields Nova already knows filled in (``known_values``).
    Like ``dms.make-package`` it never fails the workflow: what goes wrong is said in the record's note."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    prop = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirProposal/") else None
    if prop is None:
        raise ValueError("openteams.sbir-make-package: the run is about a proposal")
    pages = _lb().pages
    batch = hub.records.read(*_ref(prop.get("batch")).split("/", 1)) if _ref(prop.get("batch")) else None
    space = pages.space_ref_of(hub, prop) or (pages.space_ref_of(hub, batch) if batch else "")
    period = str((batch or {}).get("period") or "") or _lb().config.month_of(hub)
    into = params.get("into")
    if space:
        into = pages.month_folders(hub, actor, space, period, run.get("id"))["submissions"]
    make = hub.pack.actions.get("dms.make-package")
    return make(engine, run, step, {**params, "into": into, "every_field_required": True,
                                    "values": known_values(hub, ref, prop)}, actor)


def act_release_package(engine, run, step, params, actor):
    """``openteams.sbir-release-package``: send the proposal's package (``package``: the record's own) for review, as its keeper does. Said in
    the answer, never raised: what could not be done, which is also written on the proposal as a comment (``_not_sent``)."""
    out = _release_package(engine, run, params, actor)
    return out if out.get("sent") else _not_sent(engine, run, params, out)


def _release_package(engine, run, params, actor):
    hub = engine.hub
    ref = _ref(params.get("package"))
    if not ref:
        return {"sent": False, "summary": "The proposal has no package of documents: nothing was sent for release with it."}
    pkg = hub.records.read(*ref.split("/", 1))
    if pkg is None:
        return {"sent": False, "summary": f"The proposal's package {ref} is not there: nothing was sent for release with it."}
    if pkg.get("status") != "drafting":
        return {"sent": False, "package": ref, "summary": f"The proposal's package is {pkg.get('status')}, not a draft: it was left as it is."}
    try:
        with hub.db:   # a refusal leaves the package as it was
            hub.update_record(actor, ref, {**pkg, "status": "review"}, run_id=run.get("id"))
    except Exception as exc:  # noqa: BLE001 - the proposal is submitted whatever happens here
        why = " ".join(" ".join(getattr(exc, "problems", None) or [str(exc)]).split())
        return {"sent": False, "package": ref, "summary": f"The proposal's package was not sent for review: {why[:300]}"}
    return {"sent": True, "package": ref, "summary": f"Sent the proposal's package {hub.key_of(ref) or ref} for review: a document controller approves it, "
                                                   f"and the documents in it are released together."}

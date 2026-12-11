"""A submitted proposal's package of documents is released before the proposal is marked Submitted.

The proposal's package (the folder of Word documents made from the released submission template when the proposal was made
(``openteams.sbir-make-package``), kept in the Submissions folder of its month and prepared by its SME) is released by document control's own path: it is
sent for review, a document controller who wrote none of it approves it (one signature over everything in it), and approving it releases
each document in it (``dms.release-package``), the documents being moved by the package alone.

Management's decision signs the proposal and picks the document controller (the work ``take`` of ``openteams-sbir-proposal``): the controller
takes the package for review (``openteams.sbir-release-package``: it is sent for review, its approval theirs: ``approver``), and the proposal
waits until the package is released, when it is marked Submitted. A proposal with no package is marked Submitted at once, and says so
(``openteams.sbir-package-missing``).

Sending it never fails the workflow: a package that is no longer a draft (already in review or released, or withdrawn) is left as it is,
and one the check refuses (a field to fill) stays a draft with the reason on it (``returned_because``) and the answer says ``refused``.
The proposal then waits for its package to leave review (``package-review``), finds it a draft again (``act_package_ended``) and goes to
``package-fix``, where its SME has an open task on the proposal, "Fix the package and send it again", until they send it (this action
again). A package a document controller returns, or withdraws, leaves the same wait and is told the same way. Whoever took the package
for review is its approver, unless they wrote something in it (a controller who wrote any of it cannot approve it), and what they said
when they took it (``note``) is a comment on the package, by them. What could not be sent for another reason (no package, one that is
not a draft) is written on the proposal as a comment by the manager who submitted it (``by``, else the proposal's ``manager``),
naming its SME."""


def _ref(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else ""


def _member(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return str(v or "").removeprefix("member:").removeprefix("Member/")


def _not_sent(engine, run, params, out: dict, lead: str = "Submitted and released without its documents") -> dict:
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
    body = (f"{lead}: {out['summary']}"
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
    shows the template's guidance or is marked ``{REQUIRES INPUT}``) and the fields Nova already knows filled in (``known_values``,
    each saying it was filled from the proposal's key), makes it as an ``SbirPackage`` (a kind of package that only the proposal's work sends
    for review), and gives its keeper no task of its own (``no_task``: the SME's one task is
    the proposal's, which lists what is left).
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
    return make(engine, run, step, {**params, "into": into, "every_field_required": True, "no_task": True,
                                    "kind": "SbirPackage",
                                    "values": known_values(hub, ref, prop), "values_from": hub.key_of(ref) or ""}, actor)


def act_release_package(engine, run, step, params, actor):
    """``openteams.sbir-release-package``: send the proposal's package (``package``: the record's own) for review, as its keeper does, to
    the document controller ``by`` (their approval of it), with what they said when they took it (``note``) as a comment on the package.
    Said in the answer, never raised. A package the check refused stays a draft (``refused``): the proposal's next stop says so to its SME
    (``act_package_ended``); any other reason it was not sent is written on the proposal as a comment (``_not_sent``)."""
    out = _release_package(engine, run, params, actor)
    if out.get("sent") or out.get("refused"):
        return out
    return _not_sent(engine, run, params, out, "Its package of documents was not sent for review")


def act_package_ended(engine, run, step, params, actor):
    """``openteams.sbir-package-ended``: how the proposal's package left review (the wait ``package-released`` is over), as the
    outcome the next stop routes by: ``released`` (the proposal is Submitted); ``withdrawn`` (document control withdrew the package, or a
    manager or the lead withdrew the proposal while it waited: the reason is the package's ``withdrawn_because``, else the proposal's
    own ``withdrawn_reason``); ``returned`` (the package is a draft again: a controller returned it, or it could not be sent: the reason
    is its ``returned_because``). ``by``: who returned it (its approver, else the manager who submitted the proposal); ``say``: the
    comment for its SME. Reads, writes nothing."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    prop = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    pkg_ref = _ref((prop or {}).get("package"))
    pkg = hub.records.read(*pkg_ref.split("/", 1)) if pkg_ref else None
    asked = " ".join(str((prop or {}).get("withdrawn_reason") or "").split())
    status = (pkg or {}).get("status")
    if status == "released" and not asked:
        return {"outcome": "released", "reason": "", "summary": "Its package was released."}
    if status == "withdrawn" or asked:
        why = " ".join(str((pkg or {}).get("withdrawn_because") or "").split()) if status == "withdrawn" and not asked else ""
        why = why or asked or "its package was withdrawn"
        return {"outcome": "withdrawn", "reason": why,
                "summary": (f"The proposal's package was withdrawn: {why}" if status == "withdrawn" and not asked
                            else f"The proposal was withdrawn: {why}")}
    why = " ".join(str((pkg or {}).get("returned_because") or "").split()) or "it needs more work"
    by = _member((pkg or {}).get("approver")) or _member((prop or {}).get("manager"))
    sme = _member((prop or {}).get("sme"))
    say = f"The package of documents is back with the SME to fix and send again: {why}" + (f" @{sme}" if sme else "")
    return {"outcome": "returned", "reason": why, "by": by, "say": say, "summary": f"Its package is a draft again: {why}"}


def act_package_missing(engine, run, step, params, actor):
    """``openteams.sbir-package-missing``: a proposal with no package of documents is submitted without them: said on the proposal, in a
    comment by the manager who submitted it (``by``) naming its SME, so both see that nothing was sent for release with it."""
    return _not_sent(engine, run, params, {"sent": False,
                     "summary": "The proposal has no package of documents: nothing was sent for release with it."})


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
    who = _member(params.get("by"))
    taker = hub.db.members.get(who) if who else None
    approver = {}
    if taker and taker.get("kind") == "person" and not hub.not_by_refusal(["record.editors"], taker, ref, pkg):
        approver = {"approver": who}   # a controller who wrote any of it cannot approve it: the package is then left to any controller
    try:
        with hub.db:   # a refusal leaves the package as it was
            hub.update_record(actor, ref, {**pkg, "status": "review", **approver}, run_id=run.get("id"))
    except Exception as exc:  # noqa: BLE001 - the proposal goes on whatever happens here: its SME is told
        why = " ".join(" ".join(getattr(exc, "problems", None) or [str(exc)]).split())
        try:   # the reason stays on the package; the proposal takes the SME's task to fix it (``package-fix``)
            hub.update_record(actor, ref, {**pkg, "returned_because": f"It was not sent for review: {why[:300]}", **approver}, run_id=run.get("id"))
        except Exception:  # noqa: BLE001
            pass
        return {"sent": False, "refused": True, "package": ref, "summary": f"The proposal's package was not sent for review: {why[:300]}"}
    said = " ".join(str(params.get("note") or "").split())
    if said and taker and taker.get("kind") == "person":
        try:   # what the controller said when they took it, on the package, by them
            from nova.live import live_of
            live_of(hub).comment(taker, ref, said)
        except Exception:  # noqa: BLE001 - the package is in review whatever happens here
            pass
    return {"sent": True, "package": ref, "summary": f"Sent the proposal's package {hub.key_of(ref) or ref} for review: a document controller approves it, "
                                                   f"and the documents in it are released together."}

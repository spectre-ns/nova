"""A submitted proposal's package of documents goes for release with it.

The proposal's package (the folder of Word documents made from the released proposal template when the proposal was made, kept beside
the proposal in the space's Proposals folder and held by its SME) is released by document control's own path: its keeper sends it for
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

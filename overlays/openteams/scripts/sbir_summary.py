"""The batch's summary of the month: when a batch closes, the first part of its own page is the month's summary.

The batch is a controlled document, and its page opens with a section, "Monthly summary", written at each edge of its workflow that
closes it (accepted, rejected, no new topics found, closed without topics; ``openteams.sbir-write-summary``): the month, how many new
topics there are, their programs, and two or three plain sentences about what people decided. The analyst's review and the topics
table follow it on the page, as the lead kept them. The month's programs are also written on the batch's Programs field.

The words of the summary are made only of what people decided on the batch (who kept or dropped the review and what they wrote
when they did, who assigned which topic, who rejected the batch and why) and of counts and keys the hub wrote. The analyst
agent's prose is never copied into it: those words are text from outside the organization. Its recommendations reach the summary
as a number only, counted from the Recommended column of the batch's page.

Writing the summary never stops a batch from closing: anything it is refused for is said in the action's answer (the run's note) and
the batch closes as it would have. Writing it again replaces the section, so a retried step leaves one."""

import re

CAP = 300   # characters of a person's own note or reason quoted in the summary


def _lb():
    import types
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


def _ref(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else ""


def _words(text, cap: int = CAP) -> str:
    """A person's own words on one line, cut at ``cap`` characters, and without the full stop that ends them."""
    s = " ".join(str(text or "").split())
    s = s if len(s) <= cap else s[: cap - 1].rstrip() + "…"
    return s.rstrip(".")


def _same(a, b) -> bool:
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


def _name(hub, mid) -> str:
    try:
        return str(hub.member(str(mid))["name"])
    except Exception:  # noqa: BLE001 - a member that is gone: its id says who
        return str(mid)


def programs_of(rows: list[dict]) -> str:
    """The distinct programs of the batch's topics, in the order they first appear: ``SBIR, STTR``."""
    seen: dict[str, str] = {}
    for r in rows:
        p = " ".join(str(r.get("program") or "").split())
        if p:
            seen.setdefault(p.casefold(), p)
    return ", ".join(seen.values())


def recommended(body: str) -> tuple[int, int] | None:
    """``(recommended, assessed)``: how many rows of the page's topics table the analyst marked ``yes`` in Recommended, of the rows it
    marked yes or no; None when the page has no such column or the analyst marked none (a review dropped leaves ``-``)."""
    lb = _lb()
    found = lb.assign.find_table(body)
    if found is None:
        return None
    lines, head, first, last = found
    if "recommended" not in head:
        return None
    k, yes, marked = head.index("recommended"), 0, 0
    for i in range(first + 2, last):
        cells = lb.assign._cells(lines[i])
        say = cells[k].strip().casefold() if k < len(cells) else ""
        if say in ("yes", "no"):
            marked += 1
            yes += say == "yes"
    return (yes, marked) if marked else None


def _review_sentence(batch: dict, ctx: dict, count: int) -> str:
    """What the lead did with the analyst's review: kept it (with their note, when they wrote one) or dropped it. A batch whose
    review was never read says nothing of it."""
    got = ctx.get("look-again") if isinstance(ctx.get("look-again"), dict) else ctx.get("look")
    if not isinstance(got, dict):
        return ""
    outcome = str(got.get("outcome") or "")
    kept = outcome.startswith("keep") if outcome else any(r.get("fit") for r in batch.get("topics") or [])
    who = " ".join(str(got.get("by_name") or "").split()) or "The lead"
    note = _words(got.get("comment"))
    seen = recommended(str(batch.get("body") or "")) if kept else None
    if kept:
        head = (f"The analyst recommended {seen[0]} of the {seen[1]} topics it assessed" if seen
                else f"The analyst reviewed the {count} new topics")
        return f"{head}, and {who} kept the review" + (f", noting: “{note}”" if note else "") + "."
    return f"{who} dropped the analyst's review and went on with the topics table alone" + (f", noting: “{note}”" if note else "") + "."


def _assigned(hub, ref: str) -> list[str]:
    """``KEY (topic number) to Name`` for each proposal the batch made, in the order of their keys."""
    out = []
    for p in hub.records.search("SbirProposal", limit=None):
        if _ref(p.get("batch")) != ref:
            continue
        key = hub.key_of(f"SbirProposal/{p['id']}") or str(p["id"])
        number = _words(p.get("topic_number"), 60)
        text = key + (f" ({number})" if number else "") + (f" to {_name(hub, p['sme'])}" if p.get("sme") else "")
        out.append((len(key), key, text))
    return [text for _, _, text in sorted(out)]


def sentences(hub, batch: dict, how: str, params: dict, ctx: dict) -> str:
    """The summary field: two or three plain sentences for the way the batch closed (``how``: accepted, rejected, nothing or closed)."""
    count = int(batch.get("topic_count") or 0)
    who = " ".join(str(params.get("by") or "").split()) or "The lead"
    reason = _words(params.get("reason"))
    if how == "nothing" or (how == "closed" and not reason and not count):
        return "No new topics were found this month, so there was nothing to review or assign."
    if how == "closed":
        return (f"The month's topics could not be read from SBIR.gov. {who} closed the batch without topics"
                + (f": {reason}." if reason else "."))
    review = _review_sentence(batch, ctx, count)
    if how == "rejected":
        why = f" the lead gave this reason: “{reason}”" if reason else ""
        return " ".join(s for s in (review, f"{who} rejected the whole batch, so no topic became a proposal;{why}." if why
                                    else f"{who} rejected the whole batch, so no topic became a proposal.") if s)
    made = _assigned(hub, f"SbirBatch/{batch['id']}")
    if not made:
        return " ".join(s for s in (review, f"{who} accepted the batch, but no topic was assigned.") if s)
    return " ".join(s for s in (review, f"{who} accepted the batch and assigned {len(made)} topic{'' if len(made) == 1 else 's'}: "
                                        + "; ".join(made) + ".") if s)


def values_for(hub, batch: dict, how: str, params: dict, ctx: dict) -> dict:
    """The four fields' words: ``month``, ``topic_count``, ``programs`` and ``summary``. A field is never left empty (a blank value
    would leave the template's guidance showing): no programs is ``None``."""
    lb = _lb()
    period = str(batch.get("period") or "")
    month = lb.config.month_words(period) if period else " ".join(str(batch.get("title") or "").split())
    return {"month": month or "Not known", "topic_count": str(int(batch.get("topic_count") or 0)),
            "programs": programs_of(batch.get("topics") or []) or "None", "summary": sentences(hub, batch, how, params, ctx)}


HEADING = "# Monthly summary"


def section(values: dict) -> str:
    """The summary's section of the page: its heading, the month, the number of new topics and the programs, then the sentences."""
    return (f"{HEADING}\n\n- Month: {values['month']}\n- New topics: {values['topic_count']}\n- Programs: {values['programs']}\n\n"
            f"{values['summary']}")


def put_first(body: str, text: str) -> str:
    """The page's words with the summary section first: a summary already there (a step tried again) is replaced, and the rest of the
    page, the analyst's review and the topics table, follows as it was."""
    rest = str(body or "")
    if rest.lstrip().startswith(HEADING):   # the section is three paragraphs: the heading, the three facts, the sentences
        parts = rest.lstrip().split("\n\n", 3)
        rest = parts[3] if len(parts) > 3 else ""
    rest = rest.lstrip("\n")
    return text + ("\n\n" + rest if rest else "\n")


def act_write_summary(engine, run, step, params, actor):
    """``openteams.sbir-write-summary``: on each edge that closes the batch, write the month's summary as the first part of its page.
    ``how`` says which edge: ``accepted``, ``rejected``, ``nothing`` (no topics found) or ``closed`` (closed without topics); ``by`` is
    the name of the person who decided it, ``reason`` the reason they gave. It never fails: what stopped it is said in the answer."""
    hub, lb = engine.hub, _lb()
    ref = str(run.get("record") or "")
    batch = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirBatch/") else None
    if batch is None:
        return {"written": False, "summary": "No summary was written: the run is not about a batch."}
    try:
        values = values_for(hub, batch, str(params.get("how") or "accepted"), params, run.get("ctx") or {})
        text = put_first(str(batch.get("body") or ""), section(values))
        with hub.db:   # a write refused halfway leaves nothing behind
            hub.update_record(actor, ref, {"body": text, "programs": values["programs"][:120]}, run_id=run.get("id"))
        return {"written": True, "summary": f"Wrote the month's summary at the top of the batch's page: {values['topic_count']} new topics, "
                                            f"programs {values['programs']}."}
    except Exception as exc:  # noqa: BLE001 - the batch closes whatever happens here
        why = " ".join(" ".join(getattr(exc, "problems", None) or [str(exc)]).split())
        return {"written": False, "summary": f"The month's summary was not written: {why[:300]}"}

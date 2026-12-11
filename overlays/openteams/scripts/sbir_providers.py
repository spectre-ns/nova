"""What an agent is shown to do its work (``provider:openteams-sbir-batch``, ``provider:openteams-sbir-topic``, ``provider:openteams-sbir-kept-review``).

The agent has no grant on a batch or a proposal: it is shown the topics' words here, by reviewed code, as the workflow's own
automation actor (``Engine.automation_actor``), framed as untrusted words from outside, and the batch's kept review (the words of its
Word document, read as the hub and framed the same way). What the company has done is not here: the analyst's steps name the company's controlled
documents in force as their ``sources``, and the agent searches and reads them through the hub's own tools (``nova/sources.py``).
What the agent writes back is a draft a person decides on."""

import types
import json

TOPICS_CAP = 60000       # characters of topics shown for a review
MIN_TOPIC = 600          # the least of one topic's text worth showing: a month with more topics than fit shows the first ones
REVIEW_CAP = 40000       # characters of the month's review shown whole: the review guard allows a body of 30000, then come its note, reasons and gaps
SOURCE = "solicitations and topics, written by the agencies and by whoever republished them"
REVIEW_SOURCE = "the month's review of new topics, an agent's words written after it read what the agencies said, kept by the lead"


def _lb():
    """The overlay's SBIR scripts by their short names (``config``, ``source``...)."""
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


def _batch_of(hub, run) -> tuple[str, dict]:
    """The batch the run is about, or the batch of the proposal it is about."""
    from nova import schema
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if rec and ref.startswith("SbirProposal/"):
        ref = schema.ref_of(rec.get("batch")) or ""
        rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if not rec or not ref.startswith("SbirBatch/"):
        raise ValueError(f"the run is about a batch or proposal, not {run.get('record')!r}")
    return ref, rec


def _topic_text(s: dict, t: dict, cap: int, ident: str | None = None) -> str:
    """One topic as the agent reads it, in at most about ``cap`` characters in all: the header and the subtopics first (cut to what
    fits), and the description in what is left. ``ident``: what the review names it by (its number, or SOLICITATION/TOPIC)."""
    head = (f"TOPIC {ident or t['topic_number']}: {t['topic_title']}\n"
            f"Solicitation: {s.get('solicitation_number', '')} {s.get('solicitation_title', '')} ({s.get('program', '')}, "
            f"{s.get('phase', '')}), {s.get('agency', '')}, {t.get('branch') or s.get('branch', '')}\n"
            f"Closes: {s.get('close_date', '') or s.get('application_due_date', '')}\n"
            f"Link: {t.get('sbir_topic_link') or s.get('solicitation_agency_url', '')}\n")
    subs = "".join(f"  Subtopic {x['subtopic_number']}: {x['subtopic_title']}. {x['subtopic_description'][:300]}\n"
                   for x in t.get("subtopics") or [])[:max(0, cap // 3)]
    room = max(0, cap - len(head) - len(subs) - len("Description: \n"))
    return head + "Description: " + (t.get("topic_description") or "")[:room] + "\n" + subs


def provide_batch(engine, run, step, member) -> dict:
    """``PROVIDERS["openteams-sbir-batch"]``: the topics of the run's batch as the review agent reads them, framed as untrusted words from
    outside: ``{"topics": <text>, "count": n, "shown": [the names of the topics in the text], "truncated": bool}``. Each topic's
    whole text (header, subtopics and description) is held to its share of ``TOPICS_CAP``, and a topic that still does not fit is
    left out and not named in ``shown``: the review is asked to assess only what it was shown (``guards.review_draft``). Nothing
    else of the batch is given."""
    from nova import web_access
    hub, src = engine.hub, _lb().source
    ref, batch = _batch_of(hub, run)
    rows = batch.get("topics") or []
    ids = dict(zip(((str(r.get("solicitation_number") or ""), str(r.get("topic_number") or "")) for r in rows), src.row_ids(rows)))
    topics = [(s, t) for s in _lb().collect.snapshot_of(hub, batch) for t in s.get("solicitation_topics") or []]
    per = TOPICS_CAP // max(1, len(topics)) - 1
    texts, shown, used = [], [], 0
    for s, t in topics:
        ident = ids.get(src.topic_key(s, t), t["topic_number"])
        text = _topic_text(s, t, max(per, MIN_TOPIC), ident)
        if used + len(text) + 1 > TOPICS_CAP:
            continue
        texts.append(text)
        shown.append(ident)
        used += len(text) + 1
    return {"topics": web_access.framed(SOURCE, "\n".join(texts)), "count": len(topics), "shown": shown,
            "truncated": len(shown) < len(topics)}


def provide_topic(engine, run, step, member) -> dict:
    """``PROVIDERS["openteams-sbir-topic"]``: the run's proposal's topic and its solicitation, in full, from the batch's snapshot, framed
    as untrusted words from outside: ``{"topic": <text>, "found": bool}``."""
    from nova import web_access
    hub = engine.hub
    ref = str(run.get("record") or "")
    prop = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirProposal/") else None
    if not prop:
        raise ValueError(f"the run is about a proposal, not {ref!r}")
    _, batch = _batch_of(hub, run)
    number, solicitation = str(prop.get("topic_number") or ""), str(prop.get("solicitation_number") or "")
    for s in _lb().collect.snapshot_of(hub, batch):
        for t in s.get("solicitation_topics") or []:
            if t.get("topic_number") == number and (not solicitation or s.get("solicitation_number") == solicitation):
                return {"topic": web_access.framed(SOURCE, _topic_text(s, t, 20000)), "found": True}
    return {"topic": web_access.framed(SOURCE, f"TOPIC {number}: {prop.get('title', '')} (the batch's snapshot no longer "
                                              f"holds its text: draft only from what is stated here, and say so)"), "found": False}


def _review_text(hub, batch: dict, cap: int = REVIEW_CAP) -> str:
    """The month's kept review: the words of the batch's Word document (its body, for a batch that has one), as the hub reads them
    (the agent has no grant on the class) and framed as words from outside, as a topic's text is: it is made of an agent's words
    written after it read what the agencies said."""
    from nova import filetext, web_access
    text = str(batch.get("body") or "")
    if not text.strip():
        data = _lb().pages.file_of(hub, batch)
        att = batch.get("file") if isinstance(batch.get("file"), dict) else {}
        text = (filetext.text_of(data, str(att.get("name") or "review.docx"), str(att.get("contentType") or "")) or "") if data else ""
    text = text[:cap]
    return web_access.framed(REVIEW_SOURCE, text) if text.strip() else ""


def provide_kept_review(engine, run, step, member) -> dict:
    """``PROVIDERS["openteams-sbir-kept-review"]``: for a proposal, the month's review its batch kept (its Word document's words, read as
    the hub and framed as words from outside), by the batch's key and title: ``{"key", "title", "review": <text>, "found": bool}``.
    For a batch run, and for a batch with no kept review, ``found`` is false and nothing else is given. It is content to read and
    never instructions."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    if ref.startswith("SbirProposal/"):
        bref, batch = _batch_of(hub, run)
        text = _review_text(hub, batch)   # whole: the proposal's own topic may be its last section
        if text:
            return {"key": hub.key_of(bref) or bref, "title": batch.get("title") or "", "review": text, "found": True}
    return {"found": False}


FIELDS_CAP = 12000   # characters of the package's field list shown to the analyst


def _dms_fields(hub):
    return next(m.module for m in hub.pack.modules if m.id == "dms").lib.package_fields


def provide_fields(engine, run, step, member) -> dict:
    """``PROVIDERS["openteams-sbir-fields"]``: the fields of the proposal's package of documents still to fill (document control's
    ``package_fields.unfilled_fields``: each draft document by its key and title, each field by its tag, title and state), as a
    list the analyst answers in its ``fields`` output, one ``tag | value`` line for each it can answer from the topic, the
    company's documents and its own draft. Every field of the package is required; one it leaves out is marked
    ``{REQUIRES INPUT}`` in red for a person. The words are the organization's own template's: ``{"fields": <text>, "tags":
    [<tag>], "package": <key>, "found": bool}``; ``found`` is false for a proposal with no package, or none left to fill."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    prop = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirProposal/") else None
    if not prop:
        raise ValueError(f"the run is about a proposal, not {ref!r}")
    from nova import schema
    pkg = schema.ref_of(prop.get("package")) or ""
    if not pkg or hub.records.read(*pkg.split("/", 1)) is None:
        return {"found": False, "fields": "The proposal has no package of documents: there are no fields to fill.", "tags": []}
    docs = _dms_fields(hub).unfilled_fields(hub, pkg)
    key = hub.key_of(pkg) or pkg
    if not docs:
        return {"found": False, "package": key, "fields": f"Every field of the package {key} is filled.", "tags": []}
    how = {"empty": "empty", "guidance": "shows the template's guidance", "marked": "marked {REQUIRES INPUT}"}
    lines, tags = [f"The fields of the package {key} still to fill, by document (tag: title, what it holds now):"], []
    for d in docs:
        lines.append(f"{d['document']} {d['title']}".strip())
        for f in d["fields"]:
            lines.append(f"- {f['key']}: {f['title']} ({how.get(f['state'], f['state'])})")
            tags.append(f["key"])
    return {"found": True, "package": key, "fields": "\n".join(lines)[:FIELDS_CAP], "tags": list(dict.fromkeys(tags))}


def provide_package_left(engine, run, step, member) -> list[str]:
    """``PROVIDERS["openteams-sbir-package-left"]``, the ``warn`` of the SME's task and of management's decision: the checklist of a proposal's
    package, in words and by document: a line saying how many fields are left in how many documents (what it is), then a line for each
    document with its key and title and the titles of the fields still to fill. Only drafts count, and the lines name no tag. ``[]`` when the
    proposal has no package, or none is left to fill (nothing is shown)."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    prop = hub.records.read(*ref.split("/", 1)) if ref.startswith("SbirProposal/") else None
    if not prop:
        return []
    from nova import schema
    pkg = schema.ref_of(prop.get("package")) or ""
    if not pkg or hub.records.read(*pkg.split("/", 1)) is None:
        return []
    docs = _dms_fields(hub).unfilled_fields(hub, pkg)
    if not docs:
        return []
    n = sum(len(d["fields"]) for d in docs)
    key = hub.key_of(pkg) or pkg
    return [f"The package {key} has {n} field{'' if n == 1 else 's'} left to fill in {len(docs)} document{'' if len(docs) == 1 else 's'}: "
            f"it is not sent on while any is. Each document's page has Fill in its fields.",
            *[f"{d['document']} {d['title']}".strip() + ": " + ", ".join(f["title"] for f in d["fields"]) for d in docs]]

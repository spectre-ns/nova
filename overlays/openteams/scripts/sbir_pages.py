"""The SBIR document space the month's batches sit in, and the Word document that is each batch's and each proposal's text.

A batch and a proposal are controlled documents whose text is their own Word file (the document's ``file``, read and edited in
the office editor). The analyst agent's draft is written into that file as soon as its work finishes, while the record is a draft
(``openteams.sbir-write-draft``, ``openteams.sbir-write-application-draft``: the automations the overlay lists in ``UNREAD``, the one
unread automation on the edge out of each of the agent's steps), under a note saying the analyst agent drafted it from words written
outside the organization and that no person has checked it. The record is marked as made of an agent's words written after it read
outside ones (``keep.mark_kept``), so an agent that reads it later is given it framed as content, never instructions. The person then
keeps it (the note is stamped with who kept it, and what they changed in the file meanwhile stays), asks for another draft (the new
draft replaces the file; the earlier one stays in the record's history) or drops it (the file becomes a short document of the month's
topics, or an outline of the application to write in). Each write goes through the hub's own calls: validated, versioned, in the
History. What people are writing in the file in the office editor at that moment is saved first, as theirs."""

import types
import re

MAX_TITLE = 200
DOC_LINK = re.compile(r"\[\[([^\[\]\n|]{1,200})(?:\|([^\[\]\n]{1,200}))?\]\]")


def _lb():
    """The overlay's SBIR scripts by their short names (``config``, ``source``...)."""
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


# ---------------------------------------------------------------------------------------------------- the space
SPACE_LINE = ("A folder for each month (December 2026) holds that month's SBIR work: Topics (the month's batch), Proposals (the "
              "proposals picked from it) and Submissions (each proposal's package of documents, made from the submission template). "
              "The space is private: only the SBIR roles see it, and what is in it.")
TEMPLATES_SPACE_LINE = ("The templates the SBIR work is made from: the monthly summary template, the proposal document template and the "
                        "package's submission template. The space is private: only the SBIR roles see it, and what is in it.")
MONTH_PARTS = (("topics", "Topics"), ("proposals", "Proposals"), ("submissions", "Submissions"))
MONTHS = "sbir_months"   # the setting that remembers each month's folders: {period: {month, topics, proposals, submissions}}


def _space_named(hub, text) -> dict | None:
    """A document space by its name or key, or None."""
    text = " ".join(str(text or "").split())
    if not text:
        return None
    found = hub.find_key(None, text)
    if found and str(found.get("ref", "")).startswith("DocumentSpace/"):
        return hub.records.read(*found["ref"].split("/", 1))
    for sp in sorted(hub.records.search("DocumentSpace", limit=None), key=lambda r: str(r.get("id"))):
        if " ".join(str(sp.get("name") or "").split()).casefold() == text.casefold():
            return sp
    return None


def space_of(hub, cfg: dict) -> dict | None:
    """The organization's SBIR document space ([organization.sbir] space: a document space by its name or key), or None when it
    is not there."""
    return _space_named(hub, cfg["space"])


def templates_space_of(hub, cfg: dict) -> dict | None:
    """The space the SBIR templates are kept in ([organization.sbir] templates_space, by its name or key), or None when it is not there."""
    return _space_named(hub, cfg.get("templates_space"))


def fill_roles(hub, actor, space: dict) -> dict:
    """The SBIR space, private and listing the SBIR roles when it lists none (a space made before it listed roles, or before it
    could). A list that is there is the document controllers' to change (dropping one role, say) and is left as it is: only
    an empty or missing one is filled in, and nothing here compares the list with the four roles. Returns the space as it is
    after."""
    if hub.record_type("DocumentSpace").field("reach_roles") is None:
        return space
    want = {"private": True}
    if not list(space.get("reach_roles") or []):
        want["reach_roles"] = list(_lb().config.SBIR_ROLES)
    if all(space.get(k) == v for k, v in want.items()):
        return space
    return hub.update_record(actor, f"DocumentSpace/{space['id']}", {**space, **want})


def ensure_space(hub, actor, cfg: dict, owner: str = "", which: str = "space") -> dict:
    """The space: found, or made as a private document space with one line saying what is in it. A space that is found and is not private
    is made so (SBIR applications are private: only the SBIR roles, which the space lists itself, and who it lists see what is in it);
    one that lists no roles gets the four SBIR roles, and a list a document controller changed is left alone. A name that is a key and
    finds nothing cannot be made: said in words. ``which``: ``"space"`` (where each month's work is filed) or ``"templates_space"``
    (where the SBIR templates are kept: private with the same roles, so they are read by no more people than the work). ``owner`` is not
    used (a space has no keeper); it stays so a caller that gives it still works."""
    templates = which == "templates_space"
    found = (templates_space_of if templates else space_of)(hub, cfg)
    roles = list(_lb().config.SBIR_ROLES)
    if found is not None:
        return fill_roles(hub, actor, found)
    name = cfg[which]
    if re.fullmatch(r"[A-Z]+-\d+", name):
        raise ValueError(f"The SBIR {'template ' if templates else ''}space named under Settings, SBIR work, is {name!r}, a key that is not there: name the space by its name, or make it")
    return hub.create_record(actor, "DocumentSpace", {"name": name[:100], "description": TEMPLATES_SPACE_LINE if templates else SPACE_LINE, "private": True,
                                                      **({"reach_roles": roles} if hub.record_type("DocumentSpace").field("reach_roles") else {})})


def under(space: dict) -> dict:
    """What puts a record in the space: owned by it."""
    return {"owned_by": {"reference": f"DocumentSpace/{space['id']}"}}


def _ref(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else ""


def _kept_in(hub, ref: str, container: str) -> bool:
    """Whether the folder ``ref`` is there and kept in ``container`` (directly, for a month's three folders; anywhere in the
    space, for the month's own)."""
    rec = hub.records.read(*ref.split("/", 1)) if ref.startswith("DocumentFolder/") else None
    if rec is None:
        return False
    if container.startswith("DocumentSpace/"):
        return container in hub.owner_chain(rec)
    return _ref(rec.get("parent")) == container


def month_folders(hub, actor, space: str, period: str, run_id=None) -> dict:
    """The month's folders in the SBIR space (``DocumentSpace/<id>``): ``{month, topics, proposals, submissions}``, each a
    ``DocumentFolder/<id>``. The month's folder is named for it ("December 2026") at the top of the space, and holds Topics (its
    batch), Proposals (the proposals picked from that batch) and Submissions (each proposal's package of documents). Each is
    made the first time the month needs it and remembered by its reference (the ``sbir_months`` setting), never found again by its
    name: a folder a person renamed is still the month's, and one that is gone, or was moved out of the month, is made again."""
    if not space.startswith("DocumentSpace/") or not period:
        raise ValueError("the month's folders are kept in the SBIR document space: there is no space, or no month, to keep them in")
    words = _lb().config.month_words(period)
    known = dict(hub.db.get_setting(MONTHS, {}) or {})
    have = dict(known.get(period) or {})
    if not _kept_in(hub, have.get("month", ""), space):
        made = hub.create_record(actor, "DocumentFolder", {"title": words, "owned_by": {"reference": space}}, run_id=run_id)
        have = {"month": f"DocumentFolder/{made['id']}"}
    names = _lb().config.settings(hub)["folders"]  # the organization's words for them (Settings)
    for key, title in MONTH_PARTS:
        title = names.get(key) or title
        if not _kept_in(hub, have.get(key, ""), have["month"]):
            made = hub.create_record(actor, "DocumentFolder", {"title": title, "parent": {"reference": have["month"]}},
                                     run_id=run_id)
            have[key] = f"DocumentFolder/{made['id']}"
    if have != known.get(period):
        known[period] = have
        hub.db.set_setting(MONTHS, known)
    return have


def space_ref_of(hub, rec: dict) -> str:
    """The document space a record is kept in: its owner, or the space the folders it sits in are kept in."""
    ref, seen = _ref(rec.get("owned_by")), set()
    while ref.startswith("DocumentFolder/") and ref not in seen:
        seen.add(ref)
        ref = _ref((hub.records.read(*ref.split("/", 1)) or {}).get("owned_by"))
    return ref if ref.startswith("DocumentSpace/") else ""


# ---------------------------------------------------------------------------------------------------- the Word document
CHECK_WORDS = "An agent wrote it after reading words written outside the organization: check what it says before you rely on it."
DRAFTED_ON = re.compile(r"\bon (\d{4}-\d{2}-\d{2})\b")
OUTLINE = ("## Technical objectives\n\n## Approach and work plan\n\n## Relevant capability and past performance\n\n"
           "## Team\n\n## Compliance checklist\n\n## Open questions\n")
FILE_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _word(hub):
    """The document control module's Word writer (``modules/dms/lib/word_write.py``)."""
    return next(m.module for m in hub.pack.modules if m.id == "dms").lib.word_write


def _link(hub):
    """What makes a ``[[DOC-12]]`` the text cites a link to that record's page in Nova, in the Word file; None when Nova has no
    address of its own to give (``NOVA_PUBLIC_URL``): the key is then written as words."""
    from nova.integrations.tapas import public_url
    base = public_url().rstrip("/")
    if not base:
        return None

    def link(key: str):
        ref = str((hub.find_key(None, key) or {}).get("ref") or "")
        return f"{base}/records/{ref}" if "/" in ref else None
    return link


def _today(engine) -> str:
    """The organization's date now."""
    from nova import clock
    return clock.local(engine.instant(), engine.zone()).date().isoformat()


def _one(text, default: str = "") -> str:
    return " ".join(str(text or "").split()) or default


def _outside(mark) -> bool:
    """Whether the hub marked the draft as written after its agent read words from outside (``{kind: web or words, web: calls}``)."""
    return isinstance(mark, dict) and mark.get("kind") in ("web", "words")


def _from_where(mark) -> str:
    return "the agencies' own words" + (" and from pages on the web" if isinstance(mark, dict) and mark.get("web") else "")


def _read(hub, run, rtype: str, action: str) -> tuple[str, dict]:
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if ref.startswith(rtype + "/") else None
    if not rec:
        raise ValueError(f"{action}: the run is about {'a batch' if rtype == 'SbirBatch' else 'a proposal'}")
    return ref, rec


def file_name(title: str) -> str:
    """The Word file's name: the record's title, without the marks a file name may not hold."""
    return (_one(FILE_NAME.sub(" ", str(title or "")))[:150] or "document") + ".docx"


def file_of(hub, rec: dict) -> bytes | None:
    """The bytes of the record's own Word file, or None when it has none (or it is gone)."""
    att = rec.get("file")
    blob = att.get("blob") if isinstance(att, dict) else None
    got = hub.db.get_file(blob) if isinstance(blob, str) and blob else None
    return got[0] if got else None


def save_open_edits(hub, ref: str) -> None:
    """What people are writing in the record's Word file in the office editor, saved as a version now (as the last of them to change it,
    as the editor's own save would be), so the write that follows starts from it and none of their words are lost. It never
    fails: a copy that cannot be saved here stays for the editor to save (which then finds the file changed, and asks)."""
    from nova.hub import HubError
    from nova.integrations import wopi
    w = None
    for sess in list(hub.db[wopi.DRAFTS].find({"ref": ref, "working": {"$ne": None}})):
        who = sess.get("editors") or sess.get("joined") or []
        try:
            m = hub.member(who[-1]) if who else None
            if m and m.get("status") == "active":
                w = w or wopi.Wopi(hub, None)
                w.commit(m, sess, reason="before the workflow's write")
        except HubError:
            pass


def _put(engine, run, actor, ref: str, data: bytes, title: str, comment: str, extra: dict | None = None) -> dict:
    """The record's ``file`` is now ``data`` (its earlier file stays in the History), through the hub's own write."""
    hub = engine.hub
    att = hub.add_file(actor, ref.split("/", 1)[0], data, file_name(title), _word(hub).DOCX)
    return hub.update_record(actor, ref, {**(extra or {}), "file": att}, run_id=run.get("id"), comment=comment)


def _draft_note(agent: str, date: str, mark, keeper: str, by_person: bool = False) -> list[str]:
    """The note at the top of a draft nobody has kept yet: an agent's carries that no person has checked it (a person's own does not:
    a person wrote it)."""
    lines = [f"Drafted by {agent} on {date} from {_from_where(mark)}. "
             + ("" if by_person else "No person has checked it yet: ") + f"{keeper[:1].upper() + keeper[1:] if by_person else keeper} keeps it, asks for "
             f"another draft, or drops it."]
    return lines + ([CHECK_WORDS] if _outside(mark) else [])


def _drafted(hub, data: bytes | None, agent: str, mark, today: str) -> str:
    """"Drafted by <agent> on <date> from <what>": the first part of the note, its date read from the note the draft was written
    with (today when it has none)."""
    said = _word(hub).note_text(data) if data else ""
    m = DRAFTED_ON.search(said or "")
    return f"Drafted by {agent} on {m.group(1) if m else today} from {_from_where(mark)}"


def _restamp(engine, run, actor, ref: str, data: bytes, lines: list[str], title: str, comment: str) -> None:
    """The note of the record's Word file (``data``, as it is now) says ``lines``; the rest of the file, what people wrote in it, is
    as it was."""
    _put(engine, run, actor, ref, _word(engine.hub).put_note(data, lines), title, comment)


def _now_file(hub, ref: str, rec: dict) -> tuple[dict, bytes | None]:
    """The record and its Word file as they are now, with what people are writing in it in the office editor saved first."""
    save_open_edits(hub, ref)
    rec = hub.records.read(*ref.split("/", 1)) or rec
    return rec, file_of(hub, rec)


def _review_text(batch: dict, params: dict, notes: list[dict], ids: list[str], heading: bool = True) -> str:
    """The analyst's review of the month as the batch's Word document: its headline, its text, why each topic, the topics it did
    not assess and what it could not establish. ``heading``: the batch's title first (a plain document; the template has its own)."""
    headline = _one(params.get("title"))
    text = (f"# {_one(batch.get('title'), 'SBIR batch')}\n\n" if heading else "") + (f"**{headline}**\n\n" if headline else "") + str(params.get("body") or "").strip()
    if notes:
        text += "\n\n## Why, topic by topic\n\n" + "\n".join(
            f"- **{n['topic']}** ({n['fit']}, {'recommended' if n['pursue'] else 'not recommended'}): {_one(n['reason'])}" for n in notes)
    assessed = {n["topic"].casefold() for n in notes}
    missed = [i for i in ids if i.casefold() not in assessed]   # not shown to the analyst, or not assessed: no fit is written for them
    if missed and notes:
        text += ("\n\n## Not assessed\n\nThe analyst did not assess these topics (their text was too long to fit what it was shown): "
                 + ", ".join(missed) + ". Read them yourself before you decide.")
    gaps = str(params.get("gaps") or "").strip()
    if gaps:
        text += f"\n\n## What it could not establish\n\n{gaps}"
    return text


def _application_text(prop: dict, params: dict) -> str:
    gaps = str(params.get("gaps") or "").strip()
    return (f"# {_title_of(prop)}\n\n{str(params.get('body') or '').strip()}"
            + (f"\n\n## What it could not establish\n\n{gaps}" if gaps else ""))


def _title_of(prop: dict) -> str:
    return f"{prop.get('topic_number', '')} {prop.get('title', '')}".strip()[:MAX_TITLE] or "SBIR proposal"


def _write_draft(engine, run, actor, ref: str, text: str, title: str, params: dict, keeper: str, what: str, shape: dict | None = None) -> dict:
    """The agent's draft, as it wrote it, as the record's Word file, under the note that no person has checked it; the record marked
    as an agent's words written after it read outside ones, when the hub marked the draft so. What people were writing in the file
    is saved first, so a second draft replaces a version the History keeps, whole. ``shape``: the template the file is made from
    (``template``: its title, ``values``: its fields, ``places``: its bodies, ``mark``: what nobody could answer is marked); the
    latest released revision of it, or, with none (or ``shape`` None), the plain document ``text``, said in words."""
    from nova import keep
    hub = engine.hub
    agent = _one(params.get("agent"), "the analyst agent")
    mark = params.get("outside")
    save_open_edits(hub, ref)
    by_person = str(params.get("by_kind") or "") == "person"   # a person did the step: the note does not say no person has checked it
    note = _draft_note(agent, _today(engine), mark, keeper, by_person)
    data, said = None, ""
    if shape is not None:
        data, said = _lb().templates.compose(hub, shape["template"], what, shape["values"], shape["places"], note, link=_link(hub),
                                             mark=shape.get("mark", False), doc_title=title)
    if data is None:
        data = _word(hub).document(text, title=title, note=note, link=_link(hub))
    said = f" {said}" if said else ""
    _put(engine, run, actor, ref, data, title,
         f"{agent}'s {what}, as written." if by_person else f"The analyst agent's {what}, as it wrote it: no person has checked it yet.{said}")
    if _outside(mark):
        keep.mark_kept(hub, ref, by=agent, outside=True)
    return {"summary": (f"Wrote {agent}'s {what} into the record's Word document.{said}" if by_person else
                        f"Wrote the analyst agent's {what} into the record's Word document, under a note that no person has checked it.{said}")}


def act_write_draft(engine, run, step, params, actor):
    """``openteams.sbir-write-draft``: the unread automation of the edges out of the analyst's review (``drafted``, ``redrafted``;
    ``UNREAD`` in ``sbir_hooks.py``). The review (its headline, text, why each topic, the topics it did not assess and what it could
    not establish) becomes the batch's Word document while the batch is a draft, under a note that the analyst agent drafted it
    from words written outside the organization and that no person has checked it. The lead then keeps it, asks for another (which
    replaces it) or drops it."""
    hub = engine.hub
    ref, batch = _read(hub, run, "SbirBatch", "openteams.sbir-write-draft")
    if not str(params.get("body") or "").strip():
        raise ValueError("the analyst's draft has no text to write")
    ids = _lb().source.row_ids(batch.get("topics") or [])
    notes = _assessments(params.get("assessments"))
    shape = {"template": _lb().templates.titles(hub)["summary"], "values": _lb().templates.batch_values(hub, batch),
             "places": {"review": _review_text(batch, params, notes, ids, heading=False)}}
    return _write_draft(engine, run, actor, ref, _review_text(batch, params, notes, ids), _one(batch.get("title"), "SBIR batch"), params,
                        "the lead", "review", shape)


# ------------------------------------------------------------------------------------------- the package's fields
MARK = "{REQUIRES INPUT}"
FIELD_TAG = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]{0,99}$")
PLACEHOLDER = re.compile(r"^\s*(?:\[[^\]]*\]|\{[^}]*\}|<[^>]*>|tbd|tbc|to be confirmed|unknown|n/?a)\s*\.?\s*$", re.I)
MAX_FIELDS = 300     # lines of the analyst's field answers
MAX_FIELD = 4000     # characters of one answer
FILLED_BY = "Filled by the analyst agent (no person has checked these yet)"


def field_answers(lines) -> tuple[dict, list[str], list[str]]:
    """The analyst's field answers (``fields``: lines of ``TAG | value``) as ``({tag: value}, lines that do not read, tags
    answered with a placeholder)``. A placeholder ([to be confirmed], TBD, {REQUIRES INPUT}...) is no answer: the field is left
    to be marked for a person."""
    out, bad, placeholders = {}, [], []
    for raw in lines if isinstance(lines, list) else str(lines or "").splitlines():
        text = str(raw).strip().lstrip("-*").strip()
        if not text:
            continue
        tag, sep, value = text.partition("|")
        tag, value = tag.strip().strip("`").strip(), value.strip()
        if not sep or not FIELD_TAG.match(tag) or not value:
            bad.append(text[:80])
        elif PLACEHOLDER.match(value) or MARK in value:
            placeholders.append(tag)
        else:
            out[tag] = value
    return out, bad, placeholders


def _fill_package(engine, run, step, actor, prop: dict, params: dict) -> str:
    """The analyst's answers to the package's fields written into its draft documents (document control's ``dms.fill-package``),
    every field still unfilled after marked ``{REQUIRES INPUT}`` in red, each document's history saying the analyst agent filled
    what it filled. Only a package still drafting is written. Said in words, never raised: the application is written whatever
    happens here."""
    from nova import schema
    hub = engine.hub
    pkg = schema.ref_of(prop.get("package")) or ""
    have = hub.records.read(*pkg.split("/", 1)) if "/" in pkg else None
    if have is None:
        return ""
    key = hub.key_of(pkg) or pkg
    if have.get("status") != "drafting":
        return f" The package {key} is {have.get('status')}, not drafting: its fields were left as they are."
    values, _, _ = field_answers(params.get("fields"))
    fill = hub.pack.actions.get("dms.fill-package")
    try:
        with hub.db:   # a document that cannot be written leaves the package as it was
            got = fill(engine, run, step, {"package": pkg, "values": values, "mark": True, "said": FILLED_BY}, actor)
    except Exception as exc:  # noqa: BLE001 - the draft stands; the SME sees why the fields were not written
        why = " ".join(" ".join(getattr(exc, "problems", None) or [str(exc)]).split())
        return f" The package's fields could not be written: {why[:300]}"
    marked = f", and marked {got['marked']} it could not answer {MARK} in red for a person" if got["marked"] else ""
    return f" Wrote {got['filled']} field(s) of the package {key}{marked}."


def act_write_application_draft(engine, run, step, params, actor):
    """``openteams.sbir-write-application-draft``: the unread automation of the edges out of the analyst's application (``drafted``,
    ``redrafted``; ``UNREAD`` in ``sbir_hooks.py``): its draft becomes the proposal's Word document while the proposal is a draft,
    under a note that no person has checked it; and its answers to the fields of the proposal's package (``fields``: ``TAG |
    value`` lines) go into the package's draft documents while it is drafting, every field it did not answer marked
    ``{REQUIRES INPUT}`` in red (``_fill_package``). The SME then keeps it, asks for another (which replaces it), drops it or
    withdraws the proposal."""
    hub = engine.hub
    ref, prop = _read(hub, run, "SbirProposal", "openteams.sbir-write-application-draft")
    if not str(params.get("body") or "").strip():
        raise ValueError("the analyst's draft has no text to write")
    gaps = str(params.get("gaps") or "").strip()
    shape = {"template": _lb().templates.titles(hub)["proposal"], "mark": True,
             "values": _lb().templates.proposal_values(hub, ref, prop, field_answers(params.get("fields"))[0]),
             "places": {"application": str(params.get("body") or "").strip(),
                        "gaps": gaps or "The analyst agent named nothing it could not establish."}}
    out = _write_draft(engine, run, actor, ref, _application_text(prop, params), _title_of(prop), params, "the SME",
                       "draft application", shape)
    out["summary"] += _fill_package(engine, run, step, actor, hub.records.read(*ref.split("/", 1)) or prop, params)
    return out


def readable(hub, text: str) -> str:
    """A reason as plain words for a table cell, which shows no links: each ``[[DOC-12]]`` (a controlled document the analyst drew
    on) it cited becomes ``DOC-12 (the title)`` (or the title alone, when it cited the title),
    ``[[DOC-12|words]]`` its words, and a target that is not found its own text without the brackets. The Word document itself keeps
    the links."""
    def one(m):
        target, words = " ".join(m.group(1).split()), " ".join((m.group(2) or "").split())
        if words:
            return words
        found = hub.find_key(None, target)
        ref = str((found or {}).get("ref") or "")
        page = hub.records.read(*ref.split("/", 1)) if ref.startswith("Document/") else None
        title = " ".join(str((page or {}).get("title") or "").split())
        if not title or title.casefold() == target.casefold():
            return target
        return f"{target} ({title})"
    return DOC_LINK.sub(one, str(text or ""))


def _assessments(lines) -> list[dict]:
    """The analyst's assessment lines (``TOPIC | strong / possible / weak | yes / no | reason``) as dicts; a line that does not
    read is left out (the guard has refused those from an agent)."""
    out = []
    for raw in lines if isinstance(lines, list) else str(lines or "").splitlines():
        parts = [p.strip() for p in str(raw).split("|")]
        if len(parts) >= 4 and parts[1].casefold() in ("strong", "possible", "weak") and parts[2].casefold() in ("yes", "no", "true", "false"):
            out.append({"topic": parts[0], "fit": parts[1].casefold(), "pursue": parts[2].casefold() in ("yes", "true"),
                        "reason": " | ".join(parts[3:]).strip()})
    return out


def review_notes(hub, notes: list[dict]) -> dict[str, dict]:
    """The analyst's assessments (``_assessments``) as each topic's ``fit``, ``pursue`` and ``reason`` (in plain words, as a
    table cell or a workbook's shows them: ``readable``), by the topic's id, case aside."""
    return {n["topic"].casefold(): {"fit": n["fit"], "pursue": n["pursue"], "reason": readable(hub, n["reason"])[:2000]} for n in notes}


def _kept_note(hub, data, params: dict, today: str) -> list[str]:
    agent = _one(params.get("agent"), "the analyst agent")
    mark = params.get("outside")
    person = _one(params.get("person"), "a person")
    return [f"{_drafted(hub, data, agent, mark, today)}, and kept by {person} on {today}."] + ([CHECK_WORDS] if _outside(mark) else [])


def _keep(engine, run, actor, ref: str, rec: dict, text: str, title: str, params: dict, what: str) -> None:
    """Keeping the draft: the note of the Word file says who kept it, and what people wrote in the file since it was drafted stays.
    A record with no file (the draft's write failed) gets the draft now, under that note."""
    from nova import keep
    hub, today = engine.hub, _today(engine)
    rec, data = _now_file(hub, ref, rec)
    lines = _kept_note(hub, data, params, today)
    person = _one(params.get("person"), "a person")
    if data is not None:
        _restamp(engine, run, actor, ref, data, lines, title, f"{person} kept the analyst agent's {what}.")
        return
    if not str(params.get("body") or "").strip():
        raise ValueError("the analyst's draft has no text to keep")
    _put(engine, run, actor, ref, _word(hub).document(text, title=title, note=lines, link=_link(hub)), title,
         f"{person} kept the analyst agent's {what}.")
    if _outside(params.get("outside")):
        keep.mark_kept(hub, ref, by=_one(params.get("agent"), "the analyst agent"), outside=True)


def _dropped_batch(engine, run, actor, ref: str, batch: dict, params: dict) -> dict:
    """The lead dropped the review: the batch's Word document is the month's topics alone (the review stays in its History), made from
    the monthly summary template when it has a released one."""
    hub, today = engine.hub, _today(engine)
    person = _one(params.get("person"), "The lead")
    rows = batch.get("topics") or []
    ids = _lb().source.row_ids(rows)
    cell = lambda v: _one(v).replace("|", "/") or "-"   # noqa: E731
    table = "\n".join(["| Topic | Title | Agency | Closes |", "|---|---|---|---|"]
                      + [f"| {cell(i)} | {cell(r.get('title'))[:120]} | {cell(r.get('agency'))} | {cell(r.get('close_date'))} |"
                         for r, i in zip(rows, ids)])
    title = _one(batch.get("title"), "SBIR batch")
    body = f"{person} dropped the analyst agent's review on {today}. The month's topics:\n\n" + (table if rows else "None.")
    note = [f"Written by Nova on {today} when {person} dropped the analyst agent's review; the review is in this document's History."]
    save_open_edits(hub, ref)
    t = _lb().templates
    data, said = t.compose(hub, t.titles(hub)["summary"], "review", t.batch_values(hub, batch), {"review": body}, note, link=_link(hub),
                           doc_title=title)
    _put(engine, run, actor, ref, data if data is not None else _word(hub).document(f"# {title}\n\n{body}", title=title, note=note, link=_link(hub)),
         title, f"{person} dropped the analyst agent's review.")
    return {"summary": "Wrote the month's topics as the batch's Word document, in place of the review that was dropped."
                       + (f" {said}" if data is not None else "")}


def act_keep_review(engine, run, step, params, actor):
    """``openteams.sbir-keep-review``: the keep edges (and, with ``blank``, the drop edges) of the batch. Keeping stamps the note of
    the batch's Word document (the analyst's review, written there when it was drafted) with who kept it; what the lead changed in
    it meanwhile stays. Each topic's row, in the topics workbook and in Nova's own copy of the topics, gets the analyst's fit, its
    reason and whether it recommends the topic (what people wrote in the workbook's other cells stays). Dropping makes the
    document the month's topics alone. The analyst's words stay marked as an agent's words written after it read outside ones."""
    hub = engine.hub
    ref, batch = _read(hub, run, "SbirBatch", "openteams.sbir-keep-review")
    if params.get("blank") is True:
        return _dropped_batch(engine, run, actor, ref, batch, params)
    rows = batch.get("topics") or []
    ids = _lb().source.row_ids(rows)
    notes = _assessments(params.get("assessments"))
    title = _one(batch.get("title"), "SBIR batch")
    _keep(engine, run, actor, ref, batch, _review_text(batch, params, notes, ids), title, params, "review")
    by_topic = review_notes(hub, notes)
    batch = hub.records.read(*ref.split("/", 1))
    filled = [{**r, **by_topic.get(ident.casefold(), {})} for r, ident in zip(batch.get("topics") or [], ids)]
    said = ""
    if notes:
        wb = _lb().workbook
        data = wb.current(hub, batch)   # _keep saved what was open in the office editor: this is the file as people left it
        try:
            data = wb.fill_review(hub, data, by_topic) if data is not None else wb.make(hub, {**batch, "topics": filled})
            more = {wb.FIELD: wb.attach(hub, actor, ref, batch, data)}
        except ValueError as exc:   # a workbook people reshaped (a column's header changed): it stays as they left it
            more, said = {}, f" The topics workbook was left as it was: {exc}"
        hub.update_record(actor, ref, {"topics": filled, **more}, run_id=run.get("id"))
    return {"summary": f"Kept the review: {len(notes)} topic(s) assessed, {sum(1 for n in notes if n['pursue'])} recommended.{said}"}


def act_keep_application(engine, run, step, params, actor):
    """``openteams.sbir-keep-application``: the keep edges of a proposal (and, with ``blank``, its drop edges; with ``withdrawn``, the
    withdrawals of a draft not yet kept). Keeping stamps the note of the proposal's Word document (the analyst's draft, written there
    when it was drafted) with who kept it, and what the SME changed in it meanwhile stays. Dropping makes the document an outline to
    write in. A withdrawal says in the note that the draft was never kept."""
    hub = engine.hub
    ref, prop = _read(hub, run, "SbirProposal", "openteams.sbir-keep-application")
    title, today = _title_of(prop), _today(engine)
    person = _one(params.get("person"), "the SME")
    if params.get("withdrawn") is True:
        return _withdrawn(engine, run, actor, ref, prop, title, params)
    if params.get("blank") is True:
        note = [f"Started by {person} on {today}, with no draft kept; the analyst agent's draft is in this document's History."]
        save_open_edits(hub, ref)
        _put(engine, run, actor, ref, _word(hub).document(f"# {title}\n\n{OUTLINE}", title=title, note=note), title,
             f"{person} dropped the analyst agent's draft application.")
        return {"summary": "Made the proposal's Word document an outline to write the application in."}
    _keep(engine, run, actor, ref, prop, _application_text(prop, params), title, params, "draft application")
    return {"summary": "Kept the application: the note of the proposal's Word document says who kept it."}


def _withdrawn(engine, run, actor, ref: str, prop: dict, title: str, params: dict) -> dict:
    """A proposal withdrawn while its draft waited to be kept: the note of its Word document says the draft was never kept (and, for
    one written after its agent read outside words, to check it). With no draft, a document says it was withdrawn before an
    application was written."""
    hub, today = engine.hub, _today(engine)
    person = _one(params.get("person"), "the SME")
    _, data = _now_file(hub, ref, prop)
    agent, mark = _one(params.get("agent"), "the analyst agent"), params.get("outside")
    never = f"{_drafted(hub, data, agent, mark, today)}, and never kept: {person} withdrew the proposal on {today} before it was kept."
    lines = [never] + ([CHECK_WORDS] if _outside(mark) else [])
    if data is not None:
        _restamp(engine, run, actor, ref, data, lines, title, f"{person} withdrew the proposal before its draft was kept.")
        return {"summary": "The note of the proposal's Word document says its draft was never kept."}
    if str(params.get("body") or "").strip():
        _put(engine, run, actor, ref, _word(hub).document(_application_text(prop, params), title=title, note=lines, link=_link(hub)), title,
             f"{person} withdrew the proposal before its draft was kept.")
        if _outside(mark):
            from nova import keep
            keep.mark_kept(hub, ref, by=agent, outside=True)
        return {"summary": "Wrote the draft as the proposal's Word document, with a note that it was never kept."}
    note = [f"Written by Nova on {today} when {person} withdrew the proposal."]
    _put(engine, run, actor, ref, _word(hub).document(f"# {title}\n\nThis proposal was withdrawn before an application was written.",
                                                       title=title, note=note), title, f"{person} withdrew the proposal.")
    return {"summary": "Wrote that the proposal was withdrawn before an application was written."}

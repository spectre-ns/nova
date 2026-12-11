"""The two Word templates the words of a batch's and a proposal's own Word file come from, and the use of them.

A template is a controlled document (document control's ``Document``, marked as a template, kept directly in the SBIR templates space,
the private space ``templates_space`` names) whose file is a Word file with fill-in fields (content controls), reviewed and released like any other, so
what the organization's documents look like is owned by document control and not by this code. Their titles are the settings
``summary_template`` and ``proposal_template`` of ``[organization.sbir]`` (``sbir_config``):

* the monthly summary template: a title, the fields ``month``, ``topic_count``, ``programs``, ``lead`` and ``date``, a place
  ``topics`` for the table of the month's topics (document control's ``dms.write-table``, called by the batch's workflow), a place
  ``summary`` for the sentences about what people decided, and a place ``review`` for the analyst's review once kept;
* the proposal document template: the fields ``proposal_key``, ``topic_number``, ``topic_title``, ``agency``, ``program_phase``,
  ``sme``, ``lead`` and ``month``, a place ``application`` for the application and a place ``gaps`` for what could not be
  established.

A place is a field on a line of its own that takes a body: headings, paragraphs and tables (document control's
``word_write.fill_place``). Both are made here in code (invented words, no file kept in the repository), by the demo (released by
two different people) and by an overlay upgrade (as drafts, for a person to release).

``compose`` makes a document from the latest *released* revision of a template, never a draft one: a new revision applies to the
next document made. With no released template it says so in words and the caller writes the plain document it always did. Nothing
here raises for a template that is missing or cannot be used."""

import re

DOTX = "dotx"

# (tag, name Word shows, what to write in it, kind)
SUMMARY_FIELDS = (
    ("month", "Month", "The month, such as December 2026", "text"),
    ("topic_count", "New topics", "How many new topics there are", "text"),
    ("programs", "Programs", "The programs the topics belong to, such as SBIR and STTR", "text"),
    ("lead", "Lead", "Who leads this month's review", "text"),
    ("date", "Date", "Pick the date", "date"),
)
SUMMARY_PLACES = (
    ("topics", "Topics", "The month's topics as a table, with a drop-down to choose who each one goes to. Written when the lead keeps or drops the review."),
    ("summary", "Summary", "Two or three sentences about what people decided. Written when the batch closes."),
    ("review", "Review", "The analyst's review, once it is kept: its text, why each topic, and what it could not establish."),
)
SUMMARY_MARKDOWN = """# SBIR monthly summary

**Month:** ⟦month⟧

**New topics:** ⟦topic_count⟧

**Programs:** ⟦programs⟧

**Lead:** ⟦lead⟧

**Date:** ⟦date⟧

## Topics

⟦⟦topics⟧⟧

## Summary

⟦⟦summary⟧⟧

## Review

⟦⟦review⟧⟧
"""
PROPOSAL_FIELDS = (
    ("proposal_key", "Proposal", "The proposal's key, such as SBIR-12", "text"),
    ("topic_number", "Topic number", "The agency's number for the topic", "text"),
    ("topic_title", "Topic title", "The topic's title", "text"),
    ("agency", "Agency", "The agency the topic comes from", "text"),
    ("program_phase", "Program and phase", "The program and phase, such as SBIR Phase I", "text"),
    ("sme", "SME", "The subject-matter expert who writes the proposal", "text"),
    ("lead", "Lead", "Who leads the month's review", "text"),
    ("month", "Month", "The month the topic was reviewed, such as December 2026", "text"),
)
PROPOSAL_PLACES = (
    ("application", "Application", "The application: the analyst agent's draft, then the SME's own words."),
    ("gaps", "What it could not establish", "What the analyst agent could not establish from the company's documents."),
)
PROPOSAL_MARKDOWN = """# SBIR proposal

**Proposal:** ⟦proposal_key⟧

**Topic number:** ⟦topic_number⟧

**Topic title:** ⟦topic_title⟧

**Agency:** ⟦agency⟧

**Program and phase:** ⟦program_phase⟧

**SME:** ⟦sme⟧

**Lead:** ⟦lead⟧

**Month:** ⟦month⟧

## Application

⟦⟦application⟧⟧

## What it could not establish

⟦⟦gaps⟧⟧
"""
KINDS = (
    ("summary", "summary_template", "SBIR monthly summary", SUMMARY_MARKDOWN, SUMMARY_FIELDS, SUMMARY_PLACES,
     "The month's summary of new SBIR topics: the month, how many topics there are, their programs, a table of the topics, what people decided and, once "
     "it is kept, the analyst's review. A batch's own Word file is made from the latest released revision of this template. "
     "The words are invented."),
    ("proposal", "proposal_template", "SBIR proposal", PROPOSAL_MARKDOWN, PROPOSAL_FIELDS, PROPOSAL_PLACES,
     "A proposal's own Word file: its key, topic, agency, program and phase, SME, lead and month, then the application and what "
     "could not be established. A proposal's own Word file is made from the latest released revision of this template. The "
     "words are invented."),
)

PLACEHOLDER_STYLE = ('<w:style w:type="character" w:styleId="PlaceholderText"><w:name w:val="Placeholder Text"/>'
                     '<w:basedOn w:val="DefaultParagraphFont"/><w:uiPriority w:val="99"/><w:semiHidden/>'
                     '<w:rPr><w:color w:val="808080"/></w:rPr></w:style>')
_BLOCK = re.compile(r'<w:p>(<w:pPr>.*?</w:pPr>)?<w:r><w:t(?: xml:space="preserve")?>⟦⟦(\w+)⟧⟧</w:t></w:r></w:p>')
_RUN = re.compile(r'<w:r>(<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>)?<w:t(?: xml:space="preserve")?>([^<]*?)⟦(\w+)⟧([^<]*)</w:t></w:r>')


def _lb():
    import types
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


def _lib(hub):
    """The document control module's lib/ (Word writer, fields, office files)."""
    return next(m.module for m in hub.pack.modules if m.id == "dms").lib


def _one(text) -> str:
    return " ".join(str(text or "").split())


def _same(a, b) -> bool:
    return _one(a).casefold() == _one(b).casefold()


def _ref(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else ""


# ---------------------------------------------------------------------------------------------------- the two files
def _esc(text: str) -> str:
    from xml.sax.saxutils import escape
    return escape(text, {'"': "&quot;"})


def _placeholder(guidance: str) -> str:
    return f'<w:r><w:rPr><w:rStyle w:val="PlaceholderText"/></w:rPr><w:t>{_esc(guidance)}</w:t></w:r>'


def _field(n: int, tag: str, alias: str, guidance: str, kind: str) -> str:
    inner = ('<w:date><w:dateFormat w:val="yyyy-MM-dd"/><w:lid w:val="en-CA"/><w:storeMappedDataAs w:val="dateTime"/>'
             '<w:calendar w:val="gregorian"/></w:date>' if kind == "date" else "<w:text/>")
    return (f'<w:sdt><w:sdtPr><w:alias w:val="{_esc(alias)}"/><w:tag w:val="{tag}"/><w:id w:val="{n}"/><w:showingPlcHdr/>{inner}'
            f'</w:sdtPr><w:sdtContent>{_placeholder(guidance)}</w:sdtContent></w:sdt>')


def _place(n: int, tag: str, alias: str, guidance: str, ppr: str) -> str:
    return (f'<w:sdt><w:sdtPr><w:alias w:val="{_esc(alias)}"/><w:tag w:val="{tag}"/><w:id w:val="{n}"/><w:showingPlcHdr/></w:sdtPr>'
            f'<w:sdtContent><w:p>{ppr}{_placeholder(guidance)}</w:p></w:sdtContent></w:sdt>')


def build(hub, title: str, markdown: str, fields, places) -> bytes:
    """A Word template from ``markdown`` in the house style, each ``⟦tag⟧`` made a fill-in field of the table ``fields`` and each
    ``⟦⟦tag⟧⟧`` on a line of its own a place of the table ``places``, showing its guidance."""
    lib = _lib(hub)
    flat = lib.office_flip
    base = lib.word_write.document(markdown, title=title)
    zf = flat.open_zip(base)
    xml = flat.xml_text(zf, "word/document.xml")
    styles = flat.xml_text(zf, "word/styles.xml")
    ids = iter(range(101, 400))
    by_field = {tag: (alias, guidance, kind) for tag, alias, guidance, kind in fields}
    by_place = {tag: (alias, guidance) for tag, alias, guidance in places}
    xml = _BLOCK.sub(lambda m: _place(next(ids), m.group(2), *by_place[m.group(2)], m.group(1) or ""), xml)

    def inline(m):
        before = f"<w:r>{m.group(1) or ''}<w:t xml:space=\"preserve\">{m.group(2)}</w:t></w:r>" if m.group(2) else ""
        after = f"<w:r><w:t xml:space=\"preserve\">{m.group(4)}</w:t></w:r>" if m.group(4) else ""
        return before + _field(next(ids), m.group(3), *by_field[m.group(3)]) + after
    xml = _RUN.sub(inline, xml)
    assert "⟦" not in xml, "a field of the template is not in its table"
    styles = styles.replace("</w:styles>", PLACEHOLDER_STYLE + "</w:styles>")
    return flat.rewrite(base, {"word/document.xml": xml.encode("utf-8"), "word/styles.xml": styles.encode("utf-8")})


def monthly_summary(hub) -> bytes:
    """The invented monthly summary template, as a Word file."""
    kind = KINDS[0]
    return build(hub, kind[2], kind[3], kind[4], kind[5])


def proposal_document(hub) -> bytes:
    """The invented proposal document template, as a Word file."""
    kind = KINDS[1]
    return build(hub, kind[2], kind[3], kind[4], kind[5])


# ------------------------------------------------------------------------------------------------ finding a template
def titles(hub) -> dict:
    """The two templates' titles: the settings, else their defaults (a setting that cannot be read is no reason to stop)."""
    cfg = _lb().config
    try:
        s = cfg.settings(hub)
        return {"summary": s["summary_template"], "proposal": s["proposal_template"]}
    except ValueError:
        return {"summary": cfg.SUMMARY_TEMPLATE, "proposal": cfg.PROPOSAL_TEMPLATE}


def candidates(hub, title: str) -> list[dict]:
    """The documents marked as templates that carry ``title`` and are not put aside (superseded or discarded), by id."""
    rows = hub.records.search("Document", text=title, limit=None)
    return sorted((d for d in rows if d.get("template") and _same(d.get("title"), title)
                   and d.get("status") not in ("superseded", "discarded")), key=lambda d: str(d["id"]))


def released_data(hub, doc: dict) -> dict | None:
    """What the document held when it was last released (its data as that revision), or None when it never was. A document in
    force is that; one being revised is its last released version, never the draft."""
    if doc.get("status") == "released":
        return doc
    from nova.store import DESC
    for v in hub.db.record_versions.find({"type": "Document", "id": doc["id"]}, sort=[("version", DESC)]):
        if (v.get("data") or {}).get("status") == "released":
            return v["data"]
    return None


def released(hub, title: str) -> dict | None:
    """The latest released revision of the template titled ``title``: ``{"ref", "title", "revision", "ext", "data"}`` (``data``:
    its file's bytes), or None when there is none (no such template, never released, or its file is gone)."""
    from nova import filetext
    for doc in candidates(hub, title):
        data = released_data(hub, doc)
        att = (data or {}).get("file")
        got = hub.db.get_file(att["blob"]) if isinstance(att, dict) and att.get("blob") else None
        if got is not None:
            ext = filetext.extension(att.get("name") or "") or "docx"
            return {"ref": f"Document/{doc['id']}", "title": _one(doc.get("title")), "revision": (data or {}).get("revision"),
                    "ext": ext, "data": got[0]}
    return None


# ---------------------------------------------------------------------------------------------------------- using one
def compose(hub, title: str, what: str, values: dict, places: dict, note, link=None, mark: bool = False,
            doc_title: str = "") -> tuple[bytes | None, str]:
    """``(file, said)``: the Word file made from the latest released revision of the template ``title``: each place of ``places``
    (``{tag: markdown}``) holding its body, each field of ``values`` (``{tag: words}``) filled, with ``mark`` each field still
    unfilled holding ``{REQUIRES INPUT}`` in red (nobody could answer it), and ``note`` (lines) as the note at the start. ``said``
    says which template and revision. ``(None, said)`` when it cannot be made, and ``said`` says why in words: the caller
    writes the plain document (``what``: what it is, for the sentence). Never raises."""
    plain = f"so the {what} was written as a plain document."
    found = released(hub, title)
    if found is None:
        return None, f"No released {title}, {plain}"
    lib = _lib(hub)
    name = f"{found['title']}, revision {found['revision']}" if found.get("revision") is not None else found["title"]
    try:
        data = found["data"]
        if found["ext"] == DOTX:
            data, _ = lib.office_flip.template_to_document(data, DOTX)
        for tag, body in places.items():
            data = lib.word_write.fill_place(data, tag, str(body), link=link)
        data, _, _ = lib.package_fields.fill_file(data, "docx", {k: v for k, v in values.items() if _one(v)}, mark=mark)
        data = lib.word_write.put_note(data, note)
        data = _titled(lib, data, doc_title)
    except Exception as exc:  # noqa: BLE001 - never stops a batch or a proposal: the plain document is written
        why = _one(" ".join(getattr(exc, "problems", None) or [str(exc)]))[:300]
        return None, f"{name} could not be used ({why}), {plain}"
    return data, f"Made from {name}."


def _titled(lib, data: bytes, title: str) -> bytes:
    """The file's title property says ``title`` (the record's), when the file has one."""
    flat = lib.office_flip
    if not _one(title):
        return data
    zf = flat.open_zip(data)
    core = flat.xml_text(zf, "docProps/core.xml")
    if not core or "<dc:title>" not in core:
        return data
    new = re.sub(r"<dc:title>.*?</dc:title>", lambda m: f"<dc:title>{_esc(_one(title))}</dc:title>", core, count=1, flags=re.S)
    return flat.rewrite(data, {"docProps/core.xml": new.encode("utf-8")}) if new != core else data


def has_places(hub, data: bytes, *tags: str) -> bool:
    """Whether the Word file holds a fill-in field for each of ``tags`` (it was made from a template, and still has them)."""
    got = _lib(hub).package_fields.file_fields(data, "docx")
    return bool(got) and set(tags) <= {f["key"] for f in got}


def fill(hub, data: bytes, values: dict) -> bytes:
    """The Word file with each field of ``values`` that is still unfilled given its words; what a person wrote in a field stays."""
    return _lib(hub).package_fields.fill_file(data, "docx", {k: v for k, v in values.items() if _one(v)})[0]


# ------------------------------------------------------------------------------------------- what Nova knows to put in
def _name(hub, mid) -> str:
    mid = _one(mid.get("reference") if isinstance(mid, dict) else mid).removeprefix("member:").removeprefix("Member/")
    if not mid:
        return ""
    try:
        return _one(hub.member(mid)["name"]) or mid
    except Exception:  # noqa: BLE001 - a member that is gone: its id says who
        return mid


def lead_of(hub, batch: dict | None) -> str:
    """The lead's name: who keeps the batch, else the lead the settings name."""
    who = _name(hub, (batch or {}).get("keeper"))
    if who:
        return who
    try:
        return _name(hub, _lb().config.settings(hub)["lead"])
    except ValueError:
        return ""


def batch_values(hub, batch: dict) -> dict:
    """The monthly template's fields a batch knows while it is being reviewed: the month, how many new topics, their programs and
    the lead (its summary and date wait for the close)."""
    lb = _lb()
    period = str(batch.get("period") or "")
    rows = batch.get("topics") or []
    return {"month": lb.config.month_words(period) if period else _one(batch.get("title")),
            "topic_count": str(int(batch.get("topic_count") or len(rows) or 0)),
            "programs": lb.summary.programs_of(rows) or "None", "lead": lead_of(hub, batch)}


def proposal_values(hub, ref: str, prop: dict, answers: dict | None = None) -> dict:
    """The proposal template's fields: what Nova knows of the proposal (``sbir_release.known_values``), its month and its lead, and,
    for a field Nova does not know, the analyst agent's own answer (``answers``: ``{tag: words}``). A field with neither is left
    out."""
    lb = _lb()
    bref = _ref(prop.get("batch"))
    batch = hub.records.read(*bref.split("/", 1)) if bref else None
    period = str((batch or {}).get("period") or "") or lb.config.month_of(hub)
    known = {**lb.release.known_values(hub, ref, prop), "month": lb.config.month_words(period), "lead": lead_of(hub, batch)}
    return {**{k: v for k, v in (answers or {}).items()}, **{k: v for k, v in known.items() if _one(v)}}


# -------------------------------------------------------------------------------------------- making the two templates
def space_of(hub, cfg: dict) -> dict | None:
    """The space the SBIR templates are kept in (``templates_space``), or None when it is not there."""
    return _lb().pages.templates_space_of(hub, cfg)


def make_drafts(hub, actor: dict, cfg: dict, keepers: dict | None = None) -> list[dict]:
    """The two templates made as drafts directly in the SBIR templates space (a private space like the SBIR work's, made when it is not
    there), for a person to send for review and release: each one only when no document marked as a template carries its title,
    wherever it is kept (found again, never made twice). ``keepers``: ``{"summary": member, "proposal": member}``, who writes and
    keeps each; one not named is kept by the lead the settings name (when they are an active person) and written by ``actor``.
    Returns what was made, ``[{"kind", "ref", "title"}]``: [] when both are there already, or the space cannot be made."""
    if hub.record_type("Document") is None or hub.record_type("DocumentSpace") is None:
        return []
    todo = [(kind, cfg[kind[1]]) for kind in KINDS if not candidates(hub, cfg[kind[1]])]
    if not todo:
        return []
    try:
        space = _lb().pages.ensure_space(hub, actor, cfg, which="templates_space")
    except ValueError:
        return []
    lead = next((m for m in hub.members("person") if m["id"] == cfg.get("lead") and m.get("status") == "active"), None)
    where = {"reference": f"DocumentSpace/{space['id']}"}   # directly in the space: owned by it, with no parent
    made = []
    for kind, title in todo:
        keeper = (keepers or {}).get(kind[0]) or lead
        by = (keepers or {}).get(kind[0]) or actor
        att = hub.add_file(by, "Document", build(hub, kind[2], kind[3], kind[4], kind[5]), f"{title}.docx", _lib(hub).word_write.DOCX)
        doc = hub.create_record(by, "Document", {"title": title, "owned_by": where, "template": True, "file": att,
                                                 **({"keeper": keeper["id"]} if keeper else {})})
        made.append({"kind": kind[0], "ref": f"Document/{doc['id']}", "title": title})
    return made


def _release(hub, ref: str, keeper: dict, releaser: dict) -> bool:
    """From a draft to released by document control's own path: sent for review by its keeper, approved and signed by the other
    person. Whether it is released."""
    rtype, rid = ref.split("/", 1)
    run = next((r for r in hub.db.runs.find({"workflow_id": "dms-document", "record": ref, "status": "running"})), None)
    hub.update_record(keeper, ref, {"status": "review"})
    item = run and hub.db.items.find_one({"run_id": run["id"], "step_id": "approve", "kind": {"$ne": "notice"},
                                          "status": {"$in": ["open", "claimed"]}}, sort="n")
    if item is None:
        return False
    hub.engine.claim(releaser, item["id"])
    hub.engine.decide(releaser, item["id"], "approve", "Released for the demo.")
    return hub.records.read(rtype, rid)["status"] == "released"


def make_demo(hub, cfg: dict) -> list[dict]:
    """The demo's: both templates made and released by two different invented people who may do so (an author keeps each, a
    document controller who did not write it releases it), so a batch and a proposal are made from them at once. The people are
    those of the organization who reach the SBIR space (hold an SBIR role) and hold ``document-author`` (to keep one) or
    ``document-controller`` (to release one), the lead first; each template has another keeper and another releaser when there
    are two to be had. A template made with nobody to release it is left a draft. Returns what was made, each with ``released``."""
    people = [m for m in hub.members("person") if m.get("status") == "active" and set(m.get("roles") or []) & set(_lb().config.SBIR_ROLES)]
    order = lambda m: (m["id"] != cfg.get("lead"), "document-controller" not in (m.get("roles") or []), m["id"])   # noqa: E731
    authors = sorted((m for m in people if "document-author" in (m.get("roles") or [])), key=order)
    controllers = sorted((m for m in people if "document-controller" in (m.get("roles") or [])), key=order)
    if not authors:
        return []
    keepers, releasers = {}, {}
    for kind in KINDS:
        keeper = next((m for m in authors if m not in keepers.values()), authors[0])
        others = [m for m in controllers if m["id"] != keeper["id"]]
        keepers[kind[0]] = keeper
        releasers[kind[0]] = next((m for m in others if m not in releasers.values()), others[0] if others else None)
    made = make_drafts(hub, authors[0], cfg, keepers)
    for m in made:
        who = releasers[m["kind"]]
        m["released"] = bool(who) and _release(hub, m["ref"], keepers[m["kind"]], who)
    return made

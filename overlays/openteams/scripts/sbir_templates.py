"""The SBIR batch template: an invented Word template, "Monthly summary.dotx", built here in code (no binary is kept in the
repository), and the Template (a document control module's released package of documents) that holds it.

``monthly_summary()`` is the file: a title and four plain-text content controls tagged ``month``, ``topic_count``, ``programs``
and ``summary`` (what the month's batch fills in, once the month is opened from the template). ``ensure_batch_template`` makes,
once, the Template "SBIR monthly batch" in a document space of its own ("Templates"; a Template may sit in any space or folder)
holding one Document, "Monthly summary", with that file. A second call finds it and makes nothing.

Made as a draft, and released only when the caller names someone to release it: a document controller who wrote none of it, by
the Template's own workflow (``dms-template``: sent for review by its keeper, released and signed by the other person). A demo
does so (``sbir_demo.py``, with two invented people); an operator's call does not unless they ask.

The file stands alone: the functions take the hub and use no other script of the overlay, so ``scripts/laptop-sbir-template.py``
can load this file and run it against an existing hub. Nothing here names a title but its own."""

import io
import zipfile
from xml.sax.saxutils import escape

TEMPLATE_TITLE = "SBIR monthly batch"
DOCUMENT_TITLE = "Monthly summary"
FILE_NAME = "Monthly summary.dotx"
SPACE_NAME = "Templates"
SETTING = "sbir_templates"          # where a demo keeps the ref of the template it released (the overlay's own state)
DOTX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.template"
PURPOSE = ("The month's summary of new SBIR topics: the month, how many topics there are, the programs they belong to and a few "
           "words from the lead. Used when a month is opened. The text is invented.")

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
WORD_TEMPLATE = "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"
PLACEHOLDER = '<w:rPr><w:rStyle w:val="PlaceholderText"/></w:rPr>'
STATS = ('<?xml version="1.0" encoding="UTF-8"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
         'extended-properties"><Pages>1</Pages><Words>30</Words><Characters>180</Characters><CharactersWithSpaces>210'
         '</CharactersWithSpaces><Paragraphs>5</Paragraphs></Properties>')

# the fields, in the order the page shows them: (tag, name Word shows, what to write in it)
FIELDS = (
    ("month", "Month", "The month, such as December 2026"),
    ("topic_count", "Topic count", "How many new topics this month"),
    ("programs", "Programs", "The programs the topics belong to, such as SBIR and STTR"),
    ("summary", "Summary", "Two or three sentences: what stood out this month, and what to look at first"),
)


def _control(i: int, tag: str, alias: str, shown: str) -> str:
    """A plain-text content control as Word writes an empty one: its guidance in the placeholder style."""
    return (f'<w:sdt><w:sdtPr><w:alias w:val="{escape(alias)}"/><w:tag w:val="{tag}"/><w:id w:val="{i}"/><w:showingPlcHdr/>'
            f'<w:text/></w:sdtPr><w:sdtContent><w:r>{PLACEHOLDER}<w:t>{escape(shown)}</w:t></w:r></w:sdtContent></w:sdt>')


def _para(*parts: str) -> str:
    return "<w:p>" + "".join(p if p.startswith("<") else f"<w:r><w:t>{escape(p)}</w:t></w:r>" for p in parts) + "</w:p>"


def monthly_summary() -> bytes:
    """The invented Word template: a title, and one line for each field (the summary on a line of its own)."""
    by = {tag: _control(n, tag, alias, shown) for n, (tag, alias, shown) in enumerate(FIELDS, 1)}
    body = "".join((
        '<w:p><w:r><w:rPr><w:b/><w:sz w:val="36"/></w:rPr><w:t>SBIR monthly summary</w:t></w:r></w:p>',
        _para("Month: ", by["month"]),
        _para("New topics: ", by["topic_count"]),
        _para("Programs: ", by["programs"]),
        _para("Summary"),
        _para(by["summary"]),
    ))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                   'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/word/document.xml" ContentType="{WORD_TEMPLATE}"/>'
                   '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                   'extended-properties+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
                   '2006/relationships/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://'
                   'schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
                   '</Relationships>')
        z.writestr("docProps/app.xml", STATS)
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>'
                   f"{body}</w:body></w:document>")
    return out.getvalue()


# ---------------------------------------------------------------------------------------------------- the Template
def _ref(rec: dict, rtype: str) -> str:
    return f"{rtype}/{rec['id']}"


def find_template(hub) -> dict | None:
    """The Template titled "SBIR monthly batch" (the first by id when several share it), whatever its status but withdrawn."""
    rows = [t for t in hub.records.search("Template", limit=None)
            if " ".join(str(t.get("title") or "").split()) == TEMPLATE_TITLE and t.get("status") != "withdrawn"]
    return sorted(rows, key=lambda t: str(t["id"]))[0] if rows else None


def _space(hub, maker: dict) -> dict:
    """The document space the template sits in: found by its name, or made by ``maker`` (making one is a document controller's)."""
    for r in hub.records.search("DocumentSpace", limit=None):
        if " ".join(str(r.get("name") or "").split()) == SPACE_NAME:
            return r
    return hub.create_record(maker, "DocumentSpace", {
        "name": SPACE_NAME, "description": "Templates that new sets of documents are made from."})


def _walk(hub, ref: str, author: dict, releaser: dict) -> str:
    """From a draft to released by the template workflow's own edges: sent for review by its keeper, released and signed by
    the other person. Returns its status."""
    rtype, rid = ref.split("/", 1)
    status = hub.records.read(rtype, rid)["status"]
    if status == "draft":
        hub.update_record(author, ref, {"status": "review"})
        status = hub.records.read(rtype, rid)["status"]
    if status == "review":
        run = next((r for r in hub.db.runs.find({"workflow_id": "dms-template", "record": ref, "status": "running"})), None)
        item = run and hub.db.items.find_one({"run_id": run["id"], "step_id": "approve", "kind": {"$ne": "notice"},
                                              "status": {"$in": ["open", "claimed"]}}, sort="n")
        if item is not None:
            hub.engine.claim(releaser, item["id"])
            hub.engine.decide(releaser, item["id"], "approve", "Released for the demo.")
            status = hub.records.read(rtype, rid)["status"]
    return status


def ensure_batch_template(hub, actor: dict, release_by: dict | None = None) -> dict:
    """The template "SBIR monthly batch", made once: ``{"template": ref, "document": ref, "made": bool, "status": ...}``.

    ``actor`` is its keeper and writes it (a person who holds ``document-author``). ``release_by``: a different person (a
    document controller) who then releases it; with none, it is left a draft, and is never released by this code. The space
    "Templates" is found, or made by ``release_by`` when given, else by ``actor`` (making a space takes a document controller).
    A template already there is not made again: a draft one is released when ``release_by`` is given, and is otherwise left
    as it is. Raises Invalid or Denied, in words, for what the hub refuses."""
    from nova.hub import Invalid
    if hub.record_type("Template") is None:
        raise Invalid("the document control module here has no Template (version 15 or later): upgrade it first")
    if release_by is not None and release_by["id"] == actor["id"]:
        raise Invalid("the template is released by someone other than the person who wrote it")
    found = find_template(hub)
    made = found is None
    if made:
        space = _space(hub, release_by or actor)
        found = hub.create_record(actor, "Template", {
            "title": TEMPLATE_TITLE, "owned_by": {"reference": _ref(space, "DocumentSpace")}, "keeper": actor["id"],
            "purpose": PURPOSE})
        tpl = _ref(found, "Template")
        file = hub.add_file(actor, "Document", monthly_summary(), FILE_NAME, DOTX_TYPE)
        hub.create_record(actor, "Document", {
            "title": DOCUMENT_TITLE, "owned_by": {"reference": tpl}, "parent": {"reference": tpl}, "keeper": actor["id"],
            "file": file})
    tpl = _ref(found, "Template")
    status = found["status"]
    if release_by is not None and status in ("draft", "review"):
        status = _walk(hub, tpl, actor, release_by)
    docs = [d for d in hub.records.search("Document", limit=None)
            if (d.get("owned_by") or {}).get("reference") == tpl and d.get("title") == DOCUMENT_TITLE]
    return {"template": tpl, "document": _ref(docs[0], "Document") if docs else None, "made": made, "status": status}


def remember(hub, ref: str) -> None:
    """Keep the ref of the released template where the overlay keeps what a demo made: ``batch_template`` of the SBIR settings
    reads it when the organization's own setting names none (``sbir_config.settings``)."""
    hub.db.set_setting(SETTING, {"batch_template": ref})


def ensure_demo_batch_template(hub, lead_id: str = "") -> dict | None:
    """The demo's: two different invented people write and release it, so it is usable at once, and its ref is kept.
    The author is the lead when the lead may write documents, else the first who may; the releaser is another who may
    release one. A role nobody holds is given to them. None (nothing made) when the organization has fewer than two people."""
    from nova.hub import member_ref
    people = [m for m in hub.members("person") if m.get("status") == "active"]

    def holders(role: str) -> list[dict]:
        return [m for m in people if role in (m.get("roles") or [])]
    if len(people) < 2 or hub.record_type("Template") is None:
        return None
    authors = holders("document-author")
    author = next((m for m in authors if m["id"] == lead_id), None) or (authors[0] if authors else None)
    if author is None:
        author = next((m for m in people if m["id"] == lead_id), people[0])
        hub.authz.write([("role:document-author", "assignee", member_ref(author["id"]))])
        author = hub.member(author["id"])
    releaser = next((m for m in holders("document-controller") if m["id"] != author["id"]), None)
    if releaser is None:
        releaser = next(m for m in people if m["id"] != author["id"])
        hub.authz.write([("role:document-controller", "assignee", member_ref(releaser["id"]))])
        releaser = hub.member(releaser["id"])
    got = ensure_batch_template(hub, author, releaser)
    if got["status"] == "released":
        remember(hub, got["template"])
    return got

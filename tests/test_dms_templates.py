"""Document templates in document control (dms 12): a released Word document with fill-in fields (content controls) is
filled through Collabora and filed as a new draft document. A fake Collabora answers extract and transform on 127.0.0.1,
so the walk runs everywhere; one test asks a real Collabora (NOVA_TEST_COLLABORA_URL) and is skipped without one.
The Word files here are made in the tests, from nothing."""
import email.parser
import html
import http.server
import io
import json
import os
import re
import threading
import zipfile

import pytest

from conftest import M, item_for, snapshot_onto
from nova import filetext
from nova.hub import Denied, Invalid
from nova.integrations import collabora as cool
from test_module_workflows import install, open_run, runs

W = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
     'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"')
PLACEHOLDER = '<w:rPr><w:rStyle w:val="ContentControlPlaceholder"/></w:rPr>'
STATS = ('<?xml version="1.0" encoding="UTF-8"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
         'extended-properties"><Pages>1</Pages><Words>3</Words><Characters>12</Characters><CharactersWithSpaces>15'
         '</CharactersWithSpaces><Paragraphs>1</Paragraphs></Properties>')


def sdt(i: int, tag: str, alias: str, kind: str = "text", shown: str = "Click to enter") -> str:
    """A content control in a Word file as Word writes an empty one: its placeholder text in the placeholder style and
    ``showingPlcHdr`` set."""
    inner = {"text": "<w:text/>", "rich": "", "picture": "<w:picture/>", "check": "<w14:checkbox/>",
             "date": '<w:date><w:dateFormat w:val="yyyy-MM-dd"/></w:date>'}[kind]
    return (f'<w:sdt><w:sdtPr><w:alias w:val="{alias}"/><w:tag w:val="{tag}"/><w:id w:val="{i}"/><w:showingPlcHdr/>'
            f'{inner}</w:sdtPr><w:sdtContent><w:r>{PLACEHOLDER}<w:t>{shown}</w:t></w:r></w:sdtContent></w:sdt>')


def para(*parts: str) -> str:
    return "<w:p>" + "".join(p if p.startswith("<") else f"<w:r><w:t>{p}</w:t></w:r>" for p in parts) + "</w:p>"


def docx(*paragraphs: str, stats: bool = True) -> bytes:
    """A Word file: the paragraphs are the body's XML. ``stats``: with the page and word counts in its properties, as Word
    writes them (Collabora fills no field of a file without them until it has converted it once)."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        types = ('<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                 'wordprocessingml.document.main+xml"/>')
        rels = ('<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                'officeDocument" Target="word/document.xml"/>')
        if stats:
            types += ('<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                      'extended-properties+xml"/>')
            rels += ('<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                     'extended-properties" Target="docProps/app.xml"/>')
            z.writestr("docProps/app.xml", STATS)
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                   f'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>{types}</Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   f'package/2006/relationships">{rels}</Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>'
                   + "".join(paragraphs) + "</w:body></w:document>")
    return b.getvalue()


def worksheet(**kw) -> bytes:
    """A template: a heading, a row of a table that says what a field is for, the same tag twice (a worksheet and a layout
    page repeat it), a picture field and a field of a kind that is not filled."""
    return docx(
        para("Project brief"),
        para("Theme: ", sdt(1, "theme", "Theme")),
        para("Owner: ", sdt(2, "owner", "Owner", shown="Name the owner")),
        para(sdt(3, "logo", "Logo", "picture")),
        para("Layout page, theme again: ", sdt(4, "theme", "Theme")),
        para("Reviewed: ", sdt(5, "reviewed", "Reviewed", "check", shown="x")),
        para("Due: ", sdt(6, "due", "Due", "date", shown="Pick a date")),
        **kw)


def text_of(data: bytes) -> str:
    return filetext.text_of(data, "x.docx") or ""


def document_xml(data: bytes) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()


# ------------------------------------------------------------------------------------------------ a fake Collabora
SDT = re.compile(r"<w:sdt>.*?</w:sdt>", re.S)
KIND = {"<w:picture/>": "picture", "<w14:checkbox/>": "checkbox", "<w:date>": "date", "<w:text/>": "plain-text"}


def controls(xml: str) -> list[dict]:
    out = []
    for i, m in enumerate(SDT.findall(xml)):
        kind = next((v for k, v in KIND.items() if k in m), "rich-text")
        out.append({"id": i + 1, "tag": re.search(r'<w:tag w:val="([^"]*)"', m).group(1),
                    "alias": re.search(r'<w:alias w:val="([^"]*)"', m).group(1), "content": "", "type": kind})
    return out


class FakeCollabora:
    """Collabora's three calls the module makes, as the real one answers them (against collabora/code 26.04): extract
    lists the controls by index; transform writes a control's words and leaves its placeholder look as it was (that is
    Nova's to take off); convert-to hands back the file as Collabora writes it, with its page and word counts.
    ``needs_stats``: a file without them is read but nothing is written into it until it has been converted once.
    ``writes``: transform writes nothing at all."""

    def __init__(self, needs_stats: bool = True, writes: bool = True, status: int = 200):
        self.needs_stats, self.writes, self.status, self.calls = needs_stats, writes, status, []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                msg = email.parser.BytesParser().parsebytes(b"Content-Type: " + self.headers["Content-Type"].encode()
                                                            + b"\r\n\r\n" + raw)
                parts = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True)
                         for p in msg.get_payload()}
                outer.calls.append({"path": self.path, "fields": {k: v.decode() for k, v in parts.items() if k != "data"}})
                body, code = outer.answer(self.path, parts)
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, path: str, parts: dict) -> tuple[bytes, int]:
        if self.status != 200:
            return b"no", self.status
        data = parts["data"]
        xml = document_xml(data)
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        if path.endswith("/extract-document-structure"):
            assert parts["filter"] == b"contentcontrol"
            have = {f"ContentControls.ByIndex.{i}": dict(c, content=self._content(m))
                    for i, (c, m) in enumerate(zip(controls(xml), SDT.findall(xml)))}
            return json.dumps({"DocStructure": have}).encode(), 200
        if path.endswith("/transform-document-structure"):
            assert parts["format"] == b"docx"
            if not self.writes or (self.needs_stats and "docProps/app.xml" not in names):
                return data, 200
            changes = json.loads(parts["transform"])["Transforms"]
            it = iter(range(10**6))

            def put(m):
                i = next(it)
                new = changes.get(f"ContentControls.ByIndex.{i}", {}).get("content")
                if new is None or "<w:picture/>" in m.group(0):
                    return m.group(0)
                return re.sub(r"<w:t>.*?</w:t>", lambda _: f"<w:t>{html.escape(new)}</w:t>", m.group(0), count=1)
            return self._with(data, SDT.sub(put, xml)), 200
        if path.endswith("/convert-to/txt"):
            return ("﻿" + "\n".join(re.sub(r"<[^>]+>", "", p) for p in xml.split("</w:p>"))).encode(), 200
        if path.endswith("/convert-to/docx"):
            return self._with(data, xml, stats=True), 200
        return b"", 404

    def _content(self, sdt_xml: str) -> str:
        if "<w:showingPlcHdr/>" in sdt_xml and "ContentControlPlaceholder" in sdt_xml and "FILLED" not in sdt_xml:
            pass
        return "".join(re.findall(r"<w:t>(.*?)</w:t>", sdt_xml)) if self._filled(sdt_xml) else ""

    def _filled(self, sdt_xml: str) -> bool:  # the fake knows a control was written when its words are not the placeholder's
        return not re.search(r"<w:t>(Click to enter|Name the owner|Pick a date|x)</w:t>", sdt_xml)

    def _with(self, data: bytes, xml: str, stats: bool = False) -> bytes:
        out = io.BytesIO()
        src = zipfile.ZipFile(io.BytesIO(data))
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n in src.namelist():
                z.writestr(n, xml if n == "word/document.xml" else src.read(n))
            if stats and "docProps/app.xml" not in src.namelist():
                z.writestr("docProps/app.xml", STATS)
        return out.getvalue()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake(monkeypatch):
    for k in ("NOVA_COLLABORA_URL", "NOVA_COLLABORA_DISCOVERY_URL", "NOVA_COLLABORA_CONVERT_URL"):
        monkeypatch.delenv(k, raising=False)
    cool.reset_conversion()
    made = []

    def make(**kw):
        f = FakeCollabora(**kw)
        made.append(f)
        monkeypatch.setenv("NOVA_COLLABORA_CONVERT_URL", f.url)
        return f

    yield make
    for f in made:
        f.close()
    cool.reset_conversion()


# ------------------------------------------------------------------------------------------- Collabora, in nova/integrations
def test_the_structure_lists_every_control_by_index_and_the_fill_writes_each_tags_words_every_time(fake):
    f = fake()
    got = cool.structure(worksheet(), "docx")
    assert [(c["index"], c["tag"], c["type"]) for c in got] == [
        (0, "theme", "plain-text"), (1, "owner", "plain-text"), (2, "logo", "picture"), (3, "theme", "plain-text"),
        (4, "reviewed", "checkbox"), (5, "due", "date")]
    assert got[0]["alias"] == "Theme" and got[0]["content"] == ""
    filled = cool.fill(worksheet(), "docx", {0: "Hand hygiene", 1: "Rana", 3: "Hand hygiene", 5: "2026-12-09"})
    xml = document_xml(filled)
    assert xml.count("Hand hygiene") == 2 and "Rana" in xml and "2026-12-09" in xml  # the repeated tag, both places
    assert "Click to enter" in xml  # the picture is not filled
    assert xml.count("ContentControlPlaceholder") == 2 and xml.count("showingPlcHdr") == 2  # the picture and the check box only
    (extract, transform) = [c for c in f.calls if "document-structure" in c["path"]][:2]
    assert json.loads(transform["fields"]["transform"]) == {"Transforms": {
        "ContentControls.ByIndex.0": {"content": "Hand hygiene"}, "ContentControls.ByIndex.1": {"content": "Rana"},
        "ContentControls.ByIndex.3": {"content": "Hand hygiene"}, "ContentControls.ByIndex.5": {"content": "2026-12-09"}}}


def test_a_filled_field_loses_its_placeholder_look_and_an_empty_one_keeps_it():
    empty = sdt(3, "c", "C", shown="").replace("<w:t></w:t>", "")  # a control with no words at all
    cleaned = cool._clear_part("<w:p>" + sdt(1, "a", "A", shown="Real words") + empty + "</w:p>")
    filled, blank = cleaned.split("</w:sdt>")[0], cleaned.split("</w:sdt>")[1]
    assert "Real words" in filled and "showingPlcHdr" not in filled and "ContentControlPlaceholder" not in filled
    assert "<w:rPr></w:rPr>" not in filled  # no empty run properties left behind
    assert blank + "</w:sdt>" == empty  # untouched, byte for byte


def test_a_control_inside_a_control_is_judged_on_its_own():
    inner = sdt(2, "inner", "Inner", shown="").replace("<w:t></w:t>", "")
    outer = ('<w:sdt><w:sdtPr><w:tag w:val="outer"/><w:showingPlcHdr/></w:sdtPr><w:sdtContent><w:r>' + PLACEHOLDER
             + '<w:t>Outer words</w:t></w:r>' + inner + '</w:sdtContent></w:sdt>')
    cleaned = cool._clear_part(outer)
    before, after = cleaned.split('<w:tag w:val="inner"/>')
    assert "showingPlcHdr" not in before and "ContentControlPlaceholder" not in before  # the outer one is filled
    assert "showingPlcHdr" in after  # the inner one has no words, and keeps its look


def test_only_the_controls_that_were_written_are_cleared_and_only_where_the_tag_is_the_one_expected():
    xml = "<w:p>" + sdt(1, "a", "A", shown="Words") + sdt(2, "logo", "Logo", "picture") + sdt(3, "b", "B", shown="More") + "</w:p>"
    cleaned = cool._clear_part(xml, {0: "a", 2: "b"})
    assert cleaned.count("showingPlcHdr") == 1 and "<w:picture/>" in cleaned  # the picture keeps its look
    assert cool._clear_part(xml, {0: "other"}) == xml  # a tag that is not the one at that place: left alone
    assert cool._clear_part(xml, {7: "a"}) == xml


def test_a_part_that_declares_a_dtd_or_an_entity_is_left_as_it_is():
    evil = ('<?xml version="1.0"?><!DOCTYPE w [<!ENTITY a "b">]><w:document ' + W + '><w:body>'
            + sdt(1, "a", "A", shown="Words") + "</w:body></w:document>")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", evil)
    assert zipfile.ZipFile(io.BytesIO(cool.clear_placeholders(b.getvalue()))).read("word/document.xml").decode() == evil
    assert cool.clear_placeholders(b"not a zip") == b"not a zip"


def test_a_file_without_page_counts_is_converted_once_so_collabora_will_fill_it(fake):
    f = fake()
    bare = docx(para("Theme: ", sdt(1, "theme", "Theme")), stats=False)
    out = cool.fill(bare, "docx", {0: "Written"})
    assert "Written" in text_of(out)
    paths = [c["path"].rsplit("/", 1)[-1] for c in f.calls]
    assert paths == ["transform-document-structure", "extract-document-structure", "docx",
                     "transform-document-structure", "extract-document-structure"]


def test_collabora_says_in_words_what_went_wrong(fake, monkeypatch):
    with pytest.raises(cool.CollaboraError, match="not set up here"):  # nothing configured
        cool.structure(worksheet(), "docx")
    f = fake(writes=False)
    with pytest.raises(cool.CollaboraError, match="did not write the fields"):
        cool.fill(worksheet(), "docx", {0: "x"})
    with pytest.raises(cool.CollaboraError, match="nothing to put"):
        cool.fill(worksheet(), "docx", {0: "  "})
    f.status = 500
    with pytest.raises(cool.CollaboraError, match=r"refused the file \(HTTP 500\)"):
        cool.structure(worksheet(), "docx")
    f.status = 404
    with pytest.raises(cool.CollaboraError, match="does not read a template's fields"):
        cool.structure(worksheet(), "docx")
    monkeypatch.setenv("NOVA_COLLABORA_CONVERT_URL", "http://127.0.0.1:1")
    with pytest.raises(cool.CollaboraError, match="could not be reached"):
        cool.structure(worksheet(), "docx")
    with pytest.raises(cool.CollaboraError, match="a moment ago"):
        cool.structure(worksheet(), "docx")


def test_the_fields_of_a_template_are_read_with_the_templates_own_words_by_each():
    got = filetext.docx_controls(docx(
        '<w:tbl><w:tr><w:tc>' + para("Theme") + '</w:tc><w:tc>' + para(sdt(1, "theme", "Theme")) + '</w:tc></w:tr></w:tbl>',
        para("Owner: ", sdt(2, "owner", "Owner", shown="Name the owner"))))
    assert [(c["tag"], c["alias"], c["placeholder"], c["around"]) for c in got] == [
        ("theme", "Theme", "Click to enter", "Theme | [theme]"), ("owner", "Owner", "Name the owner", "Owner: [owner]")]
    assert filetext.docx_controls(b"nope") == []


# ----------------------------------------------------------------------------------------------------- the workflow
@pytest.fixture
def dms(hub):
    def build(h):
        install(h, "dms")
        next(m for m in h.pack.modules if m.id == "dms").module.demo(h)
    snapshot_onto(hub, "dms-templates", build, modules=["dms"])
    return hub


def release(hub, title: str, data: bytes, template: bool = True, name: str = "Brief.docx", approve: bool = True) -> str:
    """A document in force (a template unless said): made as a draft by rana, reviewed and approved by dr-amara."""
    rana, amara = M(hub, "rana"), M(hub, "dr-amara")
    att = hub.add_file(rana, "Document", data, name, cool.mime_of(name.rsplit(".", 1)[-1]))
    d = hub.create_record(rana, "Document", {"title": title, "keeper": "rana", "file": att, "template": template})
    ref = f"Document/{d['id']}"
    if approve:
        run = open_run(hub, "dms-document", ref)
        hub.update_record(rana, ref, {"change_summary": "First issue.", "status": "review"})
        i = item_for(hub, run, "approve")
        hub.engine.claim(amara, i)
        hub.engine.decide(amara, i, "approve")
        assert hub.records.read("Document", d["id"])["status"] == "released"
    return ref


def new_documents(hub, before: set) -> list[dict]:
    return [d for d in hub.records.search("Document", limit=None) if d["id"] not in before]


def ids(hub) -> set:
    return {d["id"] for d in hub.records.search("Document", limit=None)}


def test_a_released_template_is_filled_by_the_values_given_and_filed_as_a_new_draft(dms, fake):
    hub = dms
    f = fake()
    rana, amara = M(hub, "rana"), M(hub, "dr-amara")
    ref = release(hub, "Project brief", worksheet())
    other = hub.create_record(rana, "Document", {"title": "Hand hygiene", "keeper": "rana"})
    before = ids(hub)
    run = hub.engine.start(rana, "dms-template-fill", record=ref,
                           inputs={"title": "Brief for the clinic move", "for": f"Document/{other['id']}"})
    assert hub.engine.run(run["id"])["status"] == "running"
    fields = hub.engine.run(run["id"])["ctx"]["fields"]  # the doer is given the fields and the template's words
    assert [(x["tag"], x["times"]) for x in fields["fields"]] == [("theme", 2), ("owner", 1), ("due", 1)]
    assert fields["fields"][1]["around"] == ["Owner: [owner]"]
    assert any("Logo is a picture" in s for s in fields["skipped"]) and any("Reviewed is a check box" in s for s in fields["skipped"])
    assert "Project brief" in fields["text"] and fields["summary"]
    i = item_for(hub, run, "supply")
    hub.engine.claim(rana, i)
    values = {"theme": "Moving the clinic", "owner": "Rana", "due": "2026-12-31"}
    hub.engine.complete(rana, i, {"values": json.dumps(values)})
    assert hub.engine.run(run["id"])["status"] == "completed"
    (made,) = new_documents(hub, before)
    mref = f"Document/{made['id']}"
    assert made["status"] == "draft" and made["title"] == "Brief for the clinic move" and made["keeper"] == "rana"
    assert hub.key_of(mref).startswith("DOC-") and not made.get("template")  # keyed as any document is
    assert f"[[{ref}|" in made["body"] and f"[[Document/{other['id']}|" in made["body"]
    assert {"rel": "mentions", "ref": mref} in hub.linked(rana, ref)  # the template's page shows the draft made from it
    assert {"rel": "mentions", "ref": mref} in hub.linked(rana, f"Document/{other['id']}")  # and so does what it is for
    data, _ = hub.read_file(rana, mref, made["file"]["blob"])
    xml = document_xml(data)
    assert xml.count("Moving the clinic") == 2 and "Rana" in xml and "2026-12-31" in xml  # the same tag, both places
    assert xml.count("showingPlcHdr") == 2 and xml.count("ContentControlPlaceholder") == 2  # only the picture and the check box
    assert "Moving the clinic" in text_of(data)
    walked = open_run(hub, "dms-document", mref)  # the draft follows document control like any other
    assert item_for(hub, walked, "revise")
    assert hub.records.read("Document", ref.split("/")[1])["status"] == "released"  # the template is not changed
    assert [c["path"].rsplit("/", 1)[-1] for c in f.calls].count("transform-document-structure") == 1


def test_the_values_are_held_to_the_templates_fields_and_a_wrong_answer_is_named_back(dms, fake):
    hub = dms
    fake()
    rana = M(hub, "rana")
    ref = release(hub, "Project brief", worksheet())
    run = hub.engine.start(rana, "dms-template-fill", record=ref, inputs={"title": "Brief"})
    i = item_for(hub, run, "supply")
    hub.engine.claim(rana, i)
    before = ids(hub)

    def refused(values) -> str:
        with pytest.raises(Invalid) as e:
            hub.engine.complete(rana, i, {"values": values if isinstance(values, str) else json.dumps(values)})
        return " ".join([str(e.value), *map(str, getattr(e.value, "problems", None) or [])])

    said = refused({"theme": "T", "owner": "O", "due": "D", "colour": "red", "logo": "x"})
    assert "not fields of the template: colour, logo" in said and "its fields are theme, owner, due" in said
    said = refused({"theme": "T"})
    assert "No value for: owner, due" in said and '""' in said
    assert "not text" in refused({"theme": ["a"], "owner": "O", "due": "D"})
    assert "JSON object" in refused("theme is Moving")
    assert "JSON object keyed" in refused("[1, 2]")
    assert "Every value is empty" in refused({"theme": " ", "owner": "", "due": ""})
    assert hub.engine.run(run["id"])["status"] == "running" and new_documents(hub, before) == []  # nothing was filed
    long = "Words. " * 5000  # a long value is allowed, and a blank one leaves its field as it was
    hub.engine.complete(rana, i, {"values": "```json\n" + json.dumps({"theme": long, "owner": "", "due": "D"}) + "\n```"})
    (made,) = new_documents(hub, before)
    data, _ = hub.read_file(rana, f"Document/{made['id']}", made["file"]["blob"])
    xml = document_xml(data)
    assert xml.count("Words. ") == 2 * 5000 and "Name the owner" in xml  # the owner stayed as the template had it


def test_a_start_is_refused_in_words_unless_it_is_a_released_docx_template_and_collabora_is_there(dms, fake, monkeypatch):
    hub = dms
    rana, sam = M(hub, "rana"), M(hub, "sam")
    released = release(hub, "Project brief", worksheet())
    plain = release(hub, "Hand hygiene", worksheet(), template=False)
    draft = release(hub, "Draft brief", worksheet(), approve=False)
    pdf = release(hub, "Scanned brief", b"%PDF-1.4 x", name="Brief.pdf")
    bare = hub.create_record(rana, "Document", {"title": "No file", "keeper": "rana", "template": True})
    hub.records.update("Document", bare["id"], {**bare, "status": "released"})  # in force without a file: as no review would leave it

    def start(ref, who=rana, **inputs):
        return hub.engine.start(who, "dms-template-fill", record=ref, inputs={"title": "Copy", **inputs})

    with pytest.raises(Invalid, match="not set up here"):  # no Collabora
        start(released)
    f = fake()
    with pytest.raises(Invalid, match="Hand hygiene is not a template"):
        start(plain)
    with pytest.raises(Invalid, match="Draft brief is a template that is not in force"):
        start(draft)
    with pytest.raises(Invalid, match="Scanned brief's file is not a Word document"):
        start(pdf)
    with pytest.raises(Invalid, match="No file has no file"):
        start(f"Document/{bare['id']}")
    with pytest.raises(Invalid, match="Give the new document a title"):
        hub.engine.start(rana, "dms-template-fill", record=released, inputs={"title": " "})
    with pytest.raises(Denied):  # only a document author starts it
        start(released, who=sam)
    assert runs(hub, "dms-template-fill", released) == [] and f.calls == []  # no run, and Collabora was not asked
    with pytest.raises(Invalid) as e:  # what it is for must be a record
        start(released, **{"for": "Document/nothing"})
    assert "there is no Document/nothing" in " ".join(e.value.problems)
    run = start(released)
    assert hub.engine.run(run["id"])["status"] == "running"
    assert len(runs(hub, "dms-template-fill", released)) == 1
    start(released)  # one template is filled for many documents: a second run is no refusal
    assert len(runs(hub, "dms-template-fill", released)) == 2


def test_a_template_whose_collabora_has_gone_when_it_is_filled_holds_the_run_with_the_reason(dms, fake):
    hub = dms
    f = fake()
    rana = M(hub, "rana")
    ref = release(hub, "Project brief", worksheet())
    run = hub.engine.start(rana, "dms-template-fill", record=ref, inputs={"title": "Brief"})
    i = item_for(hub, run, "supply")
    hub.engine.claim(rana, i)
    f.status = 500
    before = ids(hub)
    hub.engine.complete(rana, i, {"values": json.dumps({"theme": "T", "owner": "O", "due": "D"})})
    assert hub.engine.run(run["id"])["status"] != "completed" and new_documents(hub, before) == []
    failed = hub.engine.run(run["id"])["steps"]["file"]
    assert failed["state"] == "failed" and "refused the file (HTTP 500)" in json.dumps(failed)



def test_an_agent_that_holds_the_role_supplies_the_values_and_its_answer_is_held_to_the_fields_too(dms, fake):
    from nova.agents.runner import run_all_local
    hub = dms
    fake()
    rana = M(hub, "rana")
    hub._create_member(rana, {"id": "template-agent", "kind": "agent", "name": "Template agent", "sponsor": "rana",
                              "roles": ["document-author"],
                              "profile": {"model": "standin", "max_risk": "low", "skills": ["dms-template-values"]}})
    ref = release(hub, "Project brief", worksheet())
    before = ids(hub)
    run = hub.engine.start(rana, "dms-template-fill", record=ref, inputs={"title": "Brief by agent"})
    run_all_local(hub, log=lambda *a, **k: None)
    assert hub.engine.run(run["id"])["status"] == "completed"
    assert hub.engine.run(run["id"])["steps"]["supply"]["by"] == "template-agent"
    (made,) = new_documents(hub, before)
    data, _ = hub.read_file(rana, f"Document/{made['id']}", made["file"]["blob"])
    assert text_of(data).count("Theme (to be written)") == 2 and "Owner (to be written)" in text_of(data)
    assert made["status"] == "draft" and made["keeper"] == "rana"  # kept by whoever started it, not by the agent


# --------------------------------------------------------------------------------------------------- a real Collabora
REAL = os.environ.get("NOVA_TEST_COLLABORA_URL", "").strip()


@pytest.mark.skipif(not REAL, reason="NOVA_TEST_COLLABORA_URL names no Collabora Online")
@pytest.mark.parametrize("stats", [True, False], ids=["a Word file", "a file without page counts"])
def test_a_real_collabora_fills_the_template_and_the_words_read_back(monkeypatch, stats):
    for k in ("NOVA_COLLABORA_URL", "NOVA_COLLABORA_DISCOVERY_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("NOVA_COLLABORA_CONVERT_URL", REAL)
    cool.reset_conversion()
    template = worksheet(stats=stats)
    found = cool.structure(template, "docx")
    assert [(c["tag"], c["type"]) for c in found] == [
        ("theme", "plain-text"), ("owner", "plain-text"), ("logo", "picture"), ("theme", "plain-text"),
        ("reviewed", "checkbox"), ("due", "date")]
    values = {c["index"]: {"theme": "Hand hygiene audit", "owner": "Rana Haddad", "due": "2026-12-31"}[c["tag"]]
              for c in found if c["type"] in cool.FILLABLE}
    filled = cool.fill(template, "docx", values)
    text = text_of(filled)
    assert text.count("Hand hygiene audit") == 2 and "Rana Haddad" in text and "2026-12-31" in text
    assert "Name the owner" not in text and "Pick a date" not in text
    again = {c["index"]: c["content"] for c in cool.structure(filled, "docx")}
    assert again[0] == again[3] == "Hand hygiene audit" and again[1] == "Rana Haddad"
    assert document_xml(filled).count("showingPlcHdr") == 2  # the picture and the check box are left as they were

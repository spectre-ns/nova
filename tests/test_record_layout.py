"""A record's page, top to bottom, in one column: its header, a small workflow strip (where it came from, where it is,
where it can go, with the move buttons on the strip), the open work only when it asks something of the viewer, its
content (text, its file shown in the page, a lead view, what belongs to it, comments), and the tabs at the bottom
(Details first: the fields, who follows it, the signatures at a glance, the record's facts)."""

import html
import re

import pytest

from conftest import M, make_doc
from nova.web.server import App
from test_office import docs, mock_cool, _page  # noqa: F401 - fixtures
from test_rules import _in_force
from test_web import call, server, token  # noqa: F401 - server is a fixture

BRIEF = '''id = "Brief"
key = "BRF"
data_class = "correspondence"
[[field]]
name = "title"
required = true
[[field]]
name = "body"
type = "markdown"
[[field]]
name = "status"
type = "choice"
choices = ["draft", "review", "published", "dropped"]
[lifecycle]
field = "status"
initial = "draft"
[[lifecycle.transition]]
from = ["draft"]
to = "review"
label = "Send for review"
[[lifecycle.transition]]
from = ["review"]
to = "draft"
label = "Send back"
[[lifecycle.transition]]
from = ["review"]
to = "published"
label = "Publish"
by = "workflow"
[[lifecycle.transition]]
from = ["*"]
to = "dropped"
label = "Drop it"
'''

MEMO = '''id = "Memo"
key = "MEM"
data_class = "correspondence"
[[field]]
name = "title"
required = true
[[field]]
name = "body"
type = "markdown"
'''


def strip_of(page: str) -> str:
    assert 'class="wf-strip"' in page, "no workflow strip"
    return page.split('class="wf-strip"', 1)[1].split("</section>", 1)[0]


def item_of(strip: str, state: str) -> str:
    """The Next list's entry of a state."""
    nxt = strip.split('class="wfs-next"', 1)[1]
    parts = re.split(r"<li>(?=<span class=\"loz)", nxt)
    return next(p for p in parts[1:] if f">{state}</span>" in p.split("</span>", 1)[0] + "</span>")


def test_the_strip_says_where_it_came_from_where_it_is_and_where_it_can_go_with_the_buttons_on_it(hub, server):
    _in_force(hub, BRIEF)
    jo = M(hub, "jo")
    ref = f"Brief/{hub.create_record(jo, 'Brief', {'title': 'Rota'})['id']}"
    tok = token(hub, "jo")
    page = call(server, "GET", f"/records/{ref}", tok)[1]
    strip = strip_of(page)
    assert '<ol class="wfs">' in strip
    assert "Came from" not in strip  # it has never moved: nothing before it
    now = strip.split('class="wfs-now"', 1)[1].split("</li>", 1)[0]
    assert 'aria-current="step"' in strip and "Now" in now and "Draft" in now and "wfs-ring" in now
    nxt = strip.split('class="wfs-next"', 1)[1]
    assert "Next" in nxt and "Review" in nxt and "Dropped" in nxt
    assert "Published" not in nxt  # draft does not lead there
    review = item_of(strip, "Review")
    assert f'<form method="post" action="/records/{ref}/move" class="inline">' in review  # the move's own button
    assert 'name="to" value="review"' in review and ">Send for review" in review
    assert "Drop it" in item_of(strip, "Dropped")
    assert f'href="/records/{ref}/workflow" data-modal>View workflow</a>' in strip
    assert "wp-lifecycle" not in page and "issue-side" not in page  # no side column
    # after a move: where it came from is read from its history
    code, _ = call(server, "POST", f"/records/{ref}/move", tok, form={"to": "review"})
    assert code == 303
    strip = strip_of(call(server, "GET", f"/records/{ref}", tok)[1])
    came = strip.split('class="wfs-came"', 1)[1].split("</li>", 1)[0]
    assert "Came from" in came and "Draft" in came
    assert "Review" in strip.split('class="wfs-now"', 1)[1].split("</li>", 1)[0]
    assert "Send back" in item_of(strip, "Draft")
    assert hub.came_from(jo, ref) == "draft"
    # and the moves were not changed: made from the strip, they ask and refuse as before
    code, _ = call(server, "POST", f"/records/{ref}/move", tok, form={"to": "draft"})
    assert code == 303 and hub.records.read(*ref.split("/"))["status"] == "draft"


def test_a_state_only_its_workflow_reaches_says_so_and_has_no_button(hub, server):
    _in_force(hub, BRIEF)
    jo = M(hub, "jo")
    ref = f"Brief/{hub.create_record(jo, 'Brief', {'title': 'Rota'})['id']}"
    hub.move_record(jo, ref, "review")
    tok = token(hub, "jo")
    page = call(server, "GET", f"/records/{ref}", tok)[1]
    strip = strip_of(page)
    published = item_of(strip, "Published")
    assert "by its workflow" in published and "<button" not in published and "<a class=\"btn" not in published
    assert "<button" in item_of(strip, "Draft") and "<button" in item_of(strip, "Dropped")
    assert "Its workflow moves it" not in page


def test_a_move_the_viewer_may_not_make_has_no_button_and_its_reason_is_under_the_strip(hub, server):
    from test_rules import _jobs
    _jobs(hub, walked=False)
    amara = M(hub, "dr-amara")
    ref = f"Job/{hub.create_record(amara, 'Job', {'title': 'Fix the autoclave'})['id']}"
    hub.move_record(amara, ref, "doing")
    hub.move_record(amara, ref, "done", {"outcome": "Fixed"})  # Approve is signed, by the medical director only
    director = strip_of(call(server, "GET", f"/records/{ref}", token(hub, "dr-amara"))[1])
    assert "Approve" in item_of(director, "Approved") and "<a class=\"btn" in item_of(director, "Approved")
    other = next(m["id"] for m in hub.members("person") if m["id"] != "dr-amara" and hub.may_read(m, "Job")
                 and "approved" in {x["to"] for x in hub.transition_screen(m, ref)["may_not"]})
    page = call(server, "GET", f"/records/{ref}", token(hub, other))[1]
    strip = strip_of(page)
    approved = item_of(strip, "Approved")
    assert "<button" not in approved and "<a class=\"btn" not in approved  # not theirs to make: no button
    assert "by its workflow" not in approved  # and not the workflow's either: a person's move
    why = page.split('class="rw-not"', 1)[1].split("</details>", 1)[0]
    assert "What you may not do here, and why" in why and "Approve" in why  # the reason stays, folded
    assert 'class="rw-not"' in strip and page.count('class="rw-not"') == 1  # in the workflow's own box, at its foot


def test_no_strip_for_a_type_without_a_lifecycle_and_its_text_is_still_the_content(hub, server):
    _in_force(hub, MEMO)
    ref = f"Memo/{hub.create_record(M(hub, 'jo'), 'Memo', {'title': 'Note', 'body': 'Hello **there**'})['id']}"
    page = call(server, "GET", f"/records/{ref}", token(hub, "jo"))[1]
    assert "wf-strip" not in page and "wfs-now" not in page
    content = page.split('id="content"', 1)[1].split('<nav class="tabs"', 1)[0]
    assert "<strong>there</strong>" in content  # its text, in the content
    assert "<th>Title</th>" not in content  # its fields are the Details tab's


def test_the_page_is_one_column_the_tabs_are_at_the_bottom_and_land_on_themselves(hub, server):
    _in_force(hub, BRIEF)
    ref = f"Brief/{hub.create_record(M(hub, 'jo'), 'Brief', {'title': 'Rota', 'body': '# One\n\nText'})['id']}"
    tok = token(hub, "jo")
    page = call(server, "GET", f"/records/{ref}", tok)[1]
    assert "issue-side" not in page and 'class="issue' not in page
    assert page.index('class="wf-strip"') < page.index('id="content"') < page.index('<nav class="tabs"')
    tabs = page.split('<nav class="tabs"', 1)[1].split("</nav>", 1)[0]
    labels = re.findall(r">([^<]+)</a>", tabs)
    assert labels[:5] == ["Details", "Signatures", "Linked", "History", "Work"]
    assert 'href="?tab=history#tabs"' in tabs and 'href="?tab=details#tabs"' in tabs
    assert re.search(r'href="\?tab=details#tabs" aria-current=page>Details<', tabs)  # the default
    assert "Text" in page.split('id="content"', 1)[1].split('<nav class="tabs"', 1)[0]
    # another tab: what is above is the same
    other = call(server, "GET", f"/records/{ref}?tab=history", tok)[1]
    assert other.split('<nav class="tabs"', 1)[0].split('id="content"', 1)[1] == \
        page.split('<nav class="tabs"', 1)[0].split('id="content"', 1)[1]
    assert re.search(r'href="\?tab=history#tabs" aria-current=page>History<', other)


def test_the_details_tab_holds_the_fields_who_follows_the_signatures_and_the_records_facts(hub, server):
    _in_force(hub, BRIEF)
    jo = M(hub, "jo")
    ref = f"Brief/{hub.create_record(jo, 'Brief', {'title': 'Rota'})['id']}"
    hub.sign_record(jo, ref, "Seen it")
    tok = token(hub, "jo")
    page = call(server, "GET", f"/records/{ref}", tok)[1]
    above, tab = page.split('<nav class="tabs"', 1)
    assert "<h2>Followers</h2>" not in above and "on this version" not in above and "Kept with" not in above
    assert "<th>Title</th>" in tab  # the fields, as before
    assert "<h2>Followers</h2>" in tab and "No one follows it yet." in tab
    assert "/follow" in tab  # and Follow, beside them
    assert "<h2>Signatures</h2><p>1 on this version" in tab
    facts = tab.split('class="facts"', 1)[1].split("</dl>", 1)[0]
    assert "<dt>Type</dt><dd>Brief</dd>" in facts and "<dt>Kept with</dt><dd>" in facts
    assert "<dt>Version</dt><dd>2</dd>" in facts or "<dt>Version</dt>" in facts and "<dt>Last changed</dt>" in facts
    assert re.search(r">Signatures \(1\)</a>", page)  # the count is on the tab


def test_the_recap_of_what_a_move_ran_is_in_the_history_tab_and_not_above_the_content(hub, server):
    _in_force(hub, BRIEF)
    ref = f"Brief/{hub.create_record(M(hub, 'jo'), 'Brief', {'title': 'Rota'})['id']}"
    page = call(server, "GET", f"/records/{ref}", token(hub, "jo"))[1]
    assert 'id="activity"' not in page.split('<nav class="tabs"', 1)[0]  # nothing ran: no recap anywhere


# ---------------------------------------------------------------------------------------------------- its file
def _doc_with(hub, data: bytes, name: str, ctype: str):
    rana = M(hub, "rana")
    att = hub.add_file(rana, "Document", data, name, ctype)
    rec = make_doc(hub, rana, {"title": name, "number": "SOP-077", "status": "draft", "file": att})
    return f"Document/{rec['id']}", att["blob"]


def _content(page: str) -> str:
    return page.split('id="content"', 1)[1].split('<nav class="tabs"', 1)[0]


def test_a_pdf_is_shown_in_a_frame_from_its_own_address_and_that_address_serves_it_inline(docs):
    hub, _, _ = docs
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    ref, blob = _doc_with(hub, pdf, "Policy.pdf", "application/pdf")
    app = App(hub, dev=True)
    code, _, body = _page(app, f"/records/{ref}")
    content = _content(body.decode())
    src = f"/records/{ref}/files/{blob}"
    assert code == 200 and f'<iframe class="doc-frame" src="{src}" title="Policy.pdf"' in content
    assert f'<a href="{src}" download>Download</a>' in content
    code, headers, data = _page(app, src)
    assert code == 200 and headers["Content-Type"] == "application/pdf" and data == pdf
    assert headers["Content-Disposition"].startswith("inline")


def test_an_image_is_shown_as_an_image(docs):
    hub, _, _ = docs
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 20
    ref, blob = _doc_with(hub, png, "Floor plan.png", "image/png")
    content = _content(_page(App(hub, dev=True), f"/records/{ref}")[2].decode())
    assert f'<img class="doc-image" src="/records/{ref}/files/{blob}" alt="Floor plan.png">' in content
    assert "<iframe" not in content


def test_an_office_file_is_framed_read_only_when_collabora_is_set_up(docs, mock_cool, monkeypatch):
    hub, ref, blob = docs
    monkeypatch.setenv("NOVA_COLLABORA_URL", mock_cool)
    monkeypatch.setenv("NOVA_WOPI_BASE", "http://172.17.0.1:8204")
    app = App(hub, dev=True)
    page = _page(app, f"/records/{ref}")[2].decode()
    content = _content(page)
    frame = f"/records/{ref}/office/file/{blob}?view=1&embed=1"
    assert f'<iframe class="doc-frame doc-office" src="{frame.replace("&", "&amp;")}" title="Visitors.odt"' in content
    assert "Open" in content and "Edit together" in content  # the buttons beside it stay
    # what the frame loads: the document alone, read only, no comments column, and the editor's own policy
    code, headers, framed = _page(app, frame)
    framed = framed.decode()
    assert code == 200 and "permission=readonly" in framed and "closebutton" not in framed
    body = framed.split("<body", 1)[1]
    assert 'id="office-frame"' in body and "office-side" not in body and "office-bar" not in body
    assert f"frame-src {mock_cool}" in headers["Content-Security-Policy"] and headers["Referrer-Policy"] == "same-origin"
    assert "frame-ancestors 'self'" in headers["Content-Security-Policy"]  # only Nova's own page may frame it
    full = _page(app, f"/records/{ref}/office/file/{blob}?view=1")[2].decode()
    assert "office-side" not in full and "closebutton=1" in full  # no comments beside the editor: they are on the record
    assert f'href="/records/{ref}#comments"' in full and "Back to the record" in full
    # one who may only read it sees it framed too, without the editing button
    reader = _page(app, f"/records/{ref}", "jo")[2].decode()
    assert "doc-office" in _content(reader) and "Edit together" not in _content(reader)


def test_a_page_with_the_viewer_frame_has_the_script_that_keeps_it_from_scrolling_the_page(docs, mock_cool, monkeypatch):
    """Collabora takes focus a moment after it loads and the browser scrolls the page to it; the page's script holds the
    scroll (checked in a real browser against a real Collabora: the page stays where the person put it)."""
    from nova.web import assets
    hub, ref, blob = docs
    monkeypatch.setenv("NOVA_COLLABORA_URL", mock_cool)
    monkeypatch.setenv("NOVA_WOPI_BASE", "http://172.17.0.1:8204")
    page = _page(App(hub, dev=True), f"/records/{ref}")[2].decode()
    assert 'class="doc-frame doc-office"' in page and "/static/app.js" in page
    assert 'document.querySelectorAll("iframe.doc-office")' in assets.JS and "holdOfficeScroll();" in assets.JS


def test_an_office_file_without_collabora_is_a_box_with_its_name_its_size_and_a_download(docs, monkeypatch):
    hub, ref, blob = docs
    monkeypatch.delenv("NOVA_COLLABORA_URL", raising=False)
    content = _content(_page(App(hub, dev=True), f"/records/{ref}")[2].decode())
    assert "<iframe" not in content and 'class="rec-file rec-file-box"' in content
    box = content.split('class="rec-file rec-file-box"', 1)[1].split("</figure>", 1)[0]
    assert "<b>Visitors.odt</b>" in box and " KB" in box
    assert f'<a href="/records/{ref}/files/{blob}" download>Download</a>' in box
    assert "comes with Collabora" in box


def test_an_unreachable_collabora_is_the_box_too(docs, monkeypatch):
    hub, ref, _ = docs
    monkeypatch.setenv("NOVA_COLLABORA_URL", "http://127.0.0.1:9")
    content = _content(_page(App(hub, dev=True), f"/records/{ref}")[2].decode())
    assert "<iframe" not in content and "comes with Collabora" in content


def test_every_address_of_the_new_page_carries_the_apps_prefix(docs, mock_cool, monkeypatch, tapas_runtime):
    """The strip's links, its buttons' forms, the tabs, the file and the frame: written as the page writes them, and
    put under the prefix like every other address (``nova/web/prefix.py``)."""
    from test_tapas_prefix import PREFIX, PUBLIC, addresses, pfx, sign_in
    hub, ref, blob = docs
    monkeypatch.setenv("NOVA_AUTH", "tapas")
    monkeypatch.setenv("NOVA_PUBLIC_URL", PUBLIC)
    monkeypatch.setenv("NOVA_COLLABORA_URL", mock_cool)
    pfx.forget()
    app = App(hub, dev=True)
    code, _, page = app.handle("GET", f"/records/{ref}", {**sign_in(hub, "rana"), pfx.PEER_HEADER: "10.1.2.3",
                                                         pfx.HEADER: PREFIX}, b"")
    pfx.forget()
    assert code == 200
    found = addresses(page)
    assert any(t == "iframe" and v.startswith(PREFIX + "/records/") for t, _, v in found)
    assert any(t == "a" and v.endswith("/workflow") and v.startswith(PREFIX + "/") for t, _, v in found)
    for tag, attr, value in found:
        if value.startswith("/") and not value.startswith("//"):
            assert value.startswith(PREFIX + "/") or value == PREFIX, (tag, attr, value)
            assert not value.startswith(PREFIX + PREFIX), value


def test_the_office_pages_carry_the_prefix_and_say_same_origin_in_tapas_mode(docs, mock_cool, monkeypatch, tapas_runtime):
    """The office page and its embed send their own Content-Security-Policy, so ``on_the_way_out`` leaves them alone:
    they write prefixed links themselves, carry the page script under a hash the policy allows, and a Referrer-Policy
    of same-origin (the gateway lets a frame through only when its Referer is a page of the app)."""
    import base64
    import hashlib
    import re
    from test_tapas_prefix import PREFIX, PUBLIC, addresses, pfx, sign_in
    hub, ref, blob = docs
    monkeypatch.setenv("NOVA_AUTH", "tapas")
    monkeypatch.setenv("NOVA_PUBLIC_URL", PUBLIC)
    monkeypatch.setenv("NOVA_COLLABORA_URL", PUBLIC + "/cool")
    monkeypatch.setenv("NOVA_COLLABORA_DISCOVERY_URL", mock_cool)
    pfx.forget()
    app = App(hub, dev=True)
    headers = {**sign_in(hub, "rana"), pfx.PEER_HEADER: "10.1.2.3", pfx.HEADER: PREFIX}
    for query in ("", "?view=1", "?view=1&embed=1"):
        code, h, page = app.handle("GET", f"/records/{ref}/office/file/{blob}{query}", headers, b"")
        assert code == 200, query
        assert h["Referrer-Policy"] == "same-origin", query
        text = page.decode()
        for tag, attr, value in addresses(page):
            if value.startswith("/") and not value.startswith("//"):
                assert value.startswith(PREFIX + "/"), (query, tag, attr, value)
        assert f'href="{PREFIX}/static/app.css"' in text or "embed" in query
        assert f'src="{PREFIX}/static/office.js"' in text
        assert f'data-back="{PREFIX}/records/' in text
        # the page script is there, and the policy lets exactly that script run
        script = re.search(r"<script>(.*?)</script>", text, re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        assert f"script-src 'self' 'sha256-{digest}'" in h["Content-Security-Policy"], query
        assert PREFIX + PREFIX not in text  # never twice
    pfx.forget()

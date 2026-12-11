"""UI 7.2-7.4 and phase 8: narrow screens, accessibility and the visual system. There is no browser here, so these read the
style sheet, the script and the HTML the server draws: the tokens pass 4.5:1, nothing is faded by opacity, the page holds its
breakpoints and its six sizes, the filters are labelled, a refusal is tied to its field, and a type's page opens on what it
keeps and who decides."""

import json
import re

from notes import notes  # noqa: F401 - a fixture: dms and its demo, with a few notes
from test_web import call, server, token  # noqa: F401 - server is a fixture the notes use
from test_page_editor import _chrome, _run_in_chrome
from nova.web import assets
from nova.web.server import App

CSS = assets.CSS


def _tokens(block: str) -> dict:
    return dict(re.findall(r"--([a-z0-9-]+):(#[0-9a-fA-F]{6})\b", block))


LIGHT = _tokens(CSS[:CSS.index("@media (prefers-color-scheme:dark)")])
DARK = _tokens(assets._DARK)


def _lum(hexcolour: str) -> float:
    r, g, b = (int(hexcolour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def _rules(css: str):
    for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        yield m.group(1).strip(), m.group(2)


TEXT_PAIRS = (
    [(f"{k}-fg", f"{k}-bg") for k in ("loz-default", "loz-inprogress", "loz-success", "loz-removed", "loz-moved", "loz-new",
                                      "lozb-default", "lozb-inprogress", "lozb-success", "lozb-removed", "lozb-moved", "lozb-new")]
    + [("fg", "bg"), ("subtle", "bg"), ("subtlest", "bg"), ("subtle", "sunken"), ("subtlest", "sunken"), ("subtle", "neutral"),
       ("subtlest", "input-bg"), ("subtlest", "input-hover"), ("link", "bg"), ("link", "sunken"), ("selected-fg", "selected-bg"),
       ("danger-fg", "danger-bg"), ("success-fg", "success-bg"), ("warning-fg", "warning-bg"), ("info-fg", "info-bg"),
       ("discovery-fg", "discovery-bg"), ("brand-fg", "brand"), ("danger-on", "danger"), ("ki-fg", "ki-task"),
       ("ki-fg", "ki-gate"), ("ki-fg", "ki-notice"), ("ki-fg", "ki-hold"), ("ki-fg", "ki-automation"), ("fg", "raised")])
GRAPHIC_PAIRS = [("border-bold", "bg"), ("border-bold", "sunken"), ("border-bold", "raised"), ("brand", "bg"), ("link", "bg"), ("link", "sunken")]


def test_the_colour_tokens_reach_the_contrast_the_page_needs_in_both_themes():
    """Stage pills, diagram labels and placeholders read at 4.5:1 (text) and the lines and shapes of a diagram at 3:1."""
    for name, t in (("light", LIGHT), ("dark", DARK)):
        for fg, bg in TEXT_PAIRS:
            assert _ratio(t[fg], t[bg]) >= 4.5, f"{name}: {fg} on {bg} is {_ratio(t[fg], t[bg]):.2f}"
        for fg, bg in GRAPHIC_PAIRS:
            assert _ratio(t[fg], t[bg]) >= 3.0, f"{name}: {fg} on {bg} is {_ratio(t[fg], t[bg]):.2f}"
    # a placeholder is the secondary text's own colour, at full strength, never the browser's lighter grey
    assert re.search(r"::placeholder\{color:var\(--subtlest\);opacity:1\}", CSS)


def test_no_pill_or_diagram_label_is_faded_with_opacity():
    """A faded copy of a pill was 2.6-3.5:1; the quiet state is the quiet surface and text, so it keeps its contrast."""
    faded = [sel for sel, body in _rules(CSS)
             if re.search(r"(?<![-\w])opacity:\s*(?!1\b)\.?\d", body)
             and re.search(r"\.loz\b|\.lc-node|\.lc-edge|\.lc-key|\.fl-node|\.wfs-came|\.wf-state|\.subtasks|\.thread\.resolved", sel)]
    # a state being dragged or waiting for the server is not a state of the work; the others must hold their contrast
    assert not [s for s in faded if "dragging" not in s and "pending" not in s], faded
    assert "fill:var(--link)" in CSS and ".lc-node.current rect{stroke:var(--link)" in CSS   # a ring the dark theme can see
    assert ".lc-node.dim rect{fill:var(--sunken)" in CSS and ".fl-node.st-skipped rect.box{fill:var(--sunken)" in CSS


def test_a_focused_thing_is_never_under_the_sticky_bar():
    assert re.search(r"html\{scroll-padding-top:72px\}", CSS)           # the 56 px bar and a gap
    assert re.search(r"html:has\(\.ribbon\)\{scroll-padding-top:\d+px\}", CSS)   # the settings' ribbon under it, on a phone


def test_the_waiting_mark_shows_on_any_surface_and_differs_in_shape():
    rule = next(body for sel, body in _rules(CSS) if sel == ".ki.wait")
    assert "box-shadow:inset 0 0 0 2px var(--fg)" in rule and "background:transparent" in rule


def test_every_size_corner_and_breakpoint_comes_from_the_tokens():
    sizes = set(re.findall(r"font-size:var\(--fs-(\d)\)", CSS))
    assert sizes <= {"1", "2", "3", "4", "5", "6"} and len(sizes) <= 6
    literal = [(sel, n) for sel, body in _rules(CSS) for n in re.findall(r"font-size:(\d+)px", body)]
    assert all(assets._is_svg_text(sel) for sel, _ in literal), [x for x in literal if not assets._is_svg_text(x[0])]
    assert not re.search(r"border-radius:\d+px", CSS), "a corner is a radius token, not pixels"
    assert not re.search(r"rgba?\(0,\s*0,\s*0,\s*\.0\d\)", CSS), "a shadow is a shadow token"
    widths = {int(w) for w in re.findall(r"(?:max|min)-width:(\d+)px\)", " ".join(re.findall(r"@media[^{]*", CSS)))}
    allowed = set(assets.BREAKPOINTS) | {b + 1 for b in assets.BREAKPOINTS}
    assert widths <= allowed, widths - allowed
    # and a size or width written by hand lands on a token
    out = assets.on_tokens(".a{font-size:13px;border-radius:8px}.lc-node text{font-size:11px}"
                           "@media (max-width:700px){.b{font:600 9px/14px x;border-radius:2px}}@media (min-width:700px){.c{}}")
    assert "font-size:var(--fs-2);border-radius:var(--radius-md)" in out and ".lc-node text{font-size:11px}" in out
    assert "@media (max-width:900px){.b{font:600 var(--fs-1)/14px x;border-radius:var(--radius-xs)}}" in out
    assert "@media (min-width:641px)" in out


def test_the_sidebar_is_icons_in_the_middle_and_the_navigator_starts_folded_below_1366():
    boot = assets.COLS_BOOT
    assert f"w<={assets.RAIL_MAX}" in boot.replace(" ", "") and f"wide()<{assets.TREE_MIN}" in boot and "@RAIL@" not in boot
    assert "html.side-icons .side a.nav" in CSS and "font-size:0" in CSS and "html.side-icons .col-resizer[data-col=side]" in CSS
    # what a person chose, kept, wins over the default; a default is not kept at all
    assert 'if(v==="1")return true;if(v==="0")return false' in boot and "if(!!v===dflt(c))localStorage.removeItem" in boot
    if _chrome():
        out = _run_in_chrome("""
          var boot = %s, rows = [];
          [[1000, null], [1000, "0"], [1500, null], [1500, "1"], [800, null]].forEach(function (c) {
            localStorage.clear();
            if (c[1] !== null) localStorage.setItem("nova.cols./.nav.hidden", c[1]);
            Object.defineProperty(document.documentElement, "clientWidth", { value: c[0], configurable: true });
            document.documentElement.className = "";
            (new Function(boot.replace("HAS_NAV=false", "HAS_NAV=true")))();
            var r = document.documentElement;
            rows.push([r.classList.contains("side-icons"), r.classList.contains("nav-hidden"), r.style.getPropertyValue("--side-w")]);
          });
          document.getElementById("out").textContent = JSON.stringify(rows);
        """ % json.dumps(re.sub(r"HAS_NAV=@HASNAV@", "HAS_NAV=true", boot)))
        assert json.loads(out) == [[True, True, "56px"], [True, False, "56px"], [False, False, "240px"],
                                   [False, True, "240px"], [False, True, "240px"]]


def test_a_phone_gets_search_stacked_rows_and_boards_that_scroll_by_column():
    narrow = assets.NARROW_CSS
    assert "@media (max-width:900px){\n  .top form.search{display:block" in narrow       # search is there at 900 and below
    assert "main table.stacked:not(.kv)" in narrow and "content:attr(data-label)" in narrow and "tr.stack-head{display:none}" in narrow
    assert "scroll-snap-type:x proximity" in narrow and ".board>.col{scroll-snap-align:start}" in narrow
    assert ".filters select{width:100%!important}" in narrow and "details.menu-pop>ul{max-width:calc(100vw - 32px)}" in narrow
    # the script gives each cell its column's name, to tables with one header row and no spanning cells
    js = assets.NARROW_JS
    assert 'c.setAttribute("data-label", names[j])' in js and 'head.classList.add("stack-head")' in js and "colSpan > 1" in js


def test_the_page_draws_a_search_icon_the_rail_names_and_the_navigators_button(notes):  # noqa: F811
    hub, srv = notes
    sam = token(hub, "sam")
    page = call(srv, "GET", "/", sam)[1]
    assert 'class="search-icon"' in page and 'aria-label="Search records or open a key"' in page
    links = re.findall(r'<a class="nav[^"]*" href="[^"]*"[^>]*>', page)
    assert links and all(" title=" in a for a in links)       # the rail has no words: each link says its name by its title
    doc = hub.records.search("Document", limit=None)[0]
    two = call(srv, "GET", f"/records/Document/{doc['id']}", sam)[1]
    assert re.search(r'<button type="button" class="pane-toggle" data-col="nav"[^>]*>.*?<span class="pane-name" aria-hidden="true">'
                     r'Navigator</span></button>', two, re.S)


def test_the_all_work_filters_have_labels(notes):  # noqa: F811
    hub, srv = notes
    page = call(srv, "GET", "/runs", token(hub, "rana"))[1]
    form = re.search(r'<form class="filters".*?</form>', page, re.S).group(0)
    for ident in ("runs-q", "runs-workflow", "runs-status"):
        assert f'<label class="visually-hidden" for="{ident}">' in form and f'id="{ident}"' in form
    assert 'role="search"' in form


def test_the_person_picked_for_work_is_named_by_its_label_and_the_note_is_read_with_it(notes):  # noqa: F811
    hub, srv = notes
    app = App(hub, dev=False)
    people = [{"id": "priya", "name": "Priya"}, {"id": "daniel", "name": "Daniel"}]
    html = app._assign_selects([{"key": "wf/sign", "title": "Sign it", "workflow": "A workflow", "role": "document-controller",
                                 "people": people, "barred": [{"name": "Noah", "why": "he wrote it"}]}], {}, here="wf")
    label = re.search(r"<label>.*?</label>", html, re.S).group(0)
    assert "<small" not in label and "goes to this person" not in label and "Sign it" in label
    ident = re.search(r'aria-describedby="([^"]+)"', label).group(1)
    note = re.search(rf'<small class="help" id="{ident}">(.*?)</small>', html, re.S).group(1)
    assert "It goes to this person" in note and "Not Noah: he wrote it." in note


def test_a_reason_that_starts_with_a_fields_label_is_tied_to_that_field():
    js = assets.NARROW_JS
    for word in ('querySelectorAll("ul.problems li, .flash.error ul li")', 'c.setAttribute("aria-invalid", "true")',
                 'c.setAttribute("aria-describedby", by.join(" "))', "li.id = li.id ||"):
        assert word in js, word


def test_the_mention_list_is_a_combobox_that_says_whether_it_is_open():
    js = assets.JS
    box = js[js.index("function atPicker("):js.index("function atPickerCE(")]
    for word in ('area.setAttribute("role", "combobox")', 'area.setAttribute("aria-autocomplete", "list")',
                 'area.setAttribute("aria-controls", id)', 'area.setAttribute("aria-expanded", "true")',
                 'area.setAttribute("aria-expanded", "false")'):
        assert word in box, word
    assert 'removeAttribute("aria-controls")' not in box          # the box controls its list when the list is shut too


def test_one_icon_means_one_thing():
    from collections import Counter
    assert [k for k, n in Counter(assets.ICONS.values()).items() if n > 1] == []


def test_each_settings_entry_has_its_own_icon(notes):  # noqa: F811
    hub, srv = notes
    app = App(hub, dev=False)
    rana = hub.member("rana")
    icons = [ic for _, links in app._settings(rana) for *_, ic in links]
    assert len(icons) == len(set(icons)), icons


def test_a_types_page_opens_on_what_it_keeps_and_who_decides_with_its_json_folded(notes):  # noqa: F811
    hub, srv = notes
    page = call(srv, "GET", "/define/types/Document", token(hub, "rana"))[1]
    assert "<h3>What it keeps</h3>" in page and "<h3>Who decides</h3>" in page
    assert re.search(r"<li><b>Document controller</b>: [^<]*Approve the document for use", page)
    assert page.count("<h3>Who decides</h3>") == 1          # in one place, not once for each workflow
    fold = re.search(r"<details class=\"section\"><summary>The text of v\d+ \(JSON\)</summary><pre class=\"code\">", page)
    assert fold and page.index("What it keeps") < fold.start() and "<details class=\"section\" open" not in page
    # the type's own page proposes changes in the form
    assert 'href="/define/types/Document/edit">Propose a change' in page

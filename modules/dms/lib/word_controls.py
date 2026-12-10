"""The fill-in fields (content controls) of a Word document part, found and rewritten as text, with the standard library.

A part is edited as text, never parsed and written back, so its namespaces, ``mc:Ignorable`` and every attribute stay as
Word wrote them. The text is checked first (``office_flip.xml_root``): it is well-formed, declares no DTD or entity, and
is within the size bound, so the scan here sees real markup. What this file does that Collabora does not: it tells a
**block-level** rich-text field (its content is paragraphs of its own) from an inline one, and it fills one with one
paragraph for each line given."""

import re
from html import unescape
from xml.sax.saxutils import escape

_SDT = re.compile(r"<(/?)w:sdt(?=[\s>/])[^>]*?(/?)>")
_CONTENT = re.compile(r"<w:sdtContent\b[^>]*?(/?)>")
_TAG = re.compile(r'<w:tag\s+w:val="([^"]*)"')
_ALIAS = re.compile(r'<w:alias\s+w:val="([^"]*)"')
_TEXTS = re.compile(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>")
_KINDS = (("plain-text", r"<w:text\b"), ("date", r"<w:date\b"), ("drop-down-list", r"<w:dropDownList\b"),
          ("combo-box", r"<w:comboBox\b"), ("picture", r"<w:picture\b"), ("checkbox", r"<w14:checkbox\b"),
          ("other", r"<w:(?:docPartObj|citation|bibliography|equation|group)\b"))
FILL_IN = {"plain-text", "rich-text", "date", "drop-down-list", "combo-box"}  # the kinds whose words are written
_PLACEHOLDER_STYLE = re.compile(r'<w:rStyle\s+w:val="(?:ContentControlPlaceholder|PlaceholderText)"\s*/>')
_EMPTY_RPR = re.compile(r"<w:rPr>\s*</w:rPr>")
_BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


class Control:
    """One control. (A plain class: a module's lib/ code is not an importable module, which dataclasses need.)
    ``index`` is its place among the part's controls in the order their opening tags come; ``start``, ``open_end`` and
    ``end`` where its tags are; ``props`` its own properties; ``kind`` as Collabora names them ("other" is a built-in block,
    a table of contents or a citation); ``inner`` the inside of its sdtContent; ``kids`` the controls inside it; ``block`` a
    rich-text field whose content is paragraphs of its own; ``shown`` the words it holds now (a placeholder, in a template)."""

    def __init__(self, index: int, start: int, open_end: int, end: int):
        self.index, self.start, self.open_end, self.end = index, start, open_end, end
        self.props, self.tag, self.alias, self.kind, self.shown = "", "", "", "rich-text", ""
        self.inner: tuple[int, int] = (0, 0)
        self.kids: list = []
        self.block = False


def scan(xml: str) -> list[Control]:
    """Every control of ``xml``, in document order. A tag opening is matched with its closing by nesting."""
    found, stack = [], []
    for m in _SDT.finditer(xml):
        if m.group(2):  # <w:sdt/>: no content
            continue
        if not m.group(1):
            c = Control(len(found), m.start(), m.end(), m.end())
            if stack:
                stack[-1].kids.append(c)
            found.append(c)
            stack.append(c)
        elif stack:
            stack.pop().end = m.end()
    for c in found:
        if not c.end > c.open_end:
            continue
        body = xml[c.open_end:c.end]
        content = _CONTENT.search(body)
        pr_end = content.start() if content else len(body)
        c.props = body[:pr_end]
        c.kind = next((k for k, rx in _KINDS if re.search(rx, c.props)), "rich-text")
        t, a = _TAG.search(c.props), _ALIAS.search(c.props)
        c.tag, c.alias = unescape(t.group(1)) if t else "", unescape(a.group(1)) if a else ""
        if content:
            a0 = c.open_end + content.end()
            c.inner = (a0, a0) if content.group(1) else (a0, max(a0, xml.rfind("</w:sdtContent>", a0, c.end)))
            inside = xml[c.inner[0]:c.inner[1]]
            c.block = c.kind == "rich-text" and not c.kids and bool(re.match(r"\s*<w:p[\s>]", inside))
            c.shown = " ".join("".join(_TEXTS.findall(inside)).split())
    return found


def lines_of(value: str) -> list[str]:
    """The paragraphs a text makes: one for each line, blank lines being the space between them."""
    return [l for l in re.split(r"\r\n|\r|\n", str(value)) if l.strip()]


def _paragraph(text: str, ppr: str, rpr: str) -> str:
    runs = []
    for i, piece in enumerate(_BAD_CHARS.sub("", text).split("\t")):
        if i:
            runs.append("<w:tab/>")
        if piece:
            runs.append(f'<w:t xml:space="preserve">{escape(piece)}</w:t>')
    return f"<w:p>{ppr}<w:r>{rpr}{''.join(runs)}</w:r></w:p>"


def fill_paragraphs(xml: str, values: dict[int, str], controls: list[Control] | None = None) -> str:
    """``xml`` with each block-level rich-text control in ``values`` (``{index: text}``) holding one paragraph for each
    line of its text, in the paragraph properties and the run properties of the paragraph it held (a placeholder's
    look is left off). A control that is not block-level, or has another control inside it, is left alone."""
    controls = scan(xml) if controls is None else controls
    changes = []
    for c in controls:
        text = values.get(c.index)
        lines = lines_of(text) if text is not None else []
        if not lines or not c.block:
            continue
        inside = xml[c.inner[0]:c.inner[1]]
        first = re.match(r"\s*<w:p(?:\s[^>]*)?>(.*?)</w:p>", inside, re.S)
        body = first.group(1) if first else ""
        ppr = re.match(r"\s*<w:pPr>.*?</w:pPr>", body, re.S)
        ppr = ppr.group(0).strip() if ppr else ""
        run = re.search(r"<w:r(?:\s[^>]*)?>\s*(<w:rPr>.*?</w:rPr>)", body[len(ppr):], re.S)
        rpr = _EMPTY_RPR.sub("", _PLACEHOLDER_STYLE.sub("", run.group(1))) if run else ""
        paragraphs = "".join(_paragraph(l, ppr, rpr) for l in lines)
        props = xml[c.open_end:c.open_end + len(c.props)]
        props = _EMPTY_RPR.sub("", _PLACEHOLDER_STYLE.sub("", props.replace("<w:showingPlcHdr/>", "")))
        changes.append((c.open_end, c.inner[1], props + xml[c.open_end + len(c.props):c.inner[0]] + paragraphs))
    out, at = [], 0
    for start, end, new in sorted(changes):
        out += [xml[at:start], new]
        at = end
    out.append(xml[at:])
    return "".join(out)


def fill_one(xml: str, c: Control, text: str) -> str | None:
    """``xml`` with the control ``c`` (found by :func:`scan` of this same text) holding one paragraph for each line of
    ``text``, or None when that cannot be done to it. A block-level control is rewritten in place. A control that Collabora
    has written as a plain-text field, alone in a paragraph (which is how it hands back a rich-text field on a line of its
    own), is made a block-level rich-text field again, holding the paragraphs, in the paragraph's properties; one that
    shares its paragraph with other words is left as it is (its lines are line breaks)."""
    if c.block:
        return fill_paragraphs(xml, {c.index: text}, [c])
    if c.kids or not lines_of(text):
        return None
    opens = [m for m in re.finditer(r"<w:p[\s>]", xml[:c.start])]
    if not opens:
        return None
    ps = opens[-1].start()
    pe = xml.find("</w:p>", c.end)
    if pe < 0 or "</w:p>" in xml[ps:c.start] or re.search(r"<w:p[\s>]", xml[c.end:pe]):
        return None
    para = xml[ps:pe + 6]
    ppr = re.search(r"<w:pPr>.*?</w:pPr>", para, re.S)
    ppr_text = ppr.group(0) if ppr else ""
    rest = para[:c.start - ps] + para[c.end - ps:]
    rest = re.sub(r"^<w:p(?:\s[^>]*)?>|</w:p>$", "", rest.strip())
    if rest.replace(ppr_text, "", 1).strip():
        return None
    inner = xml[c.inner[0]:c.inner[1]]
    rprs = [_EMPTY_RPR.sub("", _PLACEHOLDER_STYLE.sub("", r)) for r in re.findall(r"<w:rPr>.*?</w:rPr>", inner, re.S)]
    rpr = next((r for r in rprs if r.strip()), "")
    props = _EMPTY_RPR.sub("", _PLACEHOLDER_STYLE.sub("", re.sub(r"<w:text(?:\s[^>]*)?/>", "", c.props.replace("<w:showingPlcHdr/>", ""))))
    body = "".join(_paragraph(l, ppr_text, rpr) for l in lines_of(text))
    new = f"{xml[c.start:c.open_end]}{props}<w:sdtContent>{body}</w:sdtContent></w:sdt>"
    return xml[:ps] + new + xml[pe + 6:]

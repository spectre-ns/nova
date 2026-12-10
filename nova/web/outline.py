"""The outline: every space of a type as a folded tree, each opening to the folders and pages it holds, and theirs.

The page of a space type's list (the wiki's spaces, document control's) draws this instead of a table of spaces
(``RecordPages.page_records``). The nodes are ``Hub.outline``'s: what the member may read, one read of the store for each
type. The server draws all of it, folded (``<details>``, so it works without the script); the script
(``outline_assets.OUTLINE_JS``) remembers what was open, adds Expand all and Collapse all and the arrow keys.

Nothing here names a module's type: a node's icon comes from what its type is (a space, a folder under the core's
Folder base, a page that holds a file, a page) and its words from the record.
"""

from __future__ import annotations

import urllib.parse
from html import escape as e

from .. import schema

# One 16px outline icon per kind, drawn in the current colour (the stylesheet colours each kind).
ICON = {
    "space": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/>'
             '<rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "page": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    "document": '<path d="M6 3h8l5 5v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5M8 13h8M8 17h5"/>',
}


def _kind(pages, spaces: set[str], t: str, cache: dict) -> str:
    """What a node of type ``t`` looks like: a space, a folder (the core's base), a page that holds a file, a page."""
    if t not in cache:
        rt = pages.hub.record_type(t)
        cache[t] = ("space" if t in spaces else "folder" if pages.hub.is_a(t, "Folder")
                    else "document" if rt is not None and any(f["type"] == "attachment" for f in rt.fields) else "page")
    return cache[t]


def _lozenge(pages, rec: dict, rt) -> str:
    """The state, only where it helps: a record that is not yet what its readers may rely on. A type that says which
    state is in use (``in_use``) shows every other state; any other type shows what is not settled (done)."""
    lc = getattr(rt, "lifecycle", None)
    if not lc:
        return ""
    st = schema.first(rec, lc["path"])
    if st in (None, ""):
        return ""
    live = lc.get("in_use")
    if live:
        if st in ([live] if isinstance(live, str) else live):
            return ""
    elif pages._state_tone(st, rt) == "success":
        return ""
    return pages._state_loz(st, rt)


def _hold_mark(gov) -> str:
    """A short mark on a package's node and on the nodes it governs, where the package limits what may be done there:
    ``locked`` or ``frozen`` (``gov``: ``(the package's title, its hold, whether this node is the package)``). Where it
    has let go, or is editable, nothing is said: the node is as any other."""
    if not gov or gov[1] not in ("locked", "frozen"):
        return ""
    title = f"{gov[0]} is {gov[1]}" if gov[2] else f"In {gov[0]}, which is {gov[1]}"
    return f'<span class="loz moved" title="{e(title)}">{e(gov[1])}</span>'


def outline_html(pages, me, nodes: list[dict], space_type: str, *, current: str | None = None) -> str:
    """The tree of ``nodes`` (``Hub.outline``). ``current``: a record's reference, drawn as the one the reader is on,
    with the nodes above it open. The links are the page's own absolute paths (``record_href``), so an app's prefix
    is put on them as on every other page."""
    hub = pages.hub
    spaces, kinds = set(hub.space_types()), {}
    label = hub.record_type(space_type).plural or space_type
    keep: set[str] = set()   # the nodes above the current one

    def above(node: dict, path: tuple) -> bool:
        if node["ref"] == current:
            keep.update(path)
            return True
        return any(above(k, path + (node["ref"],)) for k in node["kids"])
    if current:
        any(above(n, ()) for n in nodes)

    held = hub._package_content_types() if hub.package_types() else frozenset()

    def governs(node: dict, above):
        """The package that holds the node, for its mark and for what is below it: ``(title, hold, is the node itself)``."""
        rt = hub.record_type(node["rec"]["resourceType"])
        if rt is not None and rt.package:
            st = schema.first(node["rec"], rt.lifecycle["path"]) if rt.lifecycle else None
            return hub.title(node["rec"]), hub.package_hold(rt, st), True
        return (above[0], above[1], False) if above and node["rec"]["resourceType"] in held else None

    def row(node: dict, tag: str, gov=None) -> str:
        rec = node["rec"]
        rt = hub.record_type(rec["resourceType"])
        kind = _kind(pages, spaces, rec["resourceType"], kinds)
        key = "" if kind == "space" else pages.key_tag_of(rec, hub.title(rec))   # a space is named, not keyed
        here = node["ref"] == current
        count = f'<span class="ot-n" title="{node["n"]} below">{node["n"]}</span>' if node["n"] else ""
        return (f'<{tag} class="ot-row{" on" if here else ""}"><span class="ot-chev" aria-hidden="true"></span>'
                f'<a class="ot-name ot-{kind}" href="{e(pages.record_href(node["ref"]))}"{pages._tree_tip(rec)}'
                f'{" aria-current=page" if here else ""}><svg class="ot-ico" viewBox="0 0 24 24" aria-hidden="true">'
                f'{ICON[kind]}</svg>{key}<span class="ot-title">{e(hub.title(rec))}</span></a>'
                f'{_lozenge(pages, rec, rt)}{_hold_mark(gov)}{count}</{tag}>')

    makers: dict[str, bool] = {}   # whether the member may make a record of a type, asked once

    def adds(node: dict) -> str:
        """What a person may make in this space, folder or page: the add links the navigator has (``?owned_by=<ref>``),
        so the new one lands here."""
        out = []
        for t in hub.outline_kinds(space_type):
            rt = hub.record_type(t)
            if not pages._owned_in(rt, node["rec"]):
                continue
            if t not in makers:
                makers[t] = pages._may_create(me, t)
            if makers[t]:
                out.append(f'<a class="btn subtle" href="/records/{e(t)}/new?{e(rt.owner["field"])}='
                           f'{e(urllib.parse.quote(node["ref"]))}" data-modal aria-label="New {e(pages._lower(rt.label))} in '
                           f'{e(hub.title(node["rec"]))}">+ New {e(pages._lower(rt.label))}</a>')
        return f'<li class="ot-add">{"".join(out)}</li>' if out else ""

    def draw(node: dict, above=None) -> str:
        kind = _kind(pages, spaces, node["rec"]["resourceType"], kinds)
        gov = governs(node, above) if held else None
        if not node["kids"] and kind not in ("space", "folder"):   # a page with nothing under it: no toggle
            return f'<li class="ot-node ot-leaf">{row(node, "div", gov)}</li>'
        inner = ("".join(draw(k, gov or above) for k in node["kids"]) or '<li class="ot-empty">Nothing here yet</li>') + adds(node)
        opened = " open" if node["ref"] in keep else ""
        return (f'<li class="ot-node ot-{kind}"><details data-id="{e(node["ref"])}"{opened}>'
                f'{row(node, "summary", gov)}<ul class="ot-list">{inner}</ul></details></li>')
    if not nodes:
        return f'<p class="muted">No {e(pages._lower(label))} yet.</p>'
    some = any(n["kids"] or _kind(pages, spaces, n["rec"]["resourceType"], kinds) in ("space", "folder") for n in nodes)
    bar = ('<div class="ot-bar"><span class="ot-sum">'
           f'{len(nodes)} {e(pages._lower(label if len(nodes) != 1 else (hub.record_type(space_type).label or label)))}'
           '</span><span class="ot-ctl">'
           '<button type="button" class="btn subtle" data-ot="expand">Expand all</button>'
           '<button type="button" class="btn subtle" data-ot="collapse">Collapse all</button></span></div>') if some else ""
    return (f'<div class="otree ot-still" data-tree="{e(space_type)}">{bar}'
            f'<ul class="ot-list ot-top" aria-label="{e(label)}">{"".join(draw(n) for n in nodes)}</ul></div>')

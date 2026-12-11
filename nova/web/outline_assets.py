"""The stylesheet and script of the outline (``outline.py``): the folded tree of spaces. Appended to the page's own
(``assets.py``). It uses the page's variables, so the light and dark themes and an organization's colours carry over."""

OUTLINE_CSS = r"""
/* ---- the folded tree: <div class="otree"> a bar, then nested <ul class="ot-list"> of <li class="ot-node">. The outline of spaces
   (outline.py) and the navigator column beside a record (records_pages.py navigator) are this one tree; the column only
   narrows it (.ot-nav) */
.otree{max-width:880px;border:1px solid var(--border);border-radius:var(--radius);background:var(--surface)}
.ot-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 12px;padding:6px 8px 6px 16px;
border-bottom:1px solid var(--border);background:var(--sunken);border-radius:var(--radius) var(--radius) 0 0}
.ot-sum{font-size:12px;line-height:16px;font-weight:600;color:var(--subtlest)}
.ot-ctl{display:flex;gap:2px}.ot-ctl .btn{height:28px;padding:0 8px;font-size:13px}
.otree ul.ot-list{list-style:none;margin:0;padding:0}
.otree .ot-top{padding:8px}
/* one indent per level (12px and the line), here and in the column: the line runs under the parent's chevron */
.otree .ot-node>details>ul.ot-list{position:relative;margin:0 0 0 8px;padding:0 0 0 4px;border-left:1px solid var(--line)}
.otree .ot-top>.ot-node+.ot-node{margin-top:2px}
.ot-node{position:relative}
.ot-row{display:flex;align-items:center;gap:4px;min-height:30px;box-sizing:border-box;padding:2px 4px 2px 0;
border-radius:var(--radius-md);color:var(--fg);cursor:default;list-style:none;position:relative}
summary.ot-row{cursor:pointer}summary.ot-row::-webkit-details-marker{display:none}
.ot-row:hover{background:var(--neutral)}
.ot-row:focus-within{box-shadow:inset 0 0 0 2px var(--focus);background:var(--neutral)}
.ot-row.on{background:var(--selected-bg);box-shadow:inset 2px 0 0 var(--selected-fg)}
.ot-row.on:focus-within{box-shadow:inset 0 0 0 2px var(--focus)}
.ot-row.on .ot-title{color:var(--selected-fg);font-weight:600}
.ot-chev{flex:none;width:16px;height:20px;position:relative;color:var(--subtlest)}
.ot-chev::before{content:"";position:absolute;left:4px;top:6px;width:6px;height:6px;box-sizing:border-box;
border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);
transition:transform .15s ease}
.ot-leaf .ot-chev::before{display:none}
details[open]>summary .ot-chev::before{transform:rotate(45deg);top:5px}
summary.ot-row:hover .ot-chev{color:var(--fg)}
.ot-name{display:flex;align-items:center;gap:5px;flex:0 1 auto;min-width:0;padding:3px 4px;border-radius:var(--radius-sm);
color:var(--fg);text-decoration:none;outline:none}
.ot-name:hover{text-decoration:none}.ot-name:hover .ot-title{text-decoration:underline;text-underline-offset:2px}
/* the key, smaller and muted (the same in both places; the column drops it when it is narrow, below); the title may take
   two lines before it is cut, its whole text in the tooltip */
.ot-name .key{flex:none;font-size:11px;line-height:16px;font-weight:500;color:var(--subtle)}
.ot-title{min-width:0;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;text-overflow:ellipsis;overflow-wrap:normal;word-break:normal;line-height:18px}
.ot-ico{flex:none;width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.ot-space .ot-ico{color:var(--brand)}.ot-folder .ot-ico{color:var(--warning-icon)}
.ot-page .ot-ico{color:var(--subtlest)}.ot-document .ot-ico{color:var(--discovery)}
.ot-node.ot-space>details>summary .ot-title{font-weight:600}
.ot-space>details>summary.ot-row{min-height:36px}
/* a state is a small coloured dot (its name is its tooltip and its accessible name); a package's "Locked" shows once, on it */
.ot-dot{flex:none;width:9px;height:9px;border-radius:50%;margin:0 4px;background:var(--loz-default-fg,var(--subtle))}
.ot-dot.inprogress,.ot-dot.prog{background:var(--loz-inprogress-fg)}.ot-dot.success,.ot-dot.done{background:var(--loz-success-fg)}
.ot-dot.removed,.ot-dot.bad{background:var(--loz-removed-fg)}.ot-dot.moved,.ot-dot.wait{background:var(--loz-moved-fg)}
.ot-dot.new{background:var(--loz-new-fg)}
.ot-row .ot-lock{flex:none;margin-left:4px}
.ot-n{flex:none;margin-left:auto;min-width:20px;padding:0 6px;box-sizing:border-box;border-radius:10px;background:var(--neutral);
color:var(--subtle);font-size:11px;line-height:18px;font-weight:600;text-align:center}
.ot-row .ot-dot+.ot-n,.ot-row .ot-name+.ot-n{margin-left:auto}
.ot-row:has(.ot-dot,.ot-lock) .ot-n{margin-left:8px}.ot-row .ot-name+.ot-dot{margin-right:auto}
.ot-empty{padding:6px 8px 6px 4px;color:var(--subtlest);font-size:13px;line-height:20px;font-style:italic}
/* the "+" of a row: one menu of what may be made in it, over the end of the row where its count is (the count steps aside) */
.otree .ot-add{position:absolute;top:0;right:4px;height:30px;display:flex;align-items:center;opacity:0}
.ot-space>.ot-add{height:36px}
.ot-plus{display:flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:var(--radius-sm);cursor:pointer;
color:var(--subtle);background:var(--surface);box-shadow:inset 0 0 0 1px var(--border);list-style:none;outline:none}
.ot-plus::-webkit-details-marker{display:none}
.ot-plus svg{width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
.ot-plus:hover{background:var(--neutral);color:var(--fg)}
.ot-plus:focus-visible{box-shadow:inset 0 0 0 2px var(--focus);color:var(--fg)}
.ot-node:has(>details>summary.ot-row:hover)>.ot-add,.ot-node:has(>details>summary.ot-row:focus-within)>.ot-add,
.ot-leaf:hover>.ot-add,.ot-leaf:focus-within>.ot-add,.ot-add:hover,.ot-add:focus-within,.ot-add[open]{opacity:1}
.ot-add[open]{z-index:5}
.ot-node:has(>.ot-add):has(>details>summary.ot-row:hover,>details>summary.ot-row:focus-within,>.ot-add:hover,>.ot-add:focus-within,>.ot-add[open])>details>summary .ot-n{visibility:hidden}
.otree .ot-menu{right:0;left:auto;width:max-content;min-width:0;max-width:260px;padding:4px;top:calc(100% - 2px)}
.otree .ot-menu li{list-style:none}
.otree .ot-menu a{display:block;padding:4px 8px;border-radius:var(--radius-sm);white-space:nowrap;color:var(--fg)}
.otree .ot-menu a:hover{background:var(--neutral);text-decoration:none}
@media (hover:none){.otree .ot-add{opacity:1}.otree .ot-row{padding-right:34px}}
@media (max-width:640px){
  .ot-bar{padding-left:12px}.otree .ot-top{padding:4px}
  .ot-name{padding:3px 2px}
}
/* ---- the column beside a record: the same tree, narrower (nova/web/records_pages.py navigator) */
.subnav:has(.otree){padding-top:0}
.otree.ot-nav{max-width:none;border:0;border-radius:0;background:transparent}
.ot-nav .ot-bar{position:sticky;top:0;z-index:4;padding:12px 0 6px 8px;border-bottom:0;border-radius:0;background:var(--header);justify-content:flex-start}
.ot-nav .ot-bar .ot-ctl .btn{padding:0 6px}
.ot-nav .ot-bar details.nav-new{margin-left:auto;flex:none}
.ot-nav .ot-bar details.nav-new>summary.btn{height:28px;padding:0 8px;font-size:13px;white-space:nowrap}
.subnav .nav-menu{right:0;left:auto;width:220px;min-width:0;padding:4px}
.subnav .nav-menu li{list-style:none}
.subnav .nav-menu a{white-space:nowrap}
.subnav .nav-menu .nav-head{padding:4px 8px 2px;font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.ot-nav .ot-top{padding:0}
.ot-nav .ot-top>.ot-node+.ot-node{margin-top:0}
.subnav .ot-nav a.ot-name{color:var(--fg);padding:3px 4px}
/* a column too narrow for a title and its key gives the room to the title (the tooltip keeps the key) */
.otree.ot-nav{container-type:inline-size}
@container (max-width:280px){.ot-nav .ot-name .key{display:none}}
.ot-still .ot-chev::before{transition:none}
@media (prefers-reduced-motion:reduce){.ot-chev::before{transition:none}}
"""

OUTLINE_JS = r"""
// The folded tree (outline.py; the outline of spaces and the column beside a record): what is open is kept in the browser for each tree, Expand all and Collapse all, and
// the arrow keys (Up and Down move, Right opens or goes in, Left closes or goes out, Home and End). The server draws it
// folded with <details> inside nested lists (native semantics, no tree roles: the focus moves between the links, which a tree role would not hold), so it also works without this; here the links alone take the Tab key (one stop, then the arrows).
(function () {
  function init(tree) {
    const key = "nova.tree:" + (NovaPfx.prefix || "") + ":" + (tree.dataset.tree || "");
    const nodes = () => Array.from(tree.querySelectorAll("details[data-id]"));
    let mute = false, saving = 0;
    const read = () => { try { return JSON.parse(localStorage.getItem(key) || "null"); } catch (_) { return null; } };
    const save = () => {
      clearTimeout(saving);
      saving = setTimeout(() => {
        try { localStorage.setItem(key, JSON.stringify(nodes().filter((d) => d.open).map((d) => d.dataset.id))); } catch (_) { /* private window */ }
      }, 50);
    };
    const was = read();
    if (was) { const set = new Set(was); nodes().forEach((d) => { if (!d.hasAttribute("open")) d.open = set.has(d.dataset.id); }); }
    tree.addEventListener("toggle", () => { if (!mute) save(); }, true);
    tree.querySelectorAll("[data-ot]").forEach((b) => b.addEventListener("click", () => {
      const all = b.dataset.ot === "expand";
      nodes().forEach((d) => { d.open = all; });
      save();
      fit();
    }));
    const links = () => Array.from(tree.querySelectorAll("a.ot-name"));
    const shown = (a) => {
      for (let d = a.closest("ul").closest("details[data-id]"); d; d = d.parentElement.closest("details[data-id]")) if (!d.open) return false;
      return true;
    };
    const detail = (a) => { const li = a.closest("li"); return li && li.firstElementChild && li.firstElementChild.tagName === "DETAILS" ? li.firstElementChild : null; };
    const parentLink = (a) => { const d = a.closest("ul").closest("details[data-id]"); return d ? d.querySelector("a.ot-name") : null; };
    let stop = tree.querySelector("a.ot-name[aria-current]") || tree.querySelector("a.ot-name");
    const plus = (a) => { const li = a && a.closest("li"); return li ? li.querySelector(":scope > .ot-add > summary") : null; };
    const mark = (a) => {   // the tab stop: the row's link, and after it that row's "+"
      const p = plus(stop); if (p) p.tabIndex = -1;
      if (stop) stop.tabIndex = -1; stop = a;
      if (a) a.tabIndex = 0;
      const q = plus(a); if (q) q.tabIndex = 0;
    };
    function fit() {   // the tab stop is on a link that can be seen
      links().forEach((a) => { a.tabIndex = -1; });
      tree.querySelectorAll("summary").forEach((s) => { s.tabIndex = -1; });
      if (stop && !shown(stop)) { let up = parentLink(stop); while (up && !shown(up)) up = parentLink(up); stop = up || links()[0]; }
      if (stop) { stop.tabIndex = 0; const q = plus(stop); if (q) q.tabIndex = 0; }
    }
    fit();
    const here = tree.querySelector("a.ot-name[aria-current]"), box = here && tree.closest(".subnav");
    if (box) {   // a column beside a record: the current record is in view, in the column only (never the page)
      const r = here.getBoundingClientRect(), b = box.getBoundingClientRect();
      if (r.top < b.top + 56 || r.bottom > b.bottom - 16) box.scrollTop += r.top - b.top - box.clientHeight / 3;
    }
    requestAnimationFrame(() => requestAnimationFrame(() => tree.classList.remove("ot-still")));   // what was restored does not animate
    tree.addEventListener("toggle", fit, true);   // open or shut is the <details>' own state: no tree roles to keep in step
    tree.addEventListener("focusin", (ev) => { if (ev.target.matches && ev.target.matches("a.ot-name")) mark(ev.target); });
    tree.addEventListener("keydown", (ev) => {
      const a = ev.target;
      if (!a.matches || !a.matches("a.ot-name") || ev.altKey || ev.ctrlKey || ev.metaKey) return;
      const vis = links().filter(shown), i = vis.indexOf(a), d = detail(a);
      let to = null;
      if (ev.key === "ArrowDown") to = vis[i + 1];
      else if (ev.key === "ArrowUp") to = vis[i - 1];
      else if (ev.key === "Home") to = vis[0];
      else if (ev.key === "End") to = vis[vis.length - 1];
      else if (ev.key === "ArrowRight" && d) { if (!d.open) d.open = true; else to = d.querySelector("ul a.ot-name"); }
      else if (ev.key === "ArrowLeft") { if (d && d.open) d.open = false; else to = parentLink(a); }
      else return;
      ev.preventDefault();
      if (to) to.focus();
    });
  }
  function menus() {   // the "+" of a row and the "+ New" of the column beside a record close on a choice, an outside click or Escape
    const open = () => Array.from(document.querySelectorAll("details.nav-new[open], details.ot-add[open]"));
    document.addEventListener("click", (ev) => { open().forEach((d) => { if (!d.contains(ev.target) || ev.target.closest("a")) d.open = false; }); });
    document.addEventListener("keydown", (ev) => {
      if (ev.key !== "Escape") return;
      open().forEach((d) => { d.open = false; const s = d.querySelector("summary"); if (s) s.focus(); });
    });
  }
  function start() { document.querySelectorAll(".otree").forEach(init); menus(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
"""

"""The stylesheet and script of the outline (``outline.py``): the folded tree of spaces. Appended to the page's own
(``assets.py``). It uses the page's variables, so the light and dark themes and an organization's colours carry over."""

OUTLINE_CSS = r"""
/* ---- the outline of spaces: <div class="otree"> a bar, then nested <ul class="ot-list"> of <li class="ot-node"> */
.otree{max-width:880px;border:1px solid var(--border);border-radius:var(--radius);background:var(--surface);overflow:hidden}
.ot-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 12px;padding:6px 8px 6px 16px;
border-bottom:1px solid var(--border);background:var(--sunken)}
.ot-sum{font-size:12px;line-height:16px;font-weight:600;color:var(--subtlest)}
.ot-ctl{display:flex;gap:2px}.ot-ctl .btn{height:28px;padding:0 8px;font-size:13px}
.otree ul.ot-list{list-style:none;margin:0;padding:0}
.otree .ot-top{padding:8px}
.otree .ot-node>details>ul.ot-list{position:relative;margin:0 0 0 15px;padding:0 0 0 8px;border-left:1px solid var(--line)}
.otree .ot-top>.ot-node+.ot-node{margin-top:2px}
.ot-row{display:flex;align-items:center;gap:4px;min-height:32px;box-sizing:border-box;padding:2px 8px 2px 0;
border-radius:var(--radius-md);color:var(--fg);cursor:default;list-style:none;position:relative}
summary.ot-row{cursor:pointer}summary.ot-row::-webkit-details-marker{display:none}
.ot-row:hover{background:var(--neutral)}
.ot-row:focus-within{box-shadow:inset 0 0 0 2px var(--focus);background:var(--neutral)}
.ot-row.on{background:var(--selected-bg);box-shadow:inset 2px 0 0 var(--selected-fg)}
.ot-row.on:focus-within{box-shadow:inset 0 0 0 2px var(--focus)}
.ot-row.on .ot-title{color:var(--selected-fg);font-weight:600}
.ot-chev{flex:none;width:20px;height:20px;position:relative;color:var(--subtlest)}
.ot-chev::before{content:"";position:absolute;left:6px;top:6px;width:6px;height:6px;box-sizing:border-box;
border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);
transition:transform .15s ease}
.ot-leaf .ot-chev::before{display:none}
details[open]>summary .ot-chev::before{transform:rotate(45deg);top:5px}
summary.ot-row:hover .ot-chev{color:var(--fg)}
.ot-name{display:flex;align-items:center;gap:6px;flex:0 1 auto;min-width:0;padding:4px 4px;border-radius:var(--radius-sm);
color:var(--fg);text-decoration:none;outline:none}
.ot-name:hover{text-decoration:none}.ot-name:hover .ot-title{text-decoration:underline;text-underline-offset:2px}
.ot-name .key{flex:none}
.ot-title{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ot-ico{flex:none;width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.ot-space .ot-ico{color:var(--brand)}.ot-folder .ot-ico{color:var(--warning-icon)}
.ot-page .ot-ico{color:var(--subtlest)}.ot-document .ot-ico{color:var(--discovery)}
.ot-node.ot-space>details>summary .ot-title{font-weight:600}
.ot-space>details>summary.ot-row{min-height:36px}
.ot-row .loz{flex:none;margin-left:4px}
.ot-n{flex:none;margin-left:auto;min-width:20px;padding:0 6px;box-sizing:border-box;border-radius:10px;background:var(--neutral);
color:var(--subtle);font-size:11px;line-height:18px;font-weight:600;text-align:center}
.ot-row .loz+.ot-n,.ot-row .ot-name+.ot-n{margin-left:auto}
.ot-row .ot-name+.loz{margin-left:4px}
.ot-row:has(.loz) .ot-n{margin-left:8px}.ot-row .ot-name+.loz{margin-right:auto}
.ot-empty{padding:6px 8px 6px 4px;color:var(--subtlest);font-size:13px;line-height:20px;font-style:italic}
.ot-add{display:flex;flex-wrap:wrap;gap:2px 4px;padding:2px 0 4px 20px}
.ot-add .btn{height:26px;padding:0 8px;font-size:13px;color:var(--subtle)}.ot-add .btn:hover{color:var(--fg)}
@media (max-width:640px){
  .ot-bar{padding-left:12px}.otree .ot-top{padding:4px}
  .otree .ot-node>details>ul.ot-list{margin-left:11px;padding-left:4px}
  .ot-row{padding-right:4px}.ot-name{padding:4px 2px}.ot-row .loz{display:none}
}
.ot-still .ot-chev::before{transition:none}
@media (prefers-reduced-motion:reduce){.ot-chev::before{transition:none}}
"""

OUTLINE_JS = r"""
// The outline of spaces (outline.py): what is open is kept in the browser for each tree, Expand all and Collapse all, and
// the arrow keys (Up and Down move, Right opens or goes in, Left closes or goes out, Home and End). The server draws it
// folded with <details>, so it also works without this; here the links alone take the Tab key (one stop, then the arrows).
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
      for (let d = a.closest("ul").closest("details"); d; d = d.parentElement.closest("details")) if (!d.open) return false;
      return true;
    };
    const detail = (a) => { const li = a.closest("li"); return li && li.firstElementChild && li.firstElementChild.tagName === "DETAILS" ? li.firstElementChild : null; };
    const parentLink = (a) => { const d = a.closest("ul").closest("details"); return d ? d.querySelector("a.ot-name") : null; };
    let stop = tree.querySelector("a.ot-name[aria-current]") || tree.querySelector("a.ot-name");
    const mark = (a) => { if (stop) stop.tabIndex = -1; stop = a; if (a) a.tabIndex = 0; };
    function fit() {   // the tab stop is on a link that can be seen
      links().forEach((a) => { a.tabIndex = -1; });
      tree.querySelectorAll("summary").forEach((s) => { s.tabIndex = -1; });
      if (stop && !shown(stop)) { let up = parentLink(stop); while (up && !shown(up)) up = parentLink(up); stop = up || links()[0]; }
      if (stop) stop.tabIndex = 0;
    }
    fit();
    requestAnimationFrame(() => requestAnimationFrame(() => tree.classList.remove("ot-still")));   // what was restored does not animate
    tree.addEventListener("toggle", fit, true);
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
  function start() { document.querySelectorAll(".otree").forEach(init); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
"""

"""Nova's pages under the app's prefix (``docs/plans/nova-in-tapas.md``, Phase 3D).

On powershift a Tapas app is served by path (``/u/<owner>/<app>/``). The gateway takes that prefix off each request and
names it in ``X-Forwarded-Prefix``, so Nova sees ``/board`` and the browser is at ``/u/<owner>/<app>/board``. A page
that links to ``/board`` would open Tapas's own web UI, and a fetch of ``/api/...`` would reach Tapas, not Nova. In
Tapas mode, with a prefix, Nova therefore:

- takes the prefix from the gateway's header whatever the peer's address (only the gateway reaches the pod, and the
  gateway drops a prefix the browser sends), as a plain path only, and ignores anything else;
- rewrites each HTML page on its way out: ``href``, ``src``, ``action`` and the like that start with one ``/``;
- puts a small script in each page's head that puts the prefix in front of the addresses the page builds later
  (fetches, address changes, links and forms made by script, live updates), and reloads the page when a fetch finds the
  session over;
- says which prefix it has seen, once in its log and to the self-check (``prefix_status``).

Redirects need nothing: the gateway puts the prefix on a stripped app's ``Location`` (``prefixLocation`` in Tapas's
``proxy/rootroute.go``), and not twice. Outside Tapas mode the header is ignored, and with none (subdomain mode) no
address is changed."""

from __future__ import annotations

import html
import json
import re
import sys
import threading

from ..integrations import tapas

HEADER = "x-forwarded-prefix"
PEER_HEADER = "x-nova-peer"  # the address the connection came from, set by the listener and never by the client

_SEGMENT = re.compile(r"[A-Za-z0-9._~-]+")


def plain_path(value) -> str:
    """``value`` when it is a plain path of one or more ``/segment`` of safe characters with no slash at the end, no
    ``.`` or ``..`` segment and no ``//``; else "". The gateway sends ``/u/<owner>/<app>``."""
    v = str(value or "").strip()
    if not v.startswith("/") or len(v) > 300:
        return ""
    parts = v[1:].split("/")
    if any(not _SEGMENT.fullmatch(p) or p in (".", "..") for p in parts):
        return ""
    return v


def is_loopback(peer: str) -> bool:
    """Whether ``peer`` (the address the listener saw the connection come from) is this machine."""
    import ipaddress
    try:
        return ipaddress.ip_address(str(peer or "").strip()).is_loopback
    except ValueError:
        return False


def taken(headers: dict) -> str:
    """The prefix this request was served under: the gateway's ``X-Forwarded-Prefix``, in Tapas mode only, and only a
    plain path. "" when there is none, it is not one, or Nova is not a Tapas app. Never asks whether the peer is a
    private address: on a cluster whose pods are in 100.64.0.0/10 that would lose every link. A request whose peer is
    this machine (the self-check) gets the prefix too, but does not count as the gateway's (``prefix_status``)."""
    if not tapas.enabled():
        return ""
    prefix = plain_path(headers.get(HEADER))
    _note(prefix, headers.get(PEER_HEADER, ""))
    return prefix


# ------------------------------------------------------------------------------------------ what was seen
_lock = threading.Lock()
_seen: list[str] = []  # the values the gateway has sent, first to last
_bare = False  # a request from the gateway came with no prefix (subdomain mode)


def _note(prefix: str, peer: str) -> None:
    global _bare
    if is_loopback(peer):
        return
    if not prefix:
        _bare = True
        return
    with _lock:
        if prefix in _seen:
            return
        _seen.append(prefix)
        expected = tapas.expected_prefix()
        if prefix == expected:
            line = f"nova prefix: {prefix} from the gateway, matches NOVA_PUBLIC_URL"
        else:
            line = (f"nova prefix: {prefix} from the gateway, differs from NOVA_PUBLIC_URL "
                    f"({expected or 'no path'})")
    print(line, file=sys.stderr, flush=True)


def prefix_status() -> dict:
    """What the gateway has sent so far, for the self-check: ``seen`` (a prefix has come), ``prefix`` (the first one),
    ``matches`` (every one seen equals the path of ``NOVA_PUBLIC_URL``; false until one is seen), ``expected`` (that
    path), ``others`` (any other values seen) and ``bare`` (a request came from the gateway with no prefix: subdomain
    mode, or a gateway that sent none)."""
    with _lock:
        seen = list(_seen)
    expected = tapas.expected_prefix()
    return {"seen": bool(seen), "prefix": seen[0] if seen else "", "matches": bool(seen) and all(
        s == expected for s in seen), "expected": expected, "others": seen[1:], "bare": _bare}


def forget() -> None:
    """Start the status over (tests)."""
    global _bare
    with _lock:
        _seen.clear()
    _bare = False


def absolute_base() -> str:
    """The app's address for links that leave the page (``NOVA_PUBLIC_URL`` without a slash at the end), in Tapas mode
    when it is set; "" otherwise, and then the address the request came by is used."""
    return tapas.public_url().rstrip("/") if tapas.enabled() else ""


# ------------------------------------------------------------------------------------------ the page's html
def _has(value: str, prefix: str) -> bool:
    return value == prefix or value[len(prefix):len(prefix) + 1] in ("/", "?", "#") and value.startswith(prefix)


def put(value: str, prefix: str) -> str:
    """``value`` with the prefix in front when it is a path of this app (one ``/`` at the start, not ``//host``, not
    the prefix already); anything else as it was."""
    if value[:1] != "/" or value[1:2] in ("/", "\\") or _has(value, prefix):
        return value
    return prefix + value


def take_off(value: str, prefix: str) -> str:
    """The reverse of ``put``."""
    return (value[len(prefix):] or "/") if prefix and _has(value, prefix) else value


_URL_ATTRS = frozenset(("href", "src", "action", "formaction", "poster", "srcset", "imagesrcset"))
_META_REFRESH = re.compile(r"""(\burl\s*=\s*['"]?)(/(?!/))""", re.I)
_CSS_URL = re.compile(r"""(\burl\(\s*['"]?)(/(?![/\\]))""", re.I)
_CSS_IMPORT = re.compile(r"""(@import\s+['"])(/(?![/\\]))""", re.I)

# The tokens of a start tag, as a browser reads them (the HTML tokenizer's states, not a guess over the tag's text): the
# name, then attributes, each a name (any run but a space, "/", ">" or "=", which may start with "=") and, after an
# "=", a value in double quotes, single quotes, or bare (up to a space or ">"). A quote ends only the value it began.
_SPACE = " \t\n\r\f"
_TAG_NAME = re.compile(r"<[A-Za-z][^ \t\n\r\f/>]*")
_SKIP = re.compile(r"[ \t\n\r\f/]*")
_ATTR_NAME = re.compile(r"[^ \t\n\r\f/>][^ \t\n\r\f/>=]*")
_EQUALS = re.compile(r"[ \t\n\r\f]*=[ \t\n\r\f]*")
_BARE = re.compile(r"[^ \t\n\r\f>]*")
_NEXT = re.compile(r"<!--|<[A-Za-z]")
_RAW_END = {"script": re.compile(r"</script(?=[ \t\n\r\f/>])", re.I), "style": re.compile(r"</style(?=[ \t\n\r\f/>])", re.I)}


def _scan(page: str, start: int):
    """The start tag at ``start`` (a ``<`` and a letter): ``(name, attributes, end)``, the attributes as
    ``(name, value_start, value_end, quote)`` in order (the value's bytes are ``page[value_start:value_end]``, without
    its quotes; a name with no value has an empty span and no quote), ``end`` the index after the ``>``. ``end`` is -1
    when the page ends inside the tag (a browser drops such a tag)."""
    n = len(page)
    i = _TAG_NAME.match(page, start).end()
    name = page[start + 1:i].lower()
    attrs = []
    while True:
        i = _SKIP.match(page, i).end()
        if i >= n:
            return name, attrs, -1
        if page[i] == ">":
            return name, attrs, i + 1
        m = _ATTR_NAME.match(page, i)
        key, i = m.group(0).lower(), m.end()
        m = _EQUALS.match(page, i)
        if not m:
            attrs.append((key, i, i, ""))
            continue
        i = m.end()
        if i >= n:
            return name, attrs, -1
        if page[i] in "\"'":
            close = page.find(page[i], i + 1)
            if close < 0:
                return name, attrs, -1
            attrs.append((key, i + 1, close, page[i]))
            i = close + 1
        else:
            j = _BARE.match(page, i).end()
            attrs.append((key, i, j, ""))
            i = j


def _srcset(value: str, prefix: str) -> str:
    return ", ".join(" ".join([put(bits[0], prefix), *bits[1:]]) for bits in
                     (c.split() for c in value.split(",") if c.strip()))


def _edited(raw: str, change) -> str | None:
    """``raw`` (an attribute's value as written) read as text, changed by ``change``, and written back escaped; None when
    nothing changed, so the bytes stay as they were."""
    value = html.unescape(raw)
    done = change(value)
    return None if done == value else html.escape(done, quote=True)


def _tag(page: str, start: int, end: int, name: str, attrs: list, prefix: str) -> str:
    """The tag ``page[start:end]`` with the prefix put in the values of its address attributes (``href``, ``src``, ...),
    of a refresh meta's ``content`` and of ``style``, and nowhere else: every other byte is as it was. What an
    attribute's value says is never read as another attribute, so text in a ``title`` or ``value`` that looks like
    ``href=/x`` is only text."""
    refresh = name == "meta" and any(
        k == "http-equiv" and html.unescape(page[s:e]).strip().lower() == "refresh" for k, s, e, _ in attrs)
    out, at = [], start
    for key, s, e, quote in attrs:
        if key in _URL_ATTRS:
            put_in = _srcset if key.endswith("srcset") else put
            done = _edited(page[s:e], lambda v: put_in(v, prefix))
        elif key == "content" and refresh:
            done = _edited(page[s:e], lambda v: _META_REFRESH.sub(lambda m: m.group(1) + prefix + m.group(2), v))
        elif key == "style":
            done = _edited(page[s:e], lambda v: _CSS_URL.sub(lambda m: m.group(1) + prefix + m.group(2), v))
        else:
            continue
        if done is not None:
            out.append(page[at:s])
            out.append(done if quote else f'"{done}"')  # a bare value gets double quotes (it may now hold a "?")
            at = e
    out.append(page[at:end])
    return "".join(out)


def css(text: str, prefix: str) -> str:
    """A stylesheet with the prefix on its ``url(/…)`` and ``@import "/…"``."""
    return _CSS_IMPORT.sub(lambda m: m.group(1) + prefix + m.group(2),
                           _CSS_URL.sub(lambda m: m.group(1) + prefix + m.group(2), text))


def rewrite(page: str, prefix: str) -> str:
    """An HTML page (or a piece of one) with the prefix in front of every address of this app that its tags write.
    The page is read the way a browser reads it: a tag's attributes one by one, so only the value of an address
    attribute is changed (never text inside another attribute's value). Text inside a script is left as it is (the page
    script covers what scripts build), and a style's text gets its ``url(/…)``. An address with a scheme or ``//host``,
    or one that has the prefix, is not touched."""
    if "/" not in page and "&" not in page:  # (a "/" can be written as an entity)
        return page
    out, pos, n = [], 0, len(page)
    while True:
        m = _NEXT.search(page, pos)
        if not m:
            out.append(page[pos:])
            break
        i = m.start()
        if page.startswith("<!--", i):  # a comment runs to "-->" (or to the page's end)
            close = page.find("-->", i + 2)
            stop = n if close < 0 else close + 3
            out.append(page[pos:stop])
            pos = stop
            continue
        name, attrs, end = _scan(page, i)
        if end < 0:
            out.append(page[pos:])
            break
        out.append(page[pos:i])
        out.append(_tag(page, i, end, name, attrs, prefix))
        pos = end
        if name in _RAW_END:  # its text is never read as tags
            close = _RAW_END[name].search(page, pos)
            stop = close.start() if close else n
            text = page[pos:stop]
            out.append(css(text, prefix) if name == "style" else text)
            pos = stop
    return "".join(out)


# ------------------------------------------------------------------------------------------ the page script
# Kept in a plain string so a test can run it in node against stubs. ``@PREFIX@`` is the prefix as a JSON string.
PAGE_SCRIPT = r"""(function () {
  "use strict";
  var P = @PREFIX@;
  if (window.NovaPrefix) return;
  function has(u) { return u === P || (u.indexOf(P) === 0 && "/?#".indexOf(u.charAt(P.length)) >= 0); }
  // a path of this app (one "/" at the start) with the prefix in front; anything else (a scheme, //host, a relative
  // address, an address that has the prefix) as it was
  function url(u) {
    if (typeof u !== "string" || !P || u.charAt(0) !== "/" || u.charAt(1) === "/" || u.charAt(1) === "\\") return u;
    return has(u) ? u : P + u;
  }
  function strip(u) { return typeof u === "string" && P && has(u) ? (u.slice(P.length) || "/") : u; }
  function path() { return strip(location.pathname); }
  function here() { return path() + location.search; }
  function go(u) { location.assign(url(String(u))); }
  var Nova = { prefix: P, url: url, strip: strip, path: path, here: here, go: go };
  window.NovaPrefix = Nova;

  // the session is over (Tapas's gateway answers 401, or sends the fetch to its sign-in page): load the page again,
  // which takes the person there. Once in ten seconds at most, so a page that stays refused is not reloaded for ever.
  function inApp(u) {
    try {
      var a = new URL(u, location.href);
      return a.origin === location.origin && (!P || has(a.pathname));
    } catch (_) { return true; }
  }
  function expired(r) {
    try {
      if (r.status === 401 || r.type === "opaqueredirect" || (r.redirected && !inApp(r.url))) {
        var at = Number(sessionStorage.getItem("nova-expired") || 0), now = Date.now();
        if (now - at > 10000) { sessionStorage.setItem("nova-expired", String(now)); location.reload(); }
      }
    } catch (_) { /* no storage: leave the answer to the caller */ }
    return r;
  }

  if (window.fetch) {
    var _fetch = window.fetch;
    window.fetch = function (input, init) {
      return _fetch.call(this, typeof input === "string" ? url(input) : input, init).then(expired);
    };
  }
  if (window.XMLHttpRequest) {
    var _open = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, u) {
      var rest = Array.prototype.slice.call(arguments, 2);
      return _open.apply(this, [method, url(u)].concat(rest));
    };
  }
  ["EventSource", "WebSocket"].forEach(function (name) {
    if (!window[name] || !window.Proxy) return;
    window[name] = new Proxy(window[name], {
      construct: function (target, args) {
        args = args.slice(); args[0] = url(args[0]);
        return Reflect.construct(target, args);
      }
    });
  });
  if (window.history) {
    ["pushState", "replaceState"].forEach(function (name) {
      var _h = history[name];
      history[name] = function (state, title, u) {
        return _h.call(this, state, title, u == null ? u : url(String(u)));
      };
    });
  }
  if (navigator.sendBeacon) {
    var _beacon = navigator.sendBeacon;
    navigator.sendBeacon = function (u, data) { return _beacon.call(this, url(u), data); };
  }
  if (window.open) {
    var _win = window.open;
    window.open = function (u) {
      return _win.apply(this, [url(u)].concat(Array.prototype.slice.call(arguments, 1)));
    };
  }

  // links, forms, scripts and images that script makes: the property and setAttribute, at once
  var ATTRS = { href: 1, src: 1, action: 1, formaction: 1, poster: 1 };
  var _set = Element.prototype.setAttribute;
  Element.prototype.setAttribute = function (name, value) {
    if (typeof value === "string" && ATTRS[String(name).toLowerCase()] === 1) value = url(value);
    return _set.call(this, name, value);
  };
  [["HTMLAnchorElement", "href"], ["HTMLAreaElement", "href"], ["HTMLLinkElement", "href"],
   ["HTMLScriptElement", "src"], ["HTMLImageElement", "src"], ["HTMLIFrameElement", "src"],
   ["HTMLSourceElement", "src"], ["HTMLMediaElement", "src"], ["HTMLEmbedElement", "src"],
   ["HTMLFormElement", "action"], ["HTMLButtonElement", "formAction"], ["HTMLInputElement", "formAction"],
   ["HTMLInputElement", "src"], ["HTMLVideoElement", "poster"]].forEach(function (pair) {
    var proto = window[pair[0]] && window[pair[0]].prototype;
    var d = proto && Object.getOwnPropertyDescriptor(proto, pair[1]);
    if (!d || !d.set) return;
    Object.defineProperty(proto, pair[1], { configurable: true, enumerable: d.enumerable, get: d.get,
      set: function (v) { d.set.call(this, typeof v === "string" ? url(v) : v); } });
  });
  function fixOne(node, name) {
    var v = node.getAttribute && node.getAttribute(name);
    if (v) { var n = url(v); if (n !== v) _set.call(node, name, n); }
  }
  function fix(node) { for (var name in ATTRS) fixOne(node, name); }
  // a form sent by script: its action, as the browser sends it
  if (window.HTMLFormElement) {
    var _submit = HTMLFormElement.prototype.submit;
    HTMLFormElement.prototype.submit = function () { fixOne(this, "action"); return _submit.apply(this, arguments); };
  }
  document.addEventListener("submit", function (ev) {
    fixOne(ev.target, "action");
    if (ev.submitter) fixOne(ev.submitter, "formaction");
  }, true);
  // html put into the page by script (innerHTML, insertAdjacentHTML, a fetched fragment, a template)
  var SEL = "[href],[src],[action],[formaction],[poster]";
  if (P && window.MutationObserver) {
    new MutationObserver(function (records) {
      records.forEach(function (r) {
        if (r.type === "attributes") { fix(r.target); return; }
        r.addedNodes.forEach(function (n) {
          if (n.nodeType !== 1) return;
          fix(n);
          if (n.querySelectorAll) n.querySelectorAll(SEL).forEach(fix);
        });
      });
    }).observe(document, { childList: true, subtree: true, attributes: true,
                           attributeFilter: ["href", "src", "action", "formaction", "poster"] });
  }
})();
"""

# What app.js uses when the page has no script above (not a Tapas app, or a page that was not rewritten): the same
# calls, doing nothing to an address. Put first in app.js.
JS_SHIM = """var NovaPfx = window.NovaPrefix || {prefix: "", url: function (u) { return u; },
  strip: function (u) { return u; }, path: function () { return location.pathname; },
  here: function () { return location.pathname + location.search; },
  go: function (u) { location.href = u; }};
"""


def script_body(prefix: str) -> str:
    """The page script's text for ``prefix``. The prefix is a plain path (``plain_path``) and is written as a JSON string
    with ``<`` escaped, so it cannot end the script."""
    quoted = json.dumps(prefix).replace("<", "\\u003c").replace("&", "\\u0026")
    return PAGE_SCRIPT.replace("@PREFIX@", quoted)


def script_tag(prefix: str) -> str:
    """The page script for ``prefix`` ("" in subdomain mode: it still sees an ended session)."""
    return "<script>" + script_body(prefix) + "</script>"


def script_source(prefix: str) -> str:
    """The CSP source (``'sha256-...'``) that lets a page with a ``script-src 'self'`` policy run ``script_tag``."""
    import base64
    import hashlib
    return "'sha256-" + base64.b64encode(hashlib.sha256(script_body(prefix).encode()).digest()).decode() + "'"


def into_page(page: str, prefix: str) -> str:
    """A page of Nova's that sends its own Content-Security-Policy (``on_the_way_out`` leaves those alone) made as the
    others are: its addresses prefixed, and the page script in its head (the policy must allow ``script_source``)."""
    if prefix:
        page = rewrite(page, prefix)
    head = _HEAD.search(page)
    return page[:head.end()] + script_tag(prefix) + page[head.end():] if head else page


_HEAD = re.compile(r"<head\b[^>]*>", re.I)


def on_the_way_out(prefix: str, status: int, headers: dict, payload: bytes) -> tuple[int, dict, bytes]:
    """A response of a Tapas app: an HTML page with the page script in its head (a page, not a piece of one) and, with a
    prefix, its addresses made. A stylesheet gets its ``url(/…)``. A response with a ``Content-Security-Policy`` is a
    file or an export, not one of Nova's pages, and is left alone."""
    kind = next((str(v) for k, v in headers.items() if k.lower() == "content-type"), "").split(";")[0].strip().lower()
    if kind not in ("text/html", "text/css") or any(k.lower() == "content-security-policy" for k in headers):
        return status, headers, payload
    try:
        text = payload.decode()
    except UnicodeDecodeError:
        return status, headers, payload
    if kind == "text/css":
        return status, headers, (css(text, prefix).encode() if prefix else payload)
    if prefix:
        text = rewrite(text, prefix)
    head = _HEAD.search(text)
    if head:
        text = text[:head.end()] + script_tag(prefix) + text[head.end():]
    return status, headers, text.encode()

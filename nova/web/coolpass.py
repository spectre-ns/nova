"""Collabora's pages, assets and websocket passed through Nova under the app's own address (TRIAL, branch tapas-cool).

When Collabora (coolwsd) runs beside Nova in its pod, on 127.0.0.1 only (``NOVA_COLLABORA_LOCAL``, ``host:port``), the
browser reaches it through Nova at ``<prefix>/cool/...``: the gateway takes ``<prefix>`` off, Nova sees ``/cool/...``
and hands the connection to coolwsd at ``<prefix>/cool/...``, because coolwsd's ``net.service_root`` is
``<prefix>/cool`` (it writes that path into every page, asset and websocket address it gives the browser).

The connection is piped both ways as bytes, so a websocket (``Upgrade``) works as any other request. Nothing of Nova's
own is sent on: no cookie, no ``Authorization``, no ``X-Tapas-*`` header. Collabora's REST endpoints (conversion, the
admin console, metrics, the WOPI access check) are not passed: those are for Nova on 127.0.0.1 only, and coolwsd would
take any request from Nova's address as local.

The one change made to Collabora's answers: ``Referrer-Policy: no-referrer`` becomes ``same-origin``. In path mode the
gateway lets a frame or a subresource of an app through only when its ``Referer`` is a page of that app.
"""

from __future__ import annotations

import os
import re
import socket
import threading

from . import prefix as prefixmod
from ..integrations import tapas

ROOT = "/cool"
_HOP = {"connection", "keep-alive", "proxy-connection", "te", "trailer", "upgrade", "transfer-encoding",
        "cookie", "authorization", "host", "content-length"}
_DROP_PREFIXES = ("x-tapas-", "x-javo-", "x-nova-")
# coolwsd's REST and admin endpoints, under <service_root>/cool/...: never from the browser
_REFUSED = re.compile(r"^/cool/cool/(convert-to|extract-|transform-|render-search-result|adminws|getMetrics|"
                      r"get-thumbnail|compare)|^/cool/hosting/(wopiAccessCheck|discovery)|^/cool/browser/dist/admin")


def upstream() -> tuple[str, int] | None:
    v = os.environ.get("NOVA_COLLABORA_LOCAL", "").strip()
    if not v:
        return None
    host, _, port = v.rpartition(":")
    return (host or "127.0.0.1", int(port))


def service_root() -> str:
    """coolwsd's ``net.service_root``: the app's prefix (the path of NOVA_PUBLIC_URL) and ``/cool``."""
    return tapas.expected_prefix() + ROOT


def wants(path: str) -> bool:
    return upstream() is not None and (path == ROOT or path.startswith(ROOT + "/"))


def _refuse(handler, code: int) -> None:
    handler.send_response(code)
    handler.send_header("Content-Length", "0")
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.close_connection = True


def _pump(src, dst, first: bytes = b"") -> None:
    try:
        if first:
            dst.sendall(first)
        while True:
            chunk = src.recv(65536) if hasattr(src, "recv") else src.read1(65536)
            if not chunk:
                break
            dst.sendall(chunk)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def _fix_head(head: bytes) -> bytes:
    lines = head.split(b"\r\n")
    out = [lines[0]]
    for ln in lines[1:]:
        if ln.lower().startswith(b"referrer-policy:"):
            out.append(b"Referrer-Policy: same-origin")
        else:
            out.append(ln)
    return b"\r\n".join(out)


def pass_through(handler) -> None:
    """Answer this request (headers read, body not) by passing it to coolwsd. ``handler`` is Nova's
    BaseHTTPRequestHandler; it is closed afterwards."""
    path = handler.path
    raw_path = path.split("?", 1)[0]
    if _REFUSED.search(raw_path) or ".." in raw_path:
        return _refuse(handler, 404)
    headers = handler.headers
    want_ws = "websocket" in (headers.get("Upgrade") or "").lower()
    prefix = prefixmod.plain_path(headers.get(prefixmod.HEADER)) if tapas.enabled() else ""
    expected = tapas.expected_prefix()
    if prefix and expected and prefix != expected:
        return _refuse(handler, 421)  # coolwsd's service root is the prefix it was started with
    try:
        up = socket.create_connection(upstream(), timeout=10)
    except OSError:
        return _refuse(handler, 502)
    up.settimeout(None)
    host = headers.get("X-Forwarded-Host") or headers.get("Host") or ""
    lines = [f"{handler.command} {expected}{path} HTTP/1.1", f"Host: {host}"]
    for k, v in headers.items():
        lk = k.lower()
        if lk in _HOP or lk.startswith(_DROP_PREFIXES):
            continue
        lines.append(f"{k}: {v}")
    if want_ws:
        lines += ["Connection: Upgrade", f"Upgrade: {headers.get('Upgrade')}"]
    else:
        lines.append("Connection: close")
    n = 0
    try:
        n = int(headers.get("Content-Length") or 0)
    except ValueError:
        return _refuse(handler, 400)
    chunked = "chunked" in (headers.get("Transfer-Encoding") or "").lower()
    if chunked:
        lines.append("Transfer-Encoding: chunked")
    elif n:
        lines.append(f"Content-Length: {n}")
    client = handler.connection
    client.settimeout(None)
    try:
        up.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
        if n and not chunked:
            left = n
            while left:
                chunk = handler.rfile.read(min(left, 65536))
                if not chunk:
                    break
                up.sendall(chunk)
                left -= len(chunk)
        # the answer's head, with the one header changed, then the rest as it comes
        buf = b""
        while b"\r\n\r\n" not in buf and len(buf) < 65536:
            got = up.recv(65536)
            if not got:
                break
            buf += got
        head, sep, rest = buf.partition(b"\r\n\r\n")
        client.sendall(_fix_head(head) + sep + rest if sep else buf)
        if want_ws or chunked:  # both ways: the browser's frames (or a chunked body) to coolwsd
            t = threading.Thread(target=_pump, args=(handler.rfile, up), daemon=True)
            t.start()
        _pump(up, client)
    except OSError:
        pass
    finally:
        try:
            up.close()
        except OSError:
            pass
        handler.close_connection = True

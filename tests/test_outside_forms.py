"""nova/outside.py ``Service.submit_form``: a public service may submit the search form of a page it declared (``forms=``),
as a browser does: GET the page, keep the form's hidden inputs, add the caller's fields and button, POST them to the
form's own address. The site here is an invented "public grants register" on 127.0.0.1 (ephemeral port), reached only
through the test hooks (``mcp_client._allow_for_tests``). Its search page has a Download button whose answer is a CSV,
and which answers only when the hidden inputs and the session cookie of the page come back."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest

from nova import internet, mcp_client, outside

BUILD = "form-build-7f3a91"
SESSION = "sess=c00kie-9d41"
CSV = b"id,title\n17,Solar roofs\n18,Wind tunnels\n"


def _page(action, *, hidden=True, extra="", method="post"):
    inputs = (f'<input type="hidden" name="form_build_id" value="{BUILD}">'
              '<input type="hidden" name="form_id" value="register_search_form">') if hidden else ""
    return (f'<html><body><form action="{action}" method="{method}">{inputs}{extra}'
            '<input type="text" name="q"><input type="submit" name="op" value="Download"></form></body></html>').encode()


class Register:
    """The invented site. ``hits`` keeps every request it was sent."""

    def __init__(self):
        self.hits = []
        site = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def reply(self, status, body=b"", ctype="text/html; charset=utf-8", extra=(), length=True):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                if length:
                    self.send_header("Content-Length", str(len(body)))
                else:  # a body of no stated length: the cap is found only by reading
                    self.send_header("Connection", "close")
                    self.close_connection = True
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                site.hits.append({"method": "GET", "path": self.path, "headers": dict(self.headers), "body": b""})
                pages = {
                    "/search": _page("/search"),
                    "/relative": _page(""),
                    "/other-host": _page("https://elsewhere.example.org/search"),
                    "/plain-http": _page("http://elsewhere.example.org/search"),
                    "/password": _page("/search", extra='<input type="password" name="pw">'),
                    "/upload": _page("/search", extra='<input type="file" name="doc">'),
                    "/undeclared": _page("/undeclared"),
                    "/strays": _page("/elsewhere"),
                    "/get-form": _page("/search", method="get"),
                    "/two": b'<form action="/other"><input type="hidden" name="x" value="1"></form>' + _page("/two"),
                    "/none": b"<html><body>no form here</body></html>",
                    "/big": _page("/big"),
                    "/streamed": _page("/streamed"),
                    "/gone": _page("/gone"),
                    "/moved": _page("/moved"),
                }
                path = self.path.split("?")[0]
                if path == "/redirect":
                    return self.reply(302, extra=[("Location", "/search")])
                if path in pages:
                    cookies = [("Set-Cookie", f"{SESSION}; Path=/; HttpOnly"), ("Set-Cookie", "empty=; Max-Age=0")]
                    return self.reply(200, pages[path], extra=cookies)
                self.reply(404, b"nothing")

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                site.hits.append({"method": "POST", "path": self.path, "headers": dict(self.headers), "body": raw})
                got = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
                path = self.path.split("?")[0]
                if path == "/big":
                    return self.reply(200, b"x" * 5000, ctype="text/csv")
                if path == "/streamed":
                    return self.reply(200, b"y" * 5000, ctype="text/csv", length=False)
                if path == "/gone":
                    return self.reply(410, json.dumps({"message": "this register is closed"}).encode(),
                                      ctype="application/json")
                if path == "/moved":
                    return self.reply(303, extra=[("Location", "/file.csv")])
                if (path in ("/search", "/relative") and got.get("form_build_id") == BUILD
                        and got.get("form_id") == "register_search_form" and got.get("op") == "Download"
                        and SESSION in self.headers.get("Cookie", "")):
                    body = CSV + (f"q,{got['q']}\n".encode() if "q" in got else b"")
                    return self.reply(200, body, ctype="text/csv; charset=utf-8",
                                      extra=[("Set-Cookie", "after=1"), ("Content-Disposition", "attachment")])
                self.reply(400, b"the form did not come back whole")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.netloc = f"127.0.0.1:{self.srv.server_address[1]}"
        self.url = f"http://{self.netloc}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def site():
    s = Register()
    with mcp_client._allow_for_tests(s.netloc):
        yield s
    s.close()


FORMS = ("/search", "/relative", "/other-host", "/plain-http", "/password", "/upload", "/strays", "/get-form", "/two",
         "/none", "/big", "/streamed", "/gone", "/moved", "/redirect")


def register(site, **more):
    return outside.Service(site.url, public=True, forms=more.pop("forms", FORMS), **more)


def posts(site):
    return [h for h in site.hits if h["method"] == "POST"]


# ------------------------------------------------------------------------------------------------ the download
def test_the_download_sends_back_the_hidden_inputs_the_fields_the_button_and_the_cookie(site):
    status, headers, raw = register(site).submit_form("/search", fields={"q": "solar & wind"}, button=("op", "Download"))
    assert status == 200 and raw == CSV + b"q,solar & wind\n" and headers["content-type"].startswith("text/csv")
    get, post = site.hits
    assert get["method"] == "GET" and get["path"] == "/search" and "Authorization" not in get["headers"]
    assert "Cookie" not in get["headers"]  # the page was asked for with none
    assert post["method"] == "POST" and post["path"] == "/search"
    assert post["headers"]["Content-Type"] == "application/x-www-form-urlencoded"
    assert post["headers"]["Cookie"] == SESSION  # what the page set, and not the cookie that said "gone" (empty=)
    assert "Authorization" not in post["headers"]
    sent = parse_qs(post["body"].decode())
    assert sent == {"form_build_id": [BUILD], "form_id": ["register_search_form"], "q": ["solar & wind"],
                    "op": ["Download"]}
    assert "set-cookie" not in headers  # a cookie of the answer is not handed back


def test_a_field_with_a_hidden_inputs_name_replaces_it_and_an_empty_action_is_the_page_itself(site):
    s = register(site)
    with pytest.raises(outside.Refused):  # the site wants its own build id back: ours is not it
        s.submit_form("/relative", fields={"form_build_id": "mine"}, button=("op", "Download"))
    [post] = posts(site)
    assert post["path"] == "/relative" and parse_qs(post["body"].decode())["form_build_id"] == ["mine"]


def test_the_only_form_is_used_even_when_it_posts_elsewhere_but_the_address_must_be_declared(site):
    s = register(site, forms=("/strays", "/elsewhere"))
    with pytest.raises(outside.Refused):  # allowed to go: /elsewhere is declared, and the site says 404/400 itself
        s.submit_form("/strays", button=("op", "Download"))
    assert [h["path"] for h in site.hits] == ["/strays", "/elsewhere"]


def test_the_page_may_be_declared_with_or_without_its_leading_slash(site):
    s = outside.Service(site.url, public=True, forms=("search",))
    assert s.submit_form("search", button=("op", "Download"))[0] == 200


# ------------------------------------------------------------------------------------------------ the refusals
def test_a_form_that_posts_to_another_host_is_refused_and_nothing_is_posted(site):
    with pytest.raises(outside.Blocked, match="another host"):
        outside.Service(site.url, public=True, forms=("/other-host",)).submit_form("/other-host")
    assert posts(site) == []


def test_a_form_that_posts_to_a_plain_http_address_is_refused_and_nothing_is_posted(site):
    with pytest.raises(outside.Blocked, match="not https"):
        outside.Service(site.url, public=True, forms=("/plain-http",)).submit_form("/plain-http")
    assert posts(site) == []


@pytest.mark.parametrize("page,kind", [("/password", "password"), ("/upload", "file")])
def test_a_form_with_a_password_or_a_file_input_is_refused_and_nothing_is_posted(site, page, kind):
    with pytest.raises(outside.Blocked, match=f"{kind} input"):
        register(site).submit_form(page, fields={"q": "x"})
    assert posts(site) == []


def test_a_page_the_service_did_not_declare_is_refused_before_anything_is_sent(site):
    with pytest.raises(outside.Blocked, match="not one whose form the service declared"):
        register(site).submit_form("/undeclared")
    with pytest.raises(outside.Blocked, match="not one whose form the service declared"):
        outside.Service(site.url, public=True).submit_form("/search")  # a public service with no forms at all
    assert site.hits == []


def test_a_form_that_posts_to_an_address_that_is_not_a_declared_forms_own_is_refused(site):
    with pytest.raises(outside.Blocked, match="not a declared form's own"):
        outside.Service(site.url, public=True, forms=("/strays",)).submit_form("/strays")
    assert [h["method"] for h in site.hits] == ["GET"]


def test_a_form_that_does_not_post_and_a_page_with_no_form_or_two_ambiguous_ones_are_refused(site):
    s = register(site)
    with pytest.raises(outside.Blocked, match="does not post"):
        s.submit_form("/get-form")
    with pytest.raises(outside.Blocked, match="no form"):
        s.submit_form("/none")
    with pytest.raises(outside.Refused):  # two forms, exactly one posts to the page: that one is used (the site has no /two)
        s.submit_form("/two", button=("op", "Download"))
    assert [h["path"] for h in posts(site)] == ["/two"]
    assert sorted(parse_qs(posts(site)[0]["body"].decode())) == ["form_build_id", "form_id", "op"]


def test_an_answer_over_the_cap_is_refused_in_words(site):
    with pytest.raises(outside.Failed, match="larger than the 1,000 bytes allowed"):
        register(site).submit_form("/big", max_bytes=1000)
    assert len(register(site).submit_form("/big")[2]) == 5000
    with pytest.raises(outside.Failed, match="larger than the 1,000 bytes allowed"):  # no length stated: read, then cut
        register(site).submit_form("/streamed", max_bytes=1000)
    assert len(register(site).submit_form("/streamed")[2]) == 5000
    with pytest.raises(outside.Failed, match="at most"):
        register(site).submit_form("/big", max_bytes=outside.FORM_CEILING + 1)


def test_a_redirect_is_never_followed_and_a_refusal_is_the_services_own_words(site):
    s = register(site)
    with pytest.raises(outside.Failed, match="redirect"):
        s.submit_form("/redirect")
    with pytest.raises(outside.Failed, match="redirect"):
        s.submit_form("/moved")
    with pytest.raises(outside.Refused, match="this register is closed") as e:
        s.submit_form("/gone")
    assert e.value.status == 410
    assert [h["path"] for h in site.hits] == ["/redirect", "/moved", "/moved", "/gone", "/gone"]


def test_only_a_public_service_declares_forms_and_post_is_still_refused(site):
    with pytest.raises(outside.Blocked, match="only a public service"):
        outside.Service(site.url, read_env="X_READ", forms=("/search",))
    s = register(site)
    with pytest.raises(outside.Blocked, match="read only"):
        s.post("/search", {"q": "x"})
    with pytest.raises(outside.Blocked, match="read only"):
        s.post("/search", {"op": "Download"}, only="/search")
    assert site.hits == []
    with pytest.raises(outside.Blocked):
        outside.Service(site.url, public=True, forms=("/a/../b",))
    with pytest.raises(outside.Blocked, match="only a public service may submit"):
        outside.Service(site.url, read_env="X_READ").submit_form("/search")


def test_the_form_is_reached_only_through_the_address_rules(site):
    """Without the test hook the register's address is refused, as for every outside call."""
    s = register(site)
    internet._TEST_REACHABLE, saved = frozenset(), internet._TEST_REACHABLE
    try:
        with pytest.raises(outside.Blocked):
            s.submit_form("/search")
    finally:
        internet._TEST_REACHABLE = saved
    assert site.hits == []


# ------------------------------------------------------------------------------------------------ the track
def _calls(hub):
    return list(hub.db.events.find({"action": "outside.called"}, sort="seq"))


def test_the_track_holds_the_method_and_path_and_never_the_values_the_hidden_inputs_or_the_cookie(hub, site):
    cli = hub.outside("register", base=site.url, public=True, forms=("/search", "/password"))
    status, _, raw = cli.submit_form("/search", fields={"q": "PRIVATE-SEARCH-WORDS"}, button=("op", "Download"))
    assert status == 200 and raw.startswith(b"id,title")
    with pytest.raises(outside.Blocked):
        cli.submit_form("/password", fields={"q": "PRIVATE-SEARCH-WORDS"})
    good, bad = _calls(hub)
    assert good["data"] == {"service": "register", "method": "POST", "path": "/search", "status": 200, "actor": "hub"}
    assert bad["data"]["path"] == "/password" and bad["data"]["error"] == "Blocked" and bad["data"]["status"] is None
    dump = json.dumps(list(hub.db.events.find({})), default=str)
    for secret in ("PRIVATE-SEARCH-WORDS", BUILD, "c00kie", "register_search_form"):
        assert secret not in dump
    with pytest.raises(outside.Blocked):  # post() on the client of a public service stays refused, and is tracked
        cli.post("/search", {"op": "Download"})
    assert len(posts(site)) == 1


def test_a_public_client_with_no_forms_declared_cannot_submit_one(hub, site):
    cli = hub.outside("register", base=site.url, public=True)
    with pytest.raises(outside.Blocked, match="declared"):
        cli.submit_form("/search")
    assert site.hits == []

#!/usr/bin/env python3
"""Walk one of Nova's apps on the local Tapas twin as a person, through the gateway (docs/plans/nova-in-tapas.md Phase
8A, by hand): signs in through Keycloak as a test user the way scripts/tapas_local.py does for `nova-service`, and checks
what a browser would meet. Standard library only. Prints outcomes only: never a password, token, cookie or secret.

    scripts/tapas_walk.py [nova-staging|nova] [--user alice] [--no-carol] [--pick <member id>]

As the tester (default alice, with whom the app is shared):
  - the app's page opens under /u/<owner>/<app>/ and shows the picker with the demo's people and no agents;
  - picking a person reaches the board;
  - every href, src, action and formaction on /, /board, /records and /team starts with the prefix, or is absolute or
    relative;
  - a page's /api call, fetched through the prefixed path, answers from Nova (not Tapas);
  - a request with a forged X-Tapas-Id of another person is still the tester's (the gateway drops the header);
  - /logout clears the pick;
  - Nova's log has `nova prefix: ... matches NOVA_PUBLIC_URL`.
As carol (the apps are not shared with her): Tapas refuses, and Nova's log holds no request from her.
The exit status is 0 when every check passed.
"""
import argparse
import html.parser
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

import tapas_local as tl

ADDRESSES = {"href", "src", "action", "formaction", "poster"}


class Addresses(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found = []

    def handle_starttag(self, tag, attrs):
        self.found += [(tag, v) for k, v in attrs if k in ADDRESSES and v]


def off_prefix(page, prefix):
    """Addresses that begin with one "/" and not the prefix: a browser would leave the app for Tapas's gateway."""
    p = Addresses()
    p.feed(page)
    return [f"<{t}> {v[:80]}" for t, v in p.found
            if v.startswith("/") and not v.startswith("//") and not (v == prefix or v.startswith(
                (prefix + "/", prefix + "?", prefix + "#")))]


class Walk:
    def __init__(self, tw, app, user):
        self.tw, self.app, self.user = tw, app, user
        self.url = tl.public_url(tw, app).rstrip("/")  # http://apps.localhost:PORT/u/<owner>/<app>
        parts = urllib.parse.urlsplit(self.url)
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.prefix = parts.path
        self.failed = 0

    def say(self, ok, text):
        self.failed += 0 if ok else 1
        print(("ok    " if ok else "FAIL  ") + text)

    def request(self, opener, path, headers=None, data=None):
        h = {"Origin": self.origin, **(headers or {})}  # a browser sends Origin on a form post
        if data is not None:
            data = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(self.url + path, data=data, headers=h)
        try:
            with opener.open(req, timeout=60) as r:
                return r.status, r.geturl(), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.geturl(), e.read().decode("utf-8", "replace")

    def log(self):
        return self.tw.logs(self.app, tail=20000)

    def as_tester(self, pick):
        op = self.tw.browser_login(self.user)
        # the first request is a GET: Tapas hands a new browser a ticket by redirect, which a POST would lose
        code, final, page = self.request(op, "/")
        self.say(code == 200 and final.startswith(self.url + "/"), f"{self.user}: the app opens under {self.prefix}/ ({code})")
        forms = re.findall(r'<form method="post" action="([^"]+)"><input type="hidden" name="member" value="([^"]+)">'
                           r'.*?title="([^"]*)"', page)
        people = [(m, t) for _, m, t in forms]
        kinds = {t.rsplit("(", 1)[-1].rstrip(")") for _, t in people}
        self.say(code == 200 and "Who are you acting as?" in page and len(people) >= 2 and kinds == {"person"},
                 f"{self.user}: the picker lists {len(people)} people ({', '.join(m for m, _ in people)}) and no agent")
        member = pick if pick else (people[0][0] if people else "")
        code, final, _ = self.request(op, "/pick", data={"member": member})
        self.say(code == 200 and final.rstrip("/") == self.url, f"{self.user}: picking {member} reaches the board ({final.replace(self.origin, '')})")
        code, final, board = self.request(op, "/board")
        self.say(code == 200 and "Who are you acting as?" not in board, f"{self.user}: /board answers {code} as {member}")

        for path in ("/", "/board", "/records", "/team"):
            code, _, page = self.request(op, path)
            off = off_prefix(page, self.prefix)
            self.say(code == 200 and not off, f"{self.user}: {path} answers {code}, {len(off)} addresses off the prefix"
                     + (f": {off[:3]}" if off else ""))

        code, _, text = self.request(op, "/api/me")
        try:
            me = json.loads(text)
        except ValueError:
            me = {}
        self.say(code == 200 and me.get("id") == member and me.get("kind") == "person" and "organization" in me,
                 f"{self.user}: {self.prefix}/api/me answers {code} from Nova as {me.get('id')} (not Tapas)")

        bob = self.tw.tapas_name("bob" if self.user != "bob" else "alice")
        code, _, text = self.request(op, "/api/me", headers={"X-Tapas-Id": bob, "X-Tapas-User": "forged"})
        try:
            who = json.loads(text).get("id")
        except ValueError:
            who = None
        self.say(code == 200 and who == member,
                 f"{self.user}: a forged X-Tapas-Id of another person is still {who} (the gateway drops it)")

        self.request(op, "/logout")
        code, _, text = self.request(op, "/api/me")
        self.say(code == 401, f"{self.user}: after /logout /api/me answers {code} (the pick is cleared)")
        code, final, page = self.request(op, "/board")
        self.say("Who are you acting as?" in page, f"{self.user}: /board after /logout shows the picker again")

    def prefix_log(self):
        lines = [x for x in self.log().splitlines() if "nova prefix:" in x]
        self.say(any("matches NOVA_PUBLIC_URL" in x for x in lines), "Nova's log: " + (lines[-1].split(" ", 1)[-1] if lines else "no prefix line"))
        self.say(not any("differs from NOVA_PUBLIC_URL" in x for x in lines), "Nova's log has no prefix that differs")

    def as_stranger(self, user):
        name = self.tw.tapas_name(user)
        before = self.log()
        op = self.tw.browser_login(user)
        results = []
        for path in ("/", "/pick", "/api/me"):
            code, final, page = self.request(op, path)
            results.append((path, code, "Who are you acting as?" in page or '"kind": "person"' in page))
        refused = all(code in (401, 403, 404) and not nova for _, code, nova in results)
        self.say(refused, f"{user}: Tapas refuses ({', '.join(f'{p} {c}' for p, c, _ in results)}), and no page of Nova's came back")
        after = self.log()
        self.say(name not in after and user + "-" not in after and len(after.splitlines()) >= len(before.splitlines()) - 5,
                 f"Nova's log has no request from {user}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("app", nargs="?", default="nova-staging")
    p.add_argument("--user", default="alice")
    p.add_argument("--pick", help="the demo member to pick (default: the first the picker lists)")
    p.add_argument("--no-carol", action="store_true", help="skip the check as carol, with whom the app is not shared")
    a = p.parse_args()
    w = Walk(tl.Twin(), a.app, a.user)
    print(f"walking {w.url}/")
    w.as_tester(a.pick)
    w.prefix_log()
    if not a.no_carol:
        w.as_stranger("carol")
    print("walk: " + ("passed" if not w.failed else f"{w.failed} check(s) failed"))
    sys.exit(1 if w.failed else 0)


if __name__ == "__main__":
    main()

"""The pages and checks of Nova as a Tapas app (``docs/plans/nova-in-tapas.md``, Phase 3A): who the viewer is from
Tapas's headers, what a visitor who is nobody here yet sees, the Team page's section for access requests and invites,
and the demo picker. Mixed into ``App``; nothing here runs unless ``NOVA_AUTH=tapas``."""

from __future__ import annotations

import html

from ..hub import Denied, Invalid, NotFound
from ..integrations import tapas

e = html.escape


class NotAdmitted(Denied):
    """A viewer Tapas signed in who is no member here (``request``: what they left for an admin), or whose member is
    switched off (``off``)."""

    def __init__(self, message: str, request: dict | None = None, off: bool = False):
        super().__init__(message)
        self.request, self.off = request, off


class TapasPages:
    """The Tapas side of ``App``: sign-in by header, the Team page's requests, the demo picker."""

    # ------------------------------------------------------------------------------------------ who is looking
    def tapas_viewer(self, headers: dict) -> tapas.Viewer:
        """Who Tapas says is looking (``Unauthenticated``: nobody)."""
        from .server import Unauthenticated
        who = tapas.viewer(headers)
        if who is None:
            raise Unauthenticated("not signed in through Tapas: open Nova from Tapas")
        return who

    def tapas_authenticate(self, headers: dict) -> dict:
        """The member for a request Tapas's gateway forwarded: on a demo with the picker, the person this viewer picked;
        else the member whose Tapas name it is; on a fresh install, the first owner; else a request an admin answers.
        The headers are trusted whatever the peer's address: only Tapas's gateway reaches the pod."""
        from .server import Unauthenticated
        who, hub = self.tapas_viewer(headers), self.hub
        if self.picker:
            picked = hub.demo_pick(who.id)
            if picked:
                return picked
        member = hub.member_by_tapas(who.id)
        if member is None:
            member = hub.first_tapas_owner(who)
        if member is not None:
            if member["status"] != "active":
                raise NotAdmitted(f"{member['name']} is switched off here", off=True)
            return member
        if self.picker:
            exc = Unauthenticated("pick who you act as")
            exc.pick = True
            raise exc
        raise NotAdmitted("you are not a member here yet: ask an admin to add you",
                          request=hub.record_access_request(who))

    def page_not_admitted(self, req, exc: NotAdmitted) -> str:
        """What a viewer sees who is signed in through Tapas and is no member (yet)."""
        if exc.off:
            body = (f'<div class="error" role="alert"><p>{e(str(exc))}.</p></div><p>{self._admins_who_help()} can '
                    f'switch you on again.</p>')
            return self.layout(req, "Your access is switched off", body)
        r = exc.request or {}
        who = e(r.get("display") or r.get("username") or r.get("id") or "")
        body = (f'<p>You are signed in through Tapas as <b>{who}</b> '
                f'(<span class="muted">{e(r.get("id") or "")}</span>), but you are not a member here yet.</p>'
                f'<p><b>Ask an admin to add you.</b> {self._admins_who_help()} sees your request on the Team page and '
                f'adds you with the groups you need. Come back once they have.</p>')
        return self.layout(req, "Ask an admin to add you", body)

    def page_unauthenticated(self, req) -> str:
        """The 401 page: nobody signed in through Tapas. There is no Nova sign-in to send anyone to."""
        return self.layout(req, "Sign in through Tapas",
                           '<p>Nova is an app in Tapas, and Tapas signs people in. Open Nova from Tapas.</p>')

    # ------------------------------------------------------------------------------------------ routes
    def tapas_routes(self, R) -> None:
        """What only Tapas mode has: access requests and invites on the Team page, and the demo picker."""
        R("POST", r"/team/access/(?P<tid>[a-z0-9-]+)/(?P<verb>admit|decline)", self.post_access_answer)
        R("POST", r"/team/invite", self.post_invite)
        R("POST", r"/team/invite/withdraw", self.post_invite_withdraw)
        if self.picker:
            R("GET", r"/pick", self.page_pick, auth=False)
            R("POST", r"/pick", self.post_pick, auth=False)
            R("GET", r"/logout", self.page_unpick, auth=False)
            R("POST", r"/logout", self.post_unpick, auth=False)

    # ------------------------------------------------------------------------------------------ the Team page
    @staticmethod
    def _many(f: dict, key: str) -> list:
        got = f.get(key, [])
        return got if isinstance(got, list) else [got] if got else []

    def tapas_team_section(self, me) -> str:
        """Who asked to be added, and the invites, for someone who manages members."""
        hub = self.hub
        if not hub.can(me, "member_admin", "organization:main"):
            return ""
        reasons = self._role_reasons(me)
        rows = []
        for r in hub.access_requests(me):
            tid = r["id"]
            who = e(r.get("display") or r.get("username") or tid)
            tag = (f' <span class="badge">email matches an invite from {self.who(r["invited_by"])} (email not verified)'
                   f'</span>' if r["invited"] else "")
            groups = f'<div class="muted">Tapas groups: {e(", ".join(r["groups"]))}</div>' if r.get("groups") else ""
            warn = self._request_warnings(r)
            suggest = use = ""
            if r["invited"]:
                suggest = (f'<p class="muted">The invite for {e(r.get("email") or "")} suggested: '
                           f'{e(self._role_words(r["invite_roles"]) or "no groups")}. Tapas does not promise the email is '
                           f'theirs, so nothing is ticked: choose the groups yourself.</p>')
                use = ('<label class="radio multi"><input type="checkbox" class="opt-input" name="use_invite" '
                       'value="1"> This is who the invite was for: use it up. Left unticked, the invite stays until '
                       'you withdraw it.</label>')
            rows.append(
                f'<div class="card" id="ask-{e(tid)}"><p><b>{who}</b>{tag}<br><span class="muted">'
                f'{e(r.get("username") or "")} · {e(r.get("email") or "no email")} · Tapas name {e(tid)} · asked '
                f'{self._at(r["at"])}</span>{groups}</p>{warn}{suggest}'
                f'<form method="post" action="/team/access/{e(tid)}/admit" class="stack">'
                f'<label>Name<input name="name" value="{e(r.get("display") or r.get("username") or "")}"></label>'
                f'<fieldset class="choices options"><legend>Groups</legend>'
                f'{self._role_boxes((), reasons=reasons, kind="person")}</fieldset>{use}'
                f'<div class="filters"><button class="primary">Admit</button></div></form>'
                f'<form method="post" action="/team/access/{e(tid)}/decline" class="inline">'
                f'<input name="reason" placeholder="why (optional)" aria-label="Why you decline"> '
                f'<button class="secondary">Decline</button></form></div>')
        invites = []
        for i in hub.access_invites(me):
            invites.append(
                f'<tr><td>{e(i["email"])}</td><td>{e(self._role_words(i["roles"]))}</td><td>{self.who(i["invited_by"])}'
                f'</td><td><form method="post" action="/team/invite/withdraw" class="inline">'
                f'<input type="hidden" name="email" value="{e(i["email"])}"><button class="secondary">Withdraw</button>'
                f'</form></td></tr>')
        invited = ('<table><tr><th>Invited email</th><th>Groups</th><th>By</th><th></th></tr>' + "".join(invites)
                   + "</table>") if invites else ""
        return (f'<h2 id="access">Asking to join</h2>'
                + (f'<p class="muted">Each signed in through Tapas and is no member yet. Admitting adds them as a '
                   f'person, keyed by their Tapas name.</p>{"".join(rows)}' if rows
                   else '<p class="muted">No one is waiting to be added.</p>')
                + f'<h2>Invite someone ahead</h2><p class="muted">When someone with this email asks to join, their request '
                  f'says it matches the invite and suggests these groups in words. An invite admits no one and ticks '
                  f'nothing: Tapas does not promise an email is verified, so you still admit them and choose the groups. '
                  f'Admitting leaves the invite until you withdraw it or choose to use it up.</p>{invited}'
                  f'<form method="post" action="/team/invite" class="card stack">'
                  f'<label>Email<input name="email" type="email" required></label>'
                  f'<fieldset class="choices options"><legend>Groups</legend>{self._role_boxes((), reasons=reasons, kind="person")}'
                  f'</fieldset><div class="filters"><button class="primary">Invite</button></div></form>')

    def _request_warnings(self, r: dict) -> str:
        """What an admin should know before admitting: the email on this request is also on another open request, or
        on a member. Tapas says an email may be unverified, so someone may be using one that is not theirs."""
        out = []
        if r.get("same_email_requests"):
            out.append(f'{e(r.get("email") or "")} is also on {len(r["same_email_requests"])} other open request'
                       f'{"s" if len(r["same_email_requests"]) > 1 else ""} (Tapas name'
                       f'{"s" if len(r["same_email_requests"]) > 1 else ""} '
                       f'{e(", ".join(r["same_email_requests"]))}): at most one can be the person it belongs to.')
        if r.get("member_with_email"):
            out.append(f'{e(r.get("email") or "")} is already the email of '
                       f'{e(", ".join(self._member_name(m) for m in r["member_with_email"]))}, a member here: this '
                       f'may be someone using their address.')
        return "".join(f'<div class="warn" role="alert"><p>{w}</p></div>' for w in out)

    def _member_name(self, mid: str) -> str:
        row = self.hub.db.members.get(mid)
        return (row or {}).get("name") or mid

    def post_access_answer(self, req, tid, verb):
        from .server import Redirect
        f, hub, me = self.form(req), self.hub, req["me"]
        if verb == "decline":
            hub.decline_access_request(me, tid, str(f.get("reason", "")))
            raise Redirect("/team#access")
        out = hub.admit_access_request(me, tid, self._many(f, "roles"), name=str(f.get("name", "")),
                                       use_invite=bool(f.get("use_invite")))
        raise Redirect(f"/team/{out['id']}")

    def post_invite(self, req):
        from .server import Redirect
        f = self.form(req)
        self.hub.invite_email(req["me"], str(f.get("email", "")), self._many(f, "roles"))
        raise Redirect("/team#access")

    def post_invite_withdraw(self, req):
        from .server import Redirect
        self.hub.withdraw_invite(req["me"], str(self.form(req).get("email", "")))
        raise Redirect("/team#access")

    # ------------------------------------------------------------------------------------------ the demo picker
    def page_pick(self, req, error: str = ""):
        """The demo's sign-in page: its people (never agents or services), and the viewer picks who they act as."""
        who = self.tapas_viewer(req["headers"])
        err = f'<div class="error" role="alert">{e(error)}</div>' if error else ""
        tiles = "".join(
            f'<form method="post" action="/pick"><input type="hidden" name="member" value="{e(m["id"])}">'
            f'<button class="pick-card">{self._av(m)}<span class="pick-text"><span class="pick-name"><span class="pick-nm">{e(m["name"])}</span></span>'
            f'<span class="pick-role" title="{e(self._role_words(m["roles"]))}">{e(self._role_words(m["roles"]))}'
            f'</span></span></button></form>' for m in self.hub.demo_people())
        body = (f'{err}<p class="auth-lead">You are signed in through Tapas as <b>{e(who.name or who.user or who.id)}</b>. '
                f'Pick who to act as in this demo.</p>'
                f'<div class="pick-grid">{tiles}</div>'
                f'<p class="auth-note muted">This is a demo. Signing asks for a passphrase only if the person you pick '
                f'has set one.</p>')
        return self.layout(req, "Who are you acting as?", body, wide=True)

    def post_pick(self, req):
        from .server import Redirect, Rendered
        if not self.same_origin(req["headers"]):
            raise Denied("this request did not come from this site: it was refused")
        who = self.tapas_viewer(req["headers"])
        try:
            self.hub.set_demo_pick(who.id, str(self.form(req).get("member", "")))
        except (Denied, Invalid, NotFound) as exc:
            raise Rendered(422, self.page_pick(req, error=str(exc))) from None
        raise Redirect("/")

    def page_unpick(self, req):
        """Opening ``/logout`` changes nothing (a link, an image or a prefetch on another page could open it): it shows
        the button that signs out, a POST."""
        self.tapas_viewer(req["headers"])
        body = ('<p>Signing out forgets who you picked, and you pick again.</p>'
                '<form method="post" action="/logout"><button class="primary auth-submit">Sign out and pick again</button></form>')
        return self.layout(req, "Act as someone else", body)

    def post_unpick(self, req):
        """Signing out: the pick is forgotten, and the viewer picks again."""
        from .server import Redirect
        if not self.same_origin(req["headers"]):
            raise Denied("this request did not come from this site: it was refused")
        self.hub.clear_demo_pick(self.tapas_viewer(req["headers"]).id)
        raise Redirect("/pick")

    # ------------------------------------------------------------------------------------------ signing
    def tapas_confirm_signer(self, req, given: str) -> None:
        """A signature in Tapas mode: Tapas signed the person in, so it asks for no passphrase, and the track says
        what it can: the Tapas name, and that the person signed in through Tapas (Nova holds no token of theirs to
        check). On a demo with the picker, a picked person who has set a passphrase gives it, as in dev mode."""
        me, tid = req["me"], self.tapas_viewer(req["headers"]).id
        pick = self.hub.demo_pick(tid) if self.picker else None
        picked = bool(pick and pick["id"] == me["id"])  # a viewer who signs as their own member picked no one
        if picked and self.hub.has_passphrase(me["id"]):
            self.hub.reauthenticate(me, given)
        self.hub.confirm_tapas_signer(me, tid, picked=picked)

    def tapas_sign_prompt(self, me) -> str:
        """What a signing form says in Tapas mode: no passphrase, unless a demo's picked person has set one."""
        if self.picker and me and not me.get("external_id") and self.hub.has_passphrase(me["id"]):  # a picked person
            return ('<label>Your passphrase, to sign *<input name="passphrase" type="password" '
                    'autocomplete="current-password" required></label>')
        return '<p class="muted">You are signed in through Tapas. Signing records that, and your Tapas name.</p>'

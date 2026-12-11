"""Groups and access on the web: the page of a group (who is in it), the Access tab of a record type and of a workflow
(who may do what, and a change to it proposed for a second policy owner to approve), and the read-only page of who may
do what, by person and by group. Mixed into the web App.

The lists are groups (``nova/authz.py``): a record type's scheme lists who may view, create, edit, delete and move its
records; a workflow lists who may start it and each exit; the organization lists who holds each of its powers. A change
to any list is proposed on its tab and put in force when another policy owner approves it (``nova/access_edit.py``,
the way a change under Settings is)."""

from __future__ import annotations

import html

e = html.escape


class AccessPages:
    """Mixed into the web App."""

    def access_routes(self, R):
        pass

    # ------------------------------------------------------------------------------------------ a group's page
    def group_section(self, me, rec: dict) -> str:
        """What a group's own page adds to the record: who is in it, each linked to their page, and where to read what
        the group may do."""
        hub = self.hub
        gid = str(rec.get("id") or "")
        members = hub.group_members(gid)
        rows = "".join(
            f'<li>{self.who(m["id"])}{"" if m["status"] == "active" else " <span class=\"muted\">(switched off)</span>"}</li>'
            for m in members)
        who = (f"<ul class='plain'>{rows}</ul>" if rows else
               "<p class='muted'>Nobody is in this group yet.</p>")
        note = ("A member admin changes who is in a group on each person's page, under Groups." if hub.can(
            me, "member_admin", "organization:main") else
                "Who is in a group is changed by the people who manage members, on each person's page.")
        out = [f'<section class="group-members" id="members"><h2>Who is in it</h2>{who}<p class="muted">{e(note)}</p>']
        if hub.is_policy_owner(me) or hub.can(me, "member_admin", "organization:main"):
            out.append(f'<p><a href="/settings/access?by=group&amp;id={e(gid)}">What this group may do</a></p>')
        out.append("</section>")
        return "".join(out)

"""OpenTeams' demo: the company's own invented data, made after the wiki and document control modules' demos are left out
(``DEMO_REPLACES``: they are written for any organization, and the document control one is a clinic's procedure). A delivery
handbook with a helper agent over it, then the SBIR opportunities (sbir_demo.py: the company's capability and past-performance
pages, no batch: the lead starts the month's), made last. It makes no controlled document: an organization's are its own
files, loaded into its Nova, never a demo's. The project-management and relationships modules and the github connector are not
run by this organization for now, so nothing of theirs is made.

It names no member: the demo reaches the people by their roles, and makes only what the wiki can hold."""

from nova.hub import member_ref

# the modules' own demos are generic; this organization's demo makes its own, for the modules it runs
DEMO_REPLACES = ["wiki", "dms"]
ACTOR = {"id": "overlay:openteams", "kind": "automation", "name": "Demo", "status": "active"}


# ---------------------------------------------------------------------------------------------------- the demo
def _runs(hub, module: str) -> bool:
    return module in (hub.db.get_setting("modules") or [])


def _holders(hub, role: str) -> list[dict]:
    return [m for m in hub.members("person") if m.get("status") == "active" and role in (m.get("roles") or [])]


def _grant(hub, role: str, people: list[dict]) -> None:
    """The role to those who should hold it in a demo, when nobody does (an overlay that gave it to its people keeps
    its own choice)."""
    if not _holders(hub, role):
        hub.authz.write([(f"role:{role}", "assignee", member_ref(m["id"])) for m in people])


def demo(hub) -> None:
    people = [m for m in hub.members("person") if m.get("status") == "active"]
    owners = [m for m in people if hub.is_policy_owner(m)]
    if not owners:
        return
    if _runs(hub, "wiki"):
        _wiki(hub, people, owners)
        _wiki_helper(hub, owners)
        scripts.sbir_demo.make(hub)  # the SBIR opportunities, last: they sit in a wiki space of their own  # noqa: F821


# ----------------------------------------------------------------------------------------- wiki, documents, contacts
def _wiki(hub, people, owners) -> None:
    _grant(hub, "wiki-owner", owners)
    _grant(hub, "wiki-editor", people)
    me = ACTOR
    owner = owners[0]["id"]

    handbook = hub.create_record(me, "WikiSpace", {"name": "Delivery", "description": "How we deliver, for everyone who works here."})

    def page(title, body, parent=None, status="published", labels=()):
        data = {"title": title, "body": body.strip(), "status": status, "keeper": owner, "labels": list(labels)}
        if parent:
            data["parent"] = {"reference": f"WikiPage/{parent['id']}"}   # the page it sits under owns it
        else:
            data["owned_by"] = {"reference": f"WikiSpace/{handbook['id']}"}
        return hub.create_record(me, "WikiPage", data)

    home = page("Delivery handbook", """
How we deliver, for everyone who works here. Start with [[Onboarding]] if you are new.

## In this space

- [[Onboarding]]: your first week
- [[Support rota]]: who answers client questions, and when
- [[Release checklist]]: what a release needs before it goes out
""", labels=["handbook"])
    page("Onboarding", """
Welcome. In your first week:

1. Get your account and sign in to Nova with your own name.
2. Read the pages of this handbook, and ask the page's keeper about anything that is not clear.
3. Pair with a colleague on one issue from start to done.

## Who to ask

| About | Ask |
|---|---|
| Accounts and devices | the platform group |
| A client | its account manager |
| A client engagement | its lead |
""", home, labels=["onboarding"])
    page("Support rota", """
## Weekdays

One engineer answers client questions from 09:00 to 17:00, and hands over at the end of the day with a note on what is
still open.

## Out of hours

Clients with an out-of-hours agreement have a number for the engineer on call. Write what you did on the issue, so the
next person starts from it.

> Never leave a client's question unanswered overnight without telling them when to expect a reply.
""", home, labels=["support"])
    release = page("Release checklist", """
Before a release goes out:

- [x] every issue that names it is done or closed as won't do
- [x] the release notes are read by the project lead
- [ ] the upgrade steps are tried on a clean environment

A release is signed by the project lead, once nothing in it is open.
""", home, labels=["release"])
    hub.update_record(me, f"WikiPage/{release['id']}", {"status": "needs-check"})  # a wiki owner checks it


def _wiki_helper(hub, owners) -> None:
    """A document agent over every wiki page, as an organization would make one: proposed by one policy owner and approved by
    another, each of whom reads every page (a person is asked to read what they approve), through the hub's own calls,
    so the track holds both and verifies. Anyone who works here may talk with it. With fewer than two policy owners who
    can read every page there is nobody to approve it, and the demo makes none."""
    from nova import sources
    from nova.hub import EVERYONE
    spec = [{"kind": "type", "type": "WikiPage"}]
    able = [m for m in owners if not sources.unreadable(hub, m, spec)]
    if len(able) < 2:
        return
    made = hub.propose_custom_agent(
        able[0], {"name": "Wiki helper", "title": "Answers questions from the delivery handbook and the wiki",
                  "instructions": "Answer questions about how we deliver: onboarding, the support rota and the release "
                                  "checklist, and anything else the wiki says. Use only what the wiki pages say, and "
                                  "say where in them you found it. When they do not cover the question, say so.",
                  "sources": spec, "talk_roles": [EVERYONE]},
        "Demo: an agent over every wiki page, for anyone who works here to ask")
    hub.approve_custom_agent(able[1], made["agent_id"], made["version"])
    try:
        sources.warm(hub, spec, budget=20.0)  # read once now, so the first question is not slow
    except Exception:  # noqa: BLE001 - it is read when first asked for
        pass

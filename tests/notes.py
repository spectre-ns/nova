"""A kind of page that exists only in tests: a ``Note`` (formatted text written live by several people, in a tree) owned by a
``Notebook`` or by the note it sits under, and a few invented notes.

No module ships a live page, so what the page does for any kind that has one (the live editor, comments and mentions on its
words, versions compared and restored, the tree and its navigator beside it, links by title) is tried on these. A note is in
the controlled documents' data class, so whoever holds ``document-author`` writes notes (the demo gives it to every person),
a ``document-controller`` publishes one whose keeper has left, and everyone reads."""

import pytest

from conftest import M, snapshot_onto

NOTEBOOK = '''id = "Notebook"
key = "NBK"
label = "Notebook"
plural = "Notebooks"
data_class = "documents"
title = "{name}"
order = 19
[[field]]
name = "name"
label = "Name"
required = true
max_length = 100
[[field]]
name = "description"
label = "What it is for"
type = "markdown"
max_length = 2000
'''

NOTE = '''id = "Note"
extends = "Page"
owner = ["Notebook", "Note"]
key = "NTE"
label = "Note"
plural = "Notes"
data_class = "documents"
title = "{title}"
parent = "parent"
flag = "status"
layout = "page"
order = 20
[navigator]
tops = "Notebooks"
hide = ["archived"]
[keep]
text = "body"
title = "title"
by = "keeper"
[[field]]
name = "title"
required = true
max_length = 200
[[field]]
name = "parent"
label = "Under"
type = "reference"
target = ["Note"]
rel = "parent"
[[field]]
name = "owned_by"
label = "Belongs to"
[[field]]
name = "body"
label = "Page"
type = "markdown"
live = true
[[field]]
name = "labels"
type = "list"
[[field]]
name = "keeper"
type = "member"
default = "me"
[[field]]
name = "status"
type = "choice"
choices = ["draft", "published", "archived"]
[lifecycle]
field = "status"
initial = "draft"
[[lifecycle.transition]]
from = ["draft"]
to = "published"
label = "Publish"
only_by = { fields = ["keeper"], roles = ["document-controller"] }
[[lifecycle.transition]]
from = ["draft", "published"]
to = "archived"
label = "Archive"
[[lifecycle.transition]]
from = ["archived"]
to = "draft"
label = "Restore"
'''


def build(hub) -> None:
    """Document control installed (the class and the roles notes use), the two types in force, every person a writer, and the
    demo notes: two notebooks, Clinic and IT. For ``snapshot_onto(hub, key, build, modules=["dms"])``."""
    from nova.hub import member_ref
    hub.approve_module_code(M(hub, "dr-amara"), "dms")
    hub.install_module(M(hub, "rana"), "dms")
    for tid, src in (("Notebook", NOTEBOOK), ("Note", NOTE)):
        hub.approve(M(hub, "dr-amara"), "type", tid, hub.propose("type", M(hub, "rana"), src)["version"])
    hub.authz.write([("role:document-author", "assignee", member_ref(m["id"]))
                     for m in hub.members("person") if m["status"] == "active"])
    for m in hub.pack.modules:
        m.module.demo(hub)
    me = {"id": "module:notes", "kind": "automation", "name": "Notes demo", "status": "active"}
    owner = "rana"

    def book(name, about):
        return hub.create_record(me, "Notebook", {"name": name, "description": about})

    def note(title, body, parent=None, status="published", labels=(), notebook=None):
        data = {"title": title, "body": body.strip(), "status": status, "keeper": owner, "labels": list(labels)}
        data["owned_by"] = {"reference": f"Note/{parent['id']}"} if parent else {"reference": f"Notebook/{notebook['id']}"}
        if parent:
            data["parent"] = {"reference": f"Note/{parent['id']}"}
        return hub.create_record(me, "Note", data)

    sop = next((r for r in hub.records.search("Document", limit=50) if r.get("number") == "SOP-014"), None)
    sop_link = f"[[Document/{sop['id']}|SOP-014, handling a critical lab result]]" if sop else "SOP-014"
    clinic = book("Clinic", "How the clinic works, for everyone who works here: the handbook and how we do things.")
    it_book = book("IT", "Accounts, devices and backups.")
    home = note("Clinic handbook", """
How this clinic works, for everyone who works here. Start with [[Onboarding]] if you are new.

## In this space

- [[Onboarding]]: your first week
- [[On-call guide]]: evenings, weekends and who to call
- [[Booking rules]]: how long each kind of visit takes
""", labels=["handbook"], notebook=clinic)
    note("Onboarding", """
Welcome. In your first week:

1. Get your account and sign in to Nova with your own name.
2. Read and sign the controlled documents you work under (**Records → Controlled documents**).
3. Shadow a colleague for one clinic.

## Who to ask

| About | Ask |
|---|---|
| Accounts and devices | the [[IT and systems]] page |
| Clinical questions | the physician on call: see the [[On-call guide]] |
""", home, labels=["onboarding", "new staff"])
    note("On-call guide", f"""
## Evenings and weekends

The physician on call carries the on-call phone from 17:00 to 08:00, and all weekend.

## A critical lab result

Follow {sop_link}: call the patient the same day. If the physician is away, the covering physician decides.

> Never leave a critical result in an inbox overnight.
""", home, labels=["on-call", "lab"])
    note("Booking rules", """
| Visit | Length |
|---|---|
| Follow-up | 15 minutes |
| New patient | 30 minutes |
| Annual physical | 45 minutes |

Book a longer visit when the patient brings a list. ~~Double-booking~~ is not allowed.
""", home, labels=["booking"])
    it = note("IT and systems", """
Accounts, devices and backups. Nova keeps every record in one database; see [[Backups]].
""", labels=["it"], notebook=it_book)
    note("Backups", """
A backup runs every night. To check one:

```
nova backup --to /backups/tonight
nova verify
```

Restores are done by IT only, and every restore is written to the track.
""", it, labels=["backup"])
    how = note("How we work", """
How the clinic does things day to day, written together. A page here is not controlled: when one has to be approved,
released and signed, a document author files it as a controlled document.
""", home, labels=["how-to"])
    note("Hand hygiene", """
## When

Clean your hands **before** touching a patient, **before** a clean or aseptic task, **after** contact with body
fluids, **after** touching a patient, and **after** touching their surroundings.

## How

1. Use alcohol hand rub unless your hands are visibly dirty.
2. Rub every surface of both hands for 20 to 30 seconds, until dry.
3. If your hands are visibly dirty, or after caring for a patient with diarrhoea, wash with soap and water for
   40 to 60 seconds, and dry with a single-use towel.

## Checklist for each room

- [x] Hand rub at the door and at the sink
- [x] Soap and paper towels stocked
- [ ] Poster at the sink

> [!note]
> Gloves are not a substitute for clean hands. Clean your hands before you put gloves on and after you take them off.
""", how, labels=["how-to", "infection control"])
    note("Cleaning the treatment rooms", """
## Between patients

1. Wipe the couch, the trolley top and anything the patient touched with a detergent wipe.
2. Change the couch roll.
3. Empty the sharps bin when it is three-quarters full.

## At the end of the day

| Surface | With | Who |
|---|---|---|
| Floors | mop and detergent | cleaner |
| Sinks and taps | detergent wipe | clinic nurse |
| Fridge (vaccines) | do not clean: report anything spilt | clinic nurse |
""", how, status="draft", labels=["how-to", "infection control"])


def named(hub, title, rtype="Note"):
    """The record of ``rtype`` with this title."""
    return next(p for p in hub.records.search(rtype, limit=None) if p.get("title") == title)


@pytest.fixture
def notes(hub, server):
    """``(hub, server)`` with the notes built (a test module that uses it imports ``server`` from test_web too)."""
    snapshot_onto(hub, "notes:demo", build, modules=["dms"])
    return hub, server

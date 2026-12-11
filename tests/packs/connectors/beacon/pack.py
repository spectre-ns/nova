"""The code of the test connector: one of each hook table the loader reads, each doing a small real thing, so the core's
side panels, module pages, ticks and event labels are walked over a connector (tests/test_connectors.py,
tests/test_module_panels_pages.py). Invented, and neutral.

The beacon is read from somewhere outside Nova. In a test there is no outside: with ``stand_in = true`` in the overlay's
``[connectors.beacon]``, the connector's own page (Beacon stand-in) plays it, a person sending signals there, and the
sync (a tick, or Sync now on the page) turns each signal sent into a BeaconSignal, written as the sync."""

from nova import connectors
from nova.hub import Invalid

KEPT = "beacon_stand_in"   # the signals sent on the stand-in and not synced yet, in a setting of their own
ACTOR = {"id": "tick:beacon.sync", "kind": "automation", "name": "Beacon", "status": "active"}
STATES = {"ok": ("Beacon heard", "done"), "lost": ("Beacon lost", "attention"), "none": ("No beacon", "waiting")}


def _ping(engine, run, step, params, actor):
    return {"said": lib.helper.shout("ping")}   # noqa: F821


def _provide(engine, run, step, member):
    return "beacon says hello"


def _guard(values, ctx, hub=None):
    return []


def _standin(ctx):
    return {}


def _settings(hub) -> dict:
    return connectors.settings(hub.pack, "beacon")


def _reads_beacons(hub, member) -> bool:
    """Whether the member may read what the beacon brings (the connector's own data class)."""
    return hub.allowed(member, "view", ("scheme", "beacon"))


# ----------------------------------------------------------------------------------------------- the sync (a tick)
def sync(hub, now=None) -> list[str]:
    """Each signal sent on the stand-in, made a BeaconSignal as the sync (``tick:beacon.sync``); the references made."""
    waiting = hub.db.get_setting(KEPT) or []
    if not waiting:
        return []
    made = [hub.create_record(ACTOR, "BeaconSignal", {"name": s["name"], "strength": s["strength"]}) for s in waiting]
    hub.db.set_setting(KEPT, [])
    refs = [f"BeaconSignal/{r['id']}" for r in made]
    hub.track.append(ACTOR, "beacon.synced", "connector:beacon", data={"made": len(refs)})
    return refs


def _sync(hub, now):
    sync(hub, now)


# ----------------------------------------------------------------------------------------------- a widget's panel
def _show(hub, member, ref, record):
    """A widget's Beacon panel, read as the person may: none for one who may not read what the beacon brings."""
    if not _reads_beacons(hub, member):
        return None
    words, tone = STATES.get(record.get("beacon_state") or "none", STATES["none"])
    shown = {"title": "Beacon", "tags": [{"text": words, "tone": tone}], "page": "beacon.stand-in",
             "copy": [{"label": "Copy beacon tag", "text": f"beacon-{record.get('serial') or record.get('id')}"}]}
    site = _settings(hub).get("site")
    if site:
        shown["link"] = {"href": f"https://{site}.beacons.example/widgets/{record.get('id')}",
                         "text": "Open on the beacon's site"}
    signals = [r for r in hub.search_records(member, "BeaconSignal", limit=5) if f"BeaconSignal/{r['id']}" != ref]
    shown["rows"] = [{"ref": f"BeaconSignal/{r['id']}", "text": r.get("name") or "", "detail": f"strength {r.get('strength')}"}
                     for r in signals]
    shown["lines"] = [] if signals else ["No signal yet."]
    if _settings(hub).get("stand_in") is True:
        shown["note"] = "The beacon is not connected here: its signals come from the Beacon stand-in page."
    return shown


# ----------------------------------------------------------------------------------------------- the stand-in page
def _stand_in_there(hub) -> bool:
    return _settings(hub).get("stand_in") is True


def _stand_in_may(hub, member) -> bool:
    """A person who may read what the beacon brings and change widgets."""
    return member.get("kind") == "person" and _reads_beacons(hub, member) and hub.may_write(member, "Widget")


def _page(hub, member, query):
    waiting = hub.db.get_setting(KEPT) or []
    return {"intro": "The beacon is not connected here. This page plays it: a signal sent here is what the beacon would send.",
            "forms": [{"label": "Sync now", "verb": "sync"},
                      {"label": "Send a signal", "verb": "send", "open": True,
                       "help": "Name the widget the signal is from, and how strong it is.",
                       "fields": [{"name": "name", "label": "Widget name", "required": True},
                                  {"name": "strength", "label": "Strength", "value": "1"}]}],
            "sections": [{"title": "Sent, not synced yet",
                          "lines": [] if waiting else ["Nothing is waiting."],
                          "rows": [{"text": s["name"], "detail": f"strength {s['strength']}"} for s in waiting]}]}


def _act(hub, member, verb, fields):
    if verb == "send":
        name = str(fields.get("name") or "").strip()
        if not name:
            raise Invalid("a signal names the widget it is from")
        try:
            strength = int(str(fields.get("strength") or "0").strip())
        except ValueError:
            raise Invalid("the strength is a whole number") from None
        hub.db.set_setting(KEPT, [*(hub.db.get_setting(KEPT) or []), {"name": name, "strength": strength}])
        hub.track.append(member, "beacon.stand_in.sent", "connector:beacon", data={"name": name, "strength": strength})
        return f"A signal from {name} was sent."
    if verb == "sync":
        made = sync(hub)
        return f"{len(made)} signal{'s' if len(made) != 1 else ''} synced."
    raise Invalid(f"this page does nothing called {verb!r}")


ACTIONS = {"beacon.ping": _ping}
PROVIDERS = {"beacon-signals": _provide}
GUARDS = {"beacon-note": _guard}
STANDINS = {"beacon-note": _standin}
OUTSIDE = {"beacon-signals": "what the beacon sent, written by whoever runs it"}
UNREAD = {}
TICKS = {"beacon.sync": {"every": 60, "run": _sync, "name": "Beacon sync"}}
PANELS = {"beacon.state": {"of": "Widget", "show": _show}}
PAGES = {"beacon.stand-in": {"title": "Beacon stand-in", "exists": _stand_in_there, "may": _stand_in_may,
                             "show": _page, "act": _act, "list_of": "BeaconSignal"}}

"""Helpers shared by the tests that run on the workshop (tests/packs/workshop), the test-only organization that copies
the shapes of a clinic under a repair workshop's words: what a meter sends with a reading, and a customer of the demo."""
from __future__ import annotations

# what a meter sends with a reading (the inputs of workshop-reading-review): a pressure within its range, flagged normal
LAB = {"test": "Pressure", "value": "139", "unit": "kPa", "range": "135-145", "flag": "normal"}


def _pat(hub, family="MacLeod"):
    """The reference (``Customer/<id>``) of the demo's customer with this family name."""
    pat = next(p for p in hub.records.search("Customer", limit=None) if p["name"][0]["family"] == family)
    return f"Customer/{pat['id']}"

"""The ids Nova gives to rows it makes (items, runs, records, mentions, comments, saved filters).

An id is an optional prefix, then 14 lowercase hex digits for the microsecond it was made (read from the real clock,
not ``clock.instant()``: an id records the order things were made, and tests freeze and move the business clock), then
6 random hex digits. Hex of one fixed width sorts as a number does, so ids sort in the order they were made: where a
list sorts on a key several rows share (a whole second), ``Collection.find`` breaks the tie on ``_id``, and that is the
order made.

Within one process the microsecond only goes up (one more than the last when the clock has not moved on, or has
stepped back), under a lock, so even ids made in one microsecond come out in order. The random digits keep ids from two
processes apart. They are not a secret: an id shows roughly when its row was made, and anything that works as a key
(a token, an invite, a link sent outside) must not be made here.
"""
from __future__ import annotations

import secrets
import threading
import time

_lock = threading.Lock()
_last = 0


def new(prefix: str = "") -> str:
    """A new id: ``prefix``, the 14 hex digits of the microsecond (never twice the same, never going back in this
    process), 6 random hex digits."""
    global _last
    with _lock:
        now = time.time_ns() // 1000
        _last = now if now > _last else _last + 1
        stamp = _last
    return f"{prefix}{stamp:014x}{secrets.token_hex(3)}"

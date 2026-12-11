"""Ids sort in the order they were made (``nova/ids.py``), so the store's last tie-break, ``_id`` ascending, is the order
things were made."""
import re
import time

from nova import engine as engmod
from nova import ids
from test_core_is_neutral import yard  # noqa: F401 - the boatyard, built once

SAME = "2099-01-01T00:00:00Z"


def test_ten_thousand_ids_in_a_tight_loop_come_out_strictly_increasing():
    made = [ids.new("item-") for _ in range(10_000)]
    assert all(a < b for a, b in zip(made, made[1:]))
    assert len(set(made)) == len(made)


def test_a_clock_that_stands_still_or_steps_back_still_gives_increasing_ids(monkeypatch):
    now = time.time_ns()
    ticks = iter([now] * 50 + [now - 5_000_000_000] * 50 + [now + 10_000] * 50)
    monkeypatch.setattr(time, "time_ns", lambda: next(ticks))
    made = [ids.new("x-") for _ in range(150)]
    assert all(a < b for a, b in zip(made, made[1:]))


def test_the_width_is_fixed_and_the_prefix_is_kept():
    for prefix in ("", "item-", "mn-", "outside-"):
        got = ids.new(prefix)
        assert got.startswith(prefix) and re.fullmatch(r"[0-9a-f]{20}", got[len(prefix):])
    assert len(ids.new()) == 20


def test_makers_of_row_ids_use_it():
    assert re.fullmatch(r"item-[0-9a-f]{20}", engmod._new_id("item"))
    from nova import records
    assert re.fullmatch(r"[0-9a-f]{20}", records.new_id())


def test_rows_that_tie_on_a_sort_key_come_back_in_the_order_they_were_made(yard):  # noqa: F811
    hub, items = yard
    top = items["items"][0]
    run_id = hub.engine.item(top)["run_id"]
    made = []
    for k in range(40):   # one second, no ``n``: nothing but the id says which came first
        iid = engmod._new_id("item")
        hub.db.items.insert(engmod._item_doc(hub, id=iid, run_id=run_id, kind="task", title=f"Same second {k}", n=None,
                                             created_at=SAME, updated_at=SAME, parent_id=top))
        made.append(iid)
    hub.db.items.set(top, {"children": made})   # parts of the run's one item, as parallel work is
    got = hub.db.items.find({"title": {"$regex": "^Same second "}}, sort=[("created_at", 1)])
    assert [r["id"] for r in got] == made

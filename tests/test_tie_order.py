"""Sorts whose keys tie come back in an order a person can rely on: work made in one second keeps the order it was made in
(``n``), since the ids that break a tie in the store are random. Held on the boatyard (tests/packs/neutral)."""
from nova import engine as engmod
from nova.web.server import App
from test_core_is_neutral import yard  # noqa: F401 - the boatyard, built once

SAME = "2099-01-01T00:00:00Z"   # one second, later than anything the boatyard made: these come first in a newest-first sort


def _clones(hub, top, count, **fields):
    """``count`` items of one run, all stamped in the same second, made in order; the id of the first sorts first, so the
    store's own tie-break (the id) is the opposite of what the board must keep (the newest by ``n``)."""
    run_id = hub.engine.item(top)["run_id"]
    ids = []
    for k in range(count):
        iid = f"tie-{k:02d}"
        hub.db.items.insert(engmod._item_doc(hub, id=iid, run_id=run_id, kind="task", title=f"Tie {k}",
                                             created_at=SAME, updated_at=SAME, parent_id=top, **fields))
        ids.append(iid)
    hub.db.items.set(top, {"children": ids})   # parts of the run's one item, as parallel work is
    return ids


def test_the_board_keeps_the_newest_of_work_that_ties_at_its_cut(yard):  # noqa: F811
    hub, ids = yard
    done = _clones(hub, ids["items"][0], 13, status="done")          # the board shows the 12 most recently done
    app = App(hub, dev=True)
    code, _, body = app.handle("GET", "/board", {"cookie": "nova_as=una", "sec-fetch-site": "same-origin"}, b"")
    page = body.decode()
    assert code == 200
    assert f'data-card="{done[-1]}"' in page and f'data-card="{done[0]}"' not in page    # the oldest of the tie is the one left off


def test_the_board_keeps_the_newest_waiting_work_that_ties_at_its_cut(yard):  # noqa: F811
    hub, ids = yard
    waiting = _clones(hub, ids["items"][0], 25, status="waiting")    # the board shows the 24 most recent between people's steps
    app = App(hub, dev=True)
    code, _, body = app.handle("GET", "/board", {"cookie": "nova_as=una", "sec-fetch-site": "same-origin"}, b"")
    page = body.decode()
    assert code == 200
    assert f'data-card="{waiting[-1]}"' in page and f'data-card="{waiting[0]}"' not in page


def test_runs_one_change_wakes_advance_in_the_order_they_were_made(yard, monkeypatch):  # noqa: F811
    hub, _ = yard
    for k in range(4):   # made in order, in one second; the id of the first sorts first, the last made sorts last: reversed below
        rid = f"tie-run-{3 - k}"
        hub.db.runs.insert(engmod._run_doc(id=rid, n=hub.db.next_seq("runs"), workflow_id="yard-job", version=1, title=rid,
                                           steps={"hold": {"state": "waiting"}}, waits_on="*",
                                           created_at=SAME, updated_at=SAME))
    woken = []
    monkeypatch.setattr(hub.engine, "advance", lambda rid, cause=None, **kw: woken.append(rid))
    hub.engine.recheck_waits(None, "Job/1")
    assert [r for r in woken if r.startswith("tie-run-")] == ["tie-run-3", "tie-run-2", "tie-run-1", "tie-run-0"]

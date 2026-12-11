"""A state with several pieces of work: the record moves on only when all of it is done, the work side by side shows on
the record's page with who holds each piece and its button, History names the people a task done once per person is
with, and the holder of the state's first task picks the people for the work that follows."""

from conftest import item_for
from test_core_is_neutral import yard  # noqa: F401  (the boatyard, built once)

SIDE = '''id = "side"
title = "Side by side"
record = "Holder"
[trigger]
starters = ["dock-office"]
[[input]]
name = "who"
type = "list"
[start]
to = "look"
[[state]]
id = "look"
[[state.work]]
id = "survey"
title = "Survey the boat"
kind = "task"
role = "yard-lead"
[[state.work.fields]]
name = "done"
type = "boolean"
[[state.work]]
id = "quote"
title = "Quote the work"
kind = "task"
role = "yard-lead"
[[state.work.fields]]
name = "done"
type = "boolean"
[[edge]]
id = "on"
from = "look"
to = "agree"
[[state]]
id = "agree"
[[state.work]]
id = "sign"
title = "Sign it off"
kind = "task"
role = "yard-lead"
[[state.work.fields]]
name = "done"
type = "boolean"
[[edge]]
id = "fin"
from = "agree"
to = "done"
[[state]]
id = "done"
'''


def _start(hub, source=SIDE, who=None):
    una, finn, mel = hub.member("una"), hub.member("finn"), hub.member("mel")
    wid = source.split('"')[1]
    p = hub.propose_workflow(una, source, "side by side")
    hub.approve_workflow(finn, wid, p["version"])
    holder = hub.records.search("Holder", limit=1)[0]["id"]
    run = hub.engine.start(mel, wid, record=f"Holder/{holder}", inputs={"who": who or []})
    return run, holder


def test_the_first_of_two_tasks_finished_leaves_the_record_where_it_is(yard):  # noqa: F811
    hub, _ = yard
    una, finn = hub.member("una"), hub.member("finn")
    run, _holder = _start(hub)
    first, second = item_for(hub, run, "survey"), item_for(hub, run, "quote")
    assert hub.engine.run(run["id"])["at"] == "look"
    hub.engine.complete(una, first, {"done": True})
    assert hub.engine.run(run["id"])["at"] == "look"   # the quote is still to do
    assert not hub.db.items.find_one({"run_id": run["id"], "step_id": "sign"})
    hub.engine.complete(finn, second, {"done": True})
    assert hub.engine.run(run["id"])["at"] == "agree" and item_for(hub, run, "sign")


def test_the_record_page_lists_each_piece_of_work_side_by_side_with_its_holder_and_button(yard):  # noqa: F811
    from nova.web.server import App
    hub, ids = yard
    una = hub.member("una")
    run, holder = _start(hub)
    quote = item_for(hub, run, "quote")
    app = App(hub, dev=True)
    page = app.handle("GET", f"/records/Holder/{holder}", {"cookie": "nova_as=una", "sec-fetch-site": "same-origin"}, b"")[2].decode()
    assert "Work going on side by side" in page and "Survey the boat" in page and "Quote the work" in page
    assert page.count('class="rw-kid"') == 2 and "to do" in page
    assert f"/items/{item_for(hub, run, 'survey')}/answer" in page and f"/items/{quote}/answer" in page
    hub.engine.complete(una, quote, {"done": True})
    page = app.handle("GET", f"/records/Holder/{holder}", {"cookie": "nova_as=una", "sec-fetch-site": "same-origin"}, b"")[2].decode()
    assert "done" in page.split("Work going on side by side")[1]


def test_waiting_on_counts_only_the_work_of_the_state_the_record_is_in(yard):  # noqa: F811
    hub, _ = yard
    una, finn = hub.member("una"), hub.member("finn")
    run, _holder = _start(hub)
    top = hub.engine.run(run["id"])["item"]
    assert hub.engine.item(top)["waiting"] == "waiting on 2 of 2"
    hub.engine.complete(una, item_for(hub, run, "survey"), {"done": True})
    assert hub.engine.item(top)["waiting"] == "waiting on 1 of 2"
    hub.engine.complete(finn, item_for(hub, run, "quote"), {"done": True})
    assert hub.engine.item(top)["wave"] == []   # the finished pair is no part of the next state's wave


def test_the_holder_of_the_first_task_picks_the_people_for_the_work_that_follows(yard):  # noqa: F811
    hub, _ = yard
    una, finn = hub.member("una"), hub.member("finn")
    run, _holder = _start(hub)
    survey, quote = item_for(hub, run, "survey"), item_for(hub, run, "quote")
    eng = hub.engine
    run_now = eng.run(run["id"])
    asked = lambda sid, iid: [n["key"] for n in eng.assignments_needed(run_now, eng.step_of(eng.item(iid))[2], "", una)]  # noqa: E731
    assert asked("survey", survey) == ["side/sign"]    # the first task asks, though the quote is still open
    assert asked("quote", quote) == []                 # no other piece of the state's work asks anyone
    eng.complete(una, survey, {"done": True}, assign={"side/sign": "finn"})
    eng.complete(finn, quote, {"done": True})                      # the last one finished asks nobody
    assert eng.item(item_for(hub, run, "sign"))["assignee"] == "finn"


def test_history_names_the_people_a_task_done_once_per_person_is_with(yard):  # noqa: F811
    hub, _ = yard
    source = SIDE.replace('[[state.work]]\nid = "quote"', '[[state.work]]\nid = "quote"\nfor_each = "{{input.who}}"')
    source = source.replace('id = "side"', 'id = "side-each"')
    run, holder = _start(hub, source, who=["una", "finn"])
    lines = [ln for st in hub.record_journey(hub.member("una"), f"Holder/{holder}")["stages"] for ln in st["lines"]
             if ln["kind"] == "work" and ln["title"] == "Quote the work"]
    assert [[p["name"] for p in ln["people"]] for ln in lines] == [["Una Falk", "Finn Corkum"]]
    assert (lines[0]["still"], lines[0]["of"]) == (2, 2) and lines[0]["status"] == "open"
    from nova.web.server import App
    said = App(hub, dev=True)._work_html(lines[0])
    assert "for Una Falk and Finn Corkum (2 of 2 still to do)" in said and "no one has taken it" not in said

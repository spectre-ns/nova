"""Work changes hands in the open: the dialog of a step a move does asks the step's own fields beside the picks for what
follows (one submit answers and moves), queued work is given to a named person, switching someone off asks who takes each
piece of their work, History and Notices tell every hand-off, work opens on its record's Work tab, and Home lists the
records a person leads or follows.

The boatyard (the neutral organization) is the test bed; Una leads the yard (the escalation role and a policy owner), Mel is
the dock office, Bo a shipwright."""

import re
import urllib.parse

import pytest

from conftest import item_for
from nova.following import following_of
from nova.hub import Denied, Invalid
from nova.web.server import App
from test_core_is_neutral import NEUTRAL, yard  # noqa: F401  (the boatyard, built once)
from test_dms_training import dms  # noqa: F401  (document control with its demo)


def as_(who):
    return {"cookie": f"nova_as={who}", "sec-fetch-site": "same-origin"}


def get(app, path, who="una"):
    code, head, body = app.handle("GET", path, as_(who), b"")
    return code, head, body.decode()


def post(app, path, who="una", **form):
    code, head, body = app.handle("POST", path, {**as_(who), "content-type": "application/x-www-form-urlencoded"},
                                  urllib.parse.urlencode(form).encode())
    return code, head, body.decode()


def notices(hub, who):
    return [n for n in hub.db.items.find({"kind": "notice", "assignee": who}, sort="n")]


def queued(hub, ids):
    """The estimate waiting on a shipwright, with no one holding it."""
    item = hub.engine.item(ids["items"][0])
    assert hub.engine.holder(item) is None and item["role"] == "shipwright"
    return item


# -------------------------------------------------------------------------------- work in the queue goes to a named person
def test_work_waiting_in_the_queue_is_given_to_a_named_person_by_whoever_may_reassign_it(yard):  # noqa: F811
    hub, ids = yard
    eng = hub.engine
    una, mel = hub.member("una"), hub.member("mel")
    item = queued(hub, ids)
    iid = item["id"]
    assert eng.may_reassign(una, item) and not eng.may_reassign(mel, item)
    with pytest.raises(Denied):
        eng.take_over(mel, iid, "I know a man", to="bo")
    with pytest.raises(Invalid):
        eng.take_over(una, iid, "", to="bo")                      # the one who gets it will read why
    with pytest.raises(Invalid):
        eng.take_over(una, iid, "back it goes", to="queue")       # it is in the queue already
    with pytest.raises(Invalid):
        eng.take_over(una, iid, "Mel can", to="mel")              # Mel could not do an estimate
    got = eng.take_over(una, iid, "Bo knows the pump", to="bo")
    assert got["assignee"] == "bo" and got["status"] == "open" and got["claimed_by"] is None
    told = [n["title"] for n in notices(hub, "bo")]
    assert any("Una Falk gave you" in t and "Bo knows the pump" in t for t in told)
    assert following_of(hub).is_following(hub.member("bo"), eng.run(item["run_id"])["record"])


def test_the_record_page_offers_to_give_queued_work_and_the_queue_only_to_work_someone_holds(yard):  # noqa: F811
    hub, ids = yard
    app = App(hub, dev=True)
    item = queued(hub, ids)
    ref = hub.engine.run(item["run_id"])["record"]
    page = get(app, app.record_href(ref))[2]
    assert "Give it to" in page and '<select name="to" required>' in page and "Back to the queue" not in page
    hub.engine.take_over(hub.member("una"), item["id"], "Bo has the boat", to="bo")
    held = get(app, app.record_href(ref))[2]
    assert "Move from Bo Zwicker to" in held and "Back to the queue (anyone who can)" in held


def test_taking_work_off_someone_and_back_to_the_queue_is_one_choice_among_the_people(yard):  # noqa: F811
    hub, ids = yard
    eng = hub.engine
    una = hub.member("una")
    item = queued(hub, ids)
    eng.take_over(una, item["id"], "Bo has it", to="bo")
    back = eng.take_over(una, item["id"], "Bo is away", to="queue")
    assert back["assignee"] is None and back["status"] == "open"


# -------------------------------------------------------------------------------- switching someone off
def _bo_holds_work(hub, ids):
    una, bo = hub.member("una"), hub.member("bo")
    hub._create_member(una, {"id": "cam", "kind": "person", "name": "Cam Rafuse", "roles": ["shipwright"]})
    item = queued(hub, ids)
    hub.engine.claim(bo, item["id"])
    return item["id"]


def test_switching_a_person_off_asks_who_takes_each_piece_of_their_work_and_the_queue_is_a_choice(yard):  # noqa: F811
    hub, ids = yard
    app = App(hub, dev=True)
    iid = _bo_holds_work(hub, ids)
    page = get(app, "/team/bo")[2]
    assert f'name="work:{iid}"' in page and "Give it to Cam Rafuse" in page and "Back to the queue (anyone who can)" in page
    assert "Give it to Mel Tanner" not in page                    # Mel could not do it
    code, _, text = post(app, "/team/bo/disable", reason="left the yard")
    assert code >= 400 and hub.member("bo")["status"] == "active"      # a choice is asked for each piece
    assert hub.engine.item(iid)["claimed_by"] == "bo"
    code, _, _ = post(app, "/team/bo/disable", reason="left the yard", **{f"work:{iid}": "cam"})
    assert code == 303 and hub.member("bo")["status"] == "disabled"
    got = hub.engine.item(iid)
    assert got["assignee"] == "cam" and got["claimed_by"] is None and got["status"] == "open"
    assert any("cannot do" in n["title"] and "it is yours" in n["title"] for n in notices(hub, "cam"))


def test_switching_a_person_off_over_the_api_sends_what_is_not_named_back_to_the_queue(yard):  # noqa: F811
    hub, ids = yard
    iid = _bo_holds_work(hub, ids)
    una = hub.member("una")
    with pytest.raises(Invalid):
        hub.set_status(una, "bo", "disabled", "left", work={iid: "mel"})       # Mel could not take it
    assert hub.member("bo")["status"] == "active"
    hub.set_status(una, "bo", "disabled", "left")
    got = hub.engine.item(iid)
    assert got["assignee"] is None and got["claimed_by"] is None and got["status"] == "open"


def test_history_reads_a_switch_off_as_one_and_tells_each_hand_off(yard):  # noqa: F811
    hub, ids = yard
    una = hub.member("una")
    iid = _bo_holds_work(hub, ids)
    ref = hub.engine.run(hub.engine.item(iid)["run_id"])["record"]
    hub.set_status(una, "bo", "disabled", "left the yard", work={iid: "cam"})
    lines = [ln for st in hub.record_journey(una, ref)["stages"] for ln in st["lines"] if ln["kind"] == "handover"]
    kinds = [ln["what"] for ln in lines]
    assert "claimed" in kinds and "switched-off" in kinds
    off = next(ln for ln in lines if ln["what"] == "switched-off")
    assert off["from"]["name"] == "Bo Zwicker" and off["to"]["name"] == "Cam Rafuse"
    app = App(hub, dev=True)
    said = get(app, f"{app.record_href(ref)}?tab=history")[2]
    assert "Bo Zwicker was switched off" in said and "went to Cam Rafuse" in said and "gave it back" not in said
    flat = " | ".join(r["text"] for r in hub.record_timeline(una, ref))
    assert "taken by Bo Zwicker" in flat and "when Bo Zwicker was switched off" in flat


def test_history_tells_a_reassignment_and_the_queue(yard):  # noqa: F811
    hub, ids = yard
    una = hub.member("una")
    item = queued(hub, ids)
    ref = hub.engine.run(item["run_id"])["record"]
    hub.engine.take_over(una, item["id"], "Bo has it", to="bo")
    hub.engine.take_over(una, item["id"], "Bo is away", to="queue")
    lines = [ln for st in hub.record_journey(una, ref)["stages"] for ln in st["lines"] if ln["kind"] == "handover"]
    given, back = [ln for ln in lines if ln["what"] == "reassigned"]
    assert given["from"] is None and given["to"]["name"] == "Bo Zwicker" and given["note"] == "Bo has it"
    assert back["from"]["name"] == "Bo Zwicker" and back["to"] is None
    app = App(hub, dev=True)
    said = get(app, f"{app.record_href(ref)}?tab=history")[2]
    assert "Una Falk gave" in said and "to Bo Zwicker" in said and "back to the queue" in said


# -------------------------------------------------------------------------------- the person given work is told
LOOP = '''id = "loop"
title = "Write and check"
record = "Holder"
[trigger]
starters = ["dock-office"]
[start]
to = "write"
[[state]]
id = "write"
[[state.work]]
id = "draft"
title = "Write it up"
kind = "task"
role = "shipwright"
assign_to = "bo"
[[state.work.fields]]
name = "text"
type = "text"
[[edge]]
id = "written"
from = "write"
to = "check"
[[state]]
id = "check"
[[state.work]]
id = "check-it"
title = "Check it"
kind = "gate"
role = "yard-lead"
signer = "person"
meaning = "I have checked it"
unsigned = ["back"]
[[edge]]
id = "ok"
from = "check"
to = "done"
[[edge]]
id = "back"
label = "Send it back"
from = "check"
to = "write"
[[state]]
id = "done"
'''


def _loop(hub):
    una, finn, mel = hub.member("una"), hub.member("finn"), hub.member("mel")
    p = hub.propose_workflow(una, LOOP, "write and check")
    hub.approve_workflow(finn, "loop", p["version"])
    holder = hub.records.search("Holder", limit=1)[0]["id"]
    return hub.engine.start(mel, "loop", record=f"Holder/{holder}"), f"Holder/{holder}"


def test_work_given_to_a_person_by_a_move_tells_them_who_gave_it_and_they_follow_the_record(yard):  # noqa: F811
    hub, _ = yard
    eng = hub.engine
    bo, una = hub.member("bo"), hub.member("una")
    run, ref = _loop(hub)
    assert not [n for n in notices(hub, "una") if "Check it" in n["title"]]
    eng.complete(bo, item_for(hub, run, "draft"), {"text": "Rudder fitted"}, assign={"loop/check-it": "una"})
    told = [n for n in notices(hub, "una") if "Check it" in n["title"]]
    assert len(told) == 1 and "Bo Zwicker gave you" in told[0]["title"]
    assert following_of(hub).is_following(una, ref)
    assert not [n for n in notices(hub, "bo") if "Check it" in n["title"]]          # not told of what they did themselves


def test_work_sent_back_comes_back_to_the_person_with_its_reason(yard):  # noqa: F811
    hub, _ = yard
    eng = hub.engine
    bo, una = hub.member("bo"), hub.member("una")
    run, _ref = _loop(hub)
    eng.complete(bo, item_for(hub, run, "draft"), {"text": "Rudder fitted"}, assign={"loop/check-it": "una"})
    eng.decide(una, item_for(hub, run, "check-it"), "back", "Name the hull number")
    told = [n["title"] for n in notices(hub, "bo") if "Write it up" in n["title"]]
    assert len(told) == 2 and "is yours to do" in told[0]       # the first time it was theirs, the second it came back
    assert "came back to you from Una Falk" in told[1] and "Name the hull number" in told[1]


def test_a_person_who_stopped_following_a_record_is_not_made_to_follow_it_again_by_work(yard):  # noqa: F811
    hub, _ = yard
    eng = hub.engine
    bo, una = hub.member("bo"), hub.member("una")
    run, ref = _loop(hub)
    following_of(hub).follow(una, ref)
    following_of(hub).unfollow(una, ref)
    eng.complete(bo, item_for(hub, run, "draft"), {"text": "Done"}, assign={"loop/check-it": "una"})
    assert not following_of(hub).is_following(una, ref)
    assert [n for n in notices(hub, "una") if "Check it" in n["title"]]             # still told


# -------------------------------------------------------------------------------- work opens on the record page
def test_every_link_to_work_opens_its_records_work_tab_with_that_work_expanded(yard):  # noqa: F811
    hub, ids = yard
    app = App(hub, dev=True)
    item = queued(hub, ids)
    run = hub.engine.run(item["run_id"])
    ref = run["record"]
    want = f"{app.record_href(ref)}?tab=work#work-{run['item']}"
    assert app.run_href(run) == want and app.run_href(run["id"]) == want
    code, head, _ = get(app, f"/items/{item['id']}", "bo")
    assert (code, head["Location"]) == (303, want)
    code, head, _ = get(app, f"/runs/{run['id']}", "bo")
    assert (code, head["Location"]) == (303, want)
    for path in ("/board", "/"):                                # a board's card and Your work's row point at the record
        page = get(app, path, "bo")[2]
        assert f'href="{want}"' in page.replace("&amp;", "&") or f"?tab=work#work-{run['item']}" in page, path
    tab = get(app, f"{app.record_href(ref)}?tab=work", "bo")[2]
    assert f'<details class="work-row" id="work-{run["item"]}">' in tab
    assert "Estimate the job" in tab and "Do it: it is at the top of this page" in tab


def test_an_item_page_that_stays_is_one_column_with_its_details_under_it(yard):  # noqa: F811
    hub, ids = yard
    item = queued(hub, ids)
    hub.engine.take_over(hub.member("una"), item["id"], "Bo has the boat", to="bo")
    notice = notices(hub, "bo")[-1]                              # a notice has no work page on a record: its own stays
    app = App(hub, dev=True)
    code, _, page = get(app, f"/items/{notice['id']}", "bo")
    assert code == 200 and 'class="issue wide"' in page and "Bo has the boat" in page


# -------------------------------------------------------------------------------- Home
def test_home_lists_the_records_a_person_follows_and_has_opened_lately(yard):  # noqa: F811
    hub, ids = yard
    app = App(hub, dev=True)
    mel = hub.member("mel")
    ref = f"Job/{ids['Job']}"
    page = get(app, "/", "mel")[2]
    assert "Records you lead or follow" not in page
    following_of(hub).follow(mel, ref)
    page = get(app, "/", "mel")[2]
    assert "Records you lead or follow" in page and "You follow it" in page and "Replace the bilge pump" in page
    get(app, app.record_href(f"Haulout/{ids['Haulout']}"), "mel")                  # opening one
    page = get(app, "/", "mel")[2]
    assert "<h2 id=\"home-recent\">Recent</h2>" in page


def test_a_new_organization_is_offered_a_get_set_up_card_and_the_yard_is_not(yard):  # noqa: F811
    hub, _ = yard
    app = App(hub, dev=True)
    assert "Get set up" not in get(app, "/", "una")[2]          # the yard has people, records and work
    assert app._get_set_up(hub.member("una")) == ""
    from conftest import snapshot_hub
    bare = snapshot_hub("work_handoff:bare", NEUTRAL, lambda h: h.install(NEUTRAL))
    for who in ("finn", "mel", "bo"):
        bare.db.members.set(who, {"status": "disabled"})
    page = get(App(bare, dev=True), "/", "una")[2]
    assert "Get set up" in page and 'href="/team/new"' in page
    assert app._get_set_up(hub.member("mel")) == ""             # and only whoever may set it up is shown it


# -------------------------------------------------------------------------------- one submit answers the task and moves
def test_sending_a_document_for_review_asks_what_changed_in_the_same_dialog_and_one_submit_does_both(dms):
    from conftest import M, make_doc
    from test_module_workflows import open_run
    hub = dms
    rana = M(hub, "rana")
    d = make_doc(hub, rana, {"title": "Mooring procedure", "body": "Tie up fore and aft.", "keeper": "rana"})
    ref = f"Document/{d['id']}"
    run = open_run(hub, "dms-document", ref)
    app = App(hub, dev=True)
    code, _, page = get(app, f"/records/Document/{d['id']}/move?to=review", "rana")
    assert code == 200 and 'name="task:note"' in page and "What changed" in page
    code, _, again = post(app, f"/records/Document/{d['id']}/move", "rana", to="review", _screen="1",
                        **{"task:note": "Fore and aft lines", "assign:dms-document/approve": "dr-amara"})
    assert code == 303, again
    assert hub.records.read("Document", d["id"])["status"] == "review"
    assert hub.engine.run(run["id"])["steps"]["revise"]["state"] == "done"
    assert hub.engine.run(run["id"])["ctx"]["revise"]["note"] == "Fore and aft lines"


def test_the_move_dialog_keeps_what_was_typed_when_a_pick_is_missing(dms):
    from conftest import M, make_doc
    from test_module_workflows import open_run
    hub = dms
    d = make_doc(hub, M(hub, "rana"), {"title": "Haul-out procedure", "body": "Chock the keel.", "keeper": "rana"})
    open_run(hub, "dms-document", f"Document/{d['id']}")
    app = App(hub, dev=True)
    code, _, page = post(app, f"/records/Document/{d['id']}/move", "rana", to="review", _screen="1", **{"task:note": "Chocks added"})
    assert code == 422 and "Chocks added" in page and 'name="assign:dms-document/approve"' in page
    assert hub.records.read("Document", d["id"])["status"] == "draft"

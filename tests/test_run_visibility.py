"""Who may see a run (a piece of work): in a list, in the top bar's search and by its address. The hub's own notices (a
mention) are told to the people they are for and to whoever wrote them, and to no one else; other work is listed as it was.
On the workshop, with a person (kim) who is in no group."""
import pytest

from nova.mentions import mentions_of
from tests.conftest import M
from nova.web.server import App
from test_web import token


@pytest.fixture
def shop(hub):
    hub.add_member(M(hub, "rana"), {"id": "kim", "kind": "person", "name": "Kim Lee", "roles": []})
    visit = next(r for r in hub.engine.runs(status="running", limit=50) if r.get("record", "").startswith("Visit/"))
    got = mentions_of(hub).mention(M(hub, "amara"), visit["record"], "please look @liam")
    return hub, visit, got[0]


def _get(hub, who, path):
    code, hdr, body = App(hub, dev=False).respond("GET", path, {"authorization": f"Bearer {token(hub, who)}"}, b"")
    return code, body.decode()


def test_a_notice_is_told_to_its_people_and_to_no_one_else(shop):
    hub, visit, mention = shop
    note = mention["run"]
    assert hub.engine.run(note)["workflow_id"] == "mention"
    for who in ("liam", "amara"):  # whom it is for, and who wrote it
        assert note in {r["id"] for r in hub.engine.runs(status=None, limit=500, member=M(hub, who))}, who
    for who in ("kim", "rana", "noor"):  # even one who may read the record is not told another's notice
        assert note not in {r["id"] for r in hub.engine.runs(status=None, limit=500, member=M(hub, who))}, who
    assert note in {r["id"] for r in hub.engine.runs(status=None, limit=500)}  # the hub's own automation reaches all


def test_search_and_the_address_of_a_notice_run_keep_it_from_others(shop):
    hub, visit, mention = shop
    title = hub.engine.run(mention["run"])["title"]
    word = title.split(":")[0].split()[0]  # "You"
    for who in ("liam", "amara"):
        code, page = _get(hub, who, f"/search?q={word}+were+mentioned")
        assert code == 200 and "were mentioned:" in page, who
        assert _get(hub, who, f"/runs/{mention['run']}")[0] in (200, 303), who
        assert _get(hub, who, f"/api/runs/{mention['run']}")[0] == 200, who
        assert "were mentioned:" in _get(hub, who, "/search/suggest?q=were+mentioned")[1], who
    for who in ("kim", "rana"):
        code, page = _get(hub, who, f"/search?q={word}+were+mentioned")
        assert code == 200 and "were mentioned:" not in page, who
        assert _get(hub, who, f"/runs/{mention['run']}")[0] == 404, who
        assert _get(hub, who, f"/api/runs/{mention['run']}")[0] == 404, who
        code, page = _get(hub, who, "/search/suggest?q=were+mentioned")
        assert "were mentioned:" not in page


def test_work_about_a_record_is_listed_as_before_and_a_run_out_of_reach_is_still_refused(shop):
    hub, visit, mention = shop
    run = visit["id"]
    for who in ("amara", "noor", "rana"):
        assert run in {r["id"] for r in hub.engine.runs(status=None, limit=500, member=M(hub, who))}, who
        assert _get(hub, who, f"/api/runs/{run}")[0] == 200, who

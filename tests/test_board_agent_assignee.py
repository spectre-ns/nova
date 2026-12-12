"""A board card for work an agent holds, or waits for an agent to take, shows that agent by name, as one a person holds
shows the person; the dashed "?" is for work no one in particular is waiting for."""
import re

from nova.web.server import App

ONLY_AGENT = "workshop-documentation-assistant"   # held by one agent alone
AGENT = "scribe-agent"
SEVERAL = "workshop-intake-coordinator"           # held by an agent and a person


def _title(avatar: str) -> str:
    return re.search(r'title="([^"]*)"', avatar).group(1)


def test_work_given_to_an_agent_shows_the_agent_not_a_question_mark(hub):
    avatar = App(hub, dev=False).holder_avatar({"status": "open", "assignee": AGENT, "role": ONLY_AGENT})
    assert "empty" not in avatar and "?" not in avatar and _title(avatar) == f"{hub.member(AGENT)['name']} (agent)"
    assert 'class="av agent"' in avatar


def test_work_waiting_for_a_role_held_by_one_agent_shows_that_agent(hub):
    avatar = App(hub, dev=False).holder_avatar({"status": "open", "role": ONLY_AGENT})
    assert 'class="av agent"' in avatar and "?" not in avatar and _title(avatar).startswith(hub.member(AGENT)["name"])


def test_work_waiting_for_a_role_people_may_hold_keeps_the_empty_avatar_that_says_what_it_waits_for(hub):
    app = App(hub, dev=False)
    avatar = app.holder_avatar({"status": "open", "role": SEVERAL})
    assert "av empty" in avatar and "?" in avatar and "Waiting for" in _title(avatar)
    assert "av empty" in app.holder_avatar({"status": "open", "role": None})

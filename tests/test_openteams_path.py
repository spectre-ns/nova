"""The OpenTeams overlay's whole path, on its demo: an epic, its stories, the pull
requests that follow them, their review and the epic's closing. No model and no network: the models are stand-ins and
GitHub is the module's own stand-in (``stand_in = true``).

What they rely on: the overlay loads with every module it names; the researcher (internet access, a role that only reads)
writes nothing and cannot make or move an issue; there is no separate planner agent; the demo has
pull requests in every state with their stories moved as GitHub's word says, and an epic one story from closing, which
closes by itself when the last is finished; and the review agent's run on the pull request with a review asked for ends
posted under the stand-in, with its findings in no record."""

import json

import pytest

from conftest import item_for, openteams_demo, quiet, openteams_full
from nova import definitions, mcp
from nova import pack as packmod
from nova import web_access
from nova.agents.runner import run_all_local

ETHAN, OLIVIA = "ethan", "olivia"
RESEARCHER, REVIEWER = "projects-researcher", "pr-reviewer"


@pytest.fixture
def team(monkeypatch):
    """OpenTeams as its demo leaves it (the same build as test_project_management's)."""
    return openteams_demo(monkeypatch)


def one(h, rtype, **where):
    """The one record of the type whose fields are these."""
    (rec,) = [r for r in h.records.search(rtype, limit=None) if all(r.get(k) == v for k, v in where.items())]
    return rec


def ref_of(rec):
    return f"{rec['resourceType']}/{rec['id']}"


def running(h, ref, *workflows):
    return [r for r in h.engine.runs(record=ref) if r["workflow_id"] in workflows and r["status"] == "running"]


def status(h, ref):
    return h.records.read(*ref.split("/", 1))["status"]


def standin(h, who):
    """The member answers with the test's stand-in model: the researcher and the reviewer name a hosted one."""
    h.db.members.set(who, {"profile": {**h.member(who)["profile"], "model": "standin"}})


# ----------------------------------------------------------------------------------------------- the overlay loads
def test_the_overlay_loads_with_every_module_it_requires_and_the_connector_it_attaches():
    p = packmod.load(openteams_full())  # the code runs: the review's rule on unread words reads the github connector's table
    assert [m.id for m in p.modules] == ["project-management", "dms", "crm"]
    assert [c.id for c in p.connectors] == ["github"] and p.connectors[0].module is not None
    assert hasattr(p.connectors[0].module, "demo_pulls")
    assert set(p.internet["agents"]) == {RESEARCHER, REVIEWER, "sbir-analyst"}
    assert RESEARCHER not in p.internet.get("only", {})   # the researcher has both web tools, search and fetch
    github = p.connector_settings["github"]
    assert github["stand_in"] is True and github["repo"][0]["project"] == "COMM"


def test_there_is_one_researcher_on_opus_and_no_planner_as_a_member_a_role_a_skill_a_model_or_a_web_agent():
    p = packmod.load(openteams_full())
    gone = "projects-planner"
    assert gone not in [m["id"] for m in p.members] and gone not in [r["id"] for r in p.roles]
    assert gone not in p.all_skills() and gone not in p.grants and gone not in p.internet["agents"]
    assert not [m for m in p.members if gone in (m.get("roles") or []) or gone in (m.get("profile") or {}).get("skills", [])]
    assert not [t for t in p.models["hosted"] if gone in t["agents"]]
    on = {a: t["models"][0] for t in p.models["hosted"] for a in t["agents"]}
    assert on == {a: "anthropic/claude-opus-5-5" for a in ("projects-researcher", "project-management-assistant", "pr-reviewer", "sbir-analyst")}
    (researcher,) = [m for m in p.members if m["id"] == RESEARCHER]
    assert researcher["profile"]["model"] == "anthropic/claude-opus-5-5" and researcher["sponsor"] == "jacob"
    assert researcher["roles"] == [RESEARCHER]
    assert p.grants[RESEARCHER] == {"read": ["project-management", "project-management-work", "directory", "relationships"]}


def test_each_agent_has_a_title_that_says_what_it_does_and_the_skills_name_the_buttons_by_their_labels():
    p = packmod.load(openteams_full())
    titles = {m["id"]: m.get("title") for m in p.members if m.get("kind") == "agent"}
    assert titles == {
        "project-management-assistant": "Triages issues and drafts stories, release notes and sprint summaries",
        "projects-agent": "Works the issues assigned to it",
        "projects-researcher": "Looks things up on the web and in Nova, plans work with you, and answers here",
        "pr-reviewer": "Reads a pull request you name and says what it found",
        "sbir-analyst": "Reviews each month's new SBIR topics against what the company has done, and drafts applications"}
    assert len(set(titles.values())) == len(titles)
    words = {k: v.instructions for k, v in p.all_skills().items()}
    assert 'choose "Comment on this pull request"' in words["pr-reviewer"] and '"Send to GitHub"' in words["pr-reviewer"]
    assert "Publish" not in words["projects-researcher"] and "wiki" not in words["projects-researcher"].lower()


def test_the_hub_has_the_modules_their_types_and_workflows(team):
    assert [m.id for m in team.pack.modules] == ["project-management", "dms", "crm"]
    assert [c.id for c in team.pack.connectors] == ["github"] and not team.connector_problems
    assert team.record_type("GitHubPullRequest") is not None
    for wid in ("github-follow", "github-review", "github-comment",
                "project-management-epic-close"):
        assert team.workflow(wid)[0].id == wid, wid
    # the two web agents hold the roles of the steps that read outside words, and the check of their workflows passes
    assert {"github-reviewer", "sbir-analyst"} <= team.web_roles()
    for wid in ("github-review",):
        assert web_access.checked(team, team.workflow(wid)[0]) == [], wid


def test_what_the_github_connector_adds_to_the_projects_types_and_views_came_with_the_install(team):
    """The overlay attaches github: its additions to Issue and to the epic view are in with the install, and the files
    on disk are the ones put into force, so every story takes its pull request's state."""
    assert team.record_type("Issue").field("github_state") and team.record_type("Story").field("github_state")
    titles = [w.get("title") for w in team.view("project-management-epic").widgets]
    # the widgets say what they list: issues by where their pull requests stand (a widget titled just "Pull requests" would
    # promise pull requests, and these list issues); the column that holds each state is headed Pull requests
    assert "Issues by pull request state" in titles and "Pull request state of each issue" in titles
    by_title = {w.get("title"): w for w in team.view("project-management-epic").widgets}
    assert by_title["Issues by pull request state"]["empty"] == "No pull requests yet."
    assert [c["label"] for c in by_title["Pull request state of each issue"]["columns"]] == ["Title", "Pull requests"]
    (status,) = team.connector_status()
    assert status["id"] == "github" and not status["changed"] and status["running"] and not status["problem"]
    for kind, did in (("type", "Issue"), ("view", "project-management-epic")):
        assert "github" in definitions.added_by(team._def_row(kind, did)["source"])
    assert not [n for n in team.db.notices.find({}) if "could not be written" in json.dumps(n, default=str)]


# ---------------------------------------------------------------------------------------- the researcher, planning
def test_the_researcher_is_a_web_agent_whose_role_only_reads_and_the_pack_is_the_record_of_it(team):
    agent = team.member(RESEARCHER)
    assert "direct_writes" not in agent["profile"] and agent["roles"] == [RESEARCHER]
    assert team.is_web_agent(agent) and not team.writes_directly(agent)
    assert team.may_read(agent, "Story")
    assert team.may_read(agent, "Organization")   # it keeps the reach it had: the client directory too
    for rtype in ("Story", "Epic"):
        assert not team.may_write(agent, rtype), rtype
    web_access.check_pack(team.pack)                                     # the web agents' check passes
    # no agent of the overlay writes directly
    assert [m["id"] for m in team.members("agent") if (m.get("profile") or {}).get("direct_writes")] == []
    assert agent["profile"]["skills"] == ["projects-researcher"]


def test_the_researcher_cannot_make_or_move_an_issue(team):
    """Over MCP it is given the reads of the work and no tool that writes; a call to one is refused."""
    researcher = team.member(RESEARCHER)
    names = {t["name"] for t in mcp.tools(team, "project-management", researcher)}
    assert names and all(n.startswith(("search_", "read_", "view_")) for n in names), names
    stories = len(team.records.search("Story", limit=None))
    created = team.db.events.count({"actor": RESEARCHER, "action": "record.created"})
    proj = one(team, "Project", code="PLAT")
    out = mcp.call_tool(team, "project-management", researcher, "create_story", {"title": "Sneaked in", "owned_by": ref_of(proj)})
    assert out["isError"] and "not one of the tools" in out["content"][0]["text"], out
    assert len(team.records.search("Story", limit=None)) == stories
    assert team.db.events.count({"actor": RESEARCHER, "action": "record.created"}) == created


def test_the_researcher_writes_nothing(team, monkeypatch):
    monkeypatch.setenv(web_access.ENV, "1")
    researcher = team.member(RESEARCHER)
    assert researcher["roles"] == [RESEARCHER] and team.is_web_agent(researcher)
    assert not (researcher["profile"].get("direct_writes")) and not team.may_write(researcher, "Story")
    assert team.may_read(researcher, "Story")   # it reads the work


# -------------------------------------------------------------------------------- the pull requests and the stories
REPO = "sandpiper-demo/sandpiper"


def pulls(h):
    return {r["number"]: r for r in h.records.search("GitHubPullRequest", limit=None)}


def story(h, title):
    return one(h, "Story", title=title)


def under(h, epic):
    """The stories directly under an epic."""
    return [r for r in h.records.search("Story", limit=None) if (r.get("owned_by") or {}).get("reference") == ref_of(epic)]


# the stand-in's pull requests, in the order the demo names the stories for them: number, the story's title, how the pull
# request stands (state, review, checks), the story's GitHub state and its own state once the follow table has moved it
# (a simple project: no In review)
SCENARIOS = [
    (101, "Add a global --quiet flag", ("draft", "none", "none"), "draft", "in-progress"),
    (102, "Colour the error messages", ("open", "requested", "passing"), "review-requested", "in-progress"),
    (103, "Read settings from a config file", ("open", "changes-requested", "passing"), "changes-requested",
     "in-progress"),
    (104, "Complete flags in the shell", ("open", "approved", "passing"), "approved", "in-progress"),
    (105, "Print the version in the help text", ("merged", "approved", "passing"), "merged", "done"),
    (106, "Warn about deprecated flags", ("open", "none", "failing"), "open", "in-progress"),
    (107, "Rewrite the parser by hand", ("closed", "none", "passing"), "closed", "todo"),
]


@pytest.mark.parametrize("number,title,says,github_state,story_state", SCENARIOS)
def test_each_pull_request_is_in_its_state_and_its_story_has_moved_as_the_follow_table_says(
        team, number, title, says, github_state, story_state):
    pr = pulls(team)[number]
    assert (pr["state"], pr["review"], pr["checks"]) == says
    assert pr["repo"] == REPO and pr["project"]["reference"] == ref_of(one(team, "Project", code="COMM"))
    s = story(team, title)
    assert [x["reference"] if isinstance(x, dict) else x for x in pr["stories"]] == [ref_of(s)]
    assert s["github_state"] == github_state and s["status"] == story_state


def test_the_stories_follow_their_pull_requests_and_the_ones_no_pull_request_names_are_left_alone(team):
    assert sorted(pulls(team)) == list(range(101, 108))
    # the author of a pull request is the one who has the story: its login is mapped to a member
    assert story(team, "Add a global --quiet flag")["assignee"] == ETHAN
    assert story(team, "Complete flags in the shell")["assignee"] == OLIVIA
    # a story no pull request names is not touched
    quiet_one = story(team, "Measure start-up time")
    assert quiet_one["status"] == "todo" and quiet_one.get("github_state") in (None, "none")
    # what needs a person (the one closed without merging) is told to the project lead, not forced
    notes = [i for i in team.db.items.find({"kind": "notice", "assignee": OLIVIA})]
    assert len(notes) >= 1
    assert team.track.verify()["ok"]


# the one story the demo keeps out of step with its pull request on purpose, to show the lead's notice: it is still To do,
# and its pull request was closed without merging (its description says so)
ON_PURPOSE = {"Rewrite the parser by hand"}


def test_every_pull_request_the_demo_makes_agrees_with_the_story_it_names_but_the_one_kept_to_show_a_notice(team):
    out_of_step = set()
    for pr in team.records.search("GitHubPullRequest", limit=None):
        for x in pr["stories"]:
            s = team.records.read(*(x["reference"] if isinstance(x, dict) else x).split("/", 1))
            fits = {"done": pr["state"] == "merged",
                    "in-review": pr["state"] == "open" and pr["review"] == "requested",
                    "in-progress": pr["state"] in ("open", "draft"),
                    "todo": False}[s["status"]]
            if not fits:
                out_of_step.add(s["title"])
                assert (s["status"], pr["state"]) == ("todo", "closed"), (s["title"], s["status"], pr["state"])
    assert out_of_step == ON_PURPOSE
    assert "closed without merging" in story(team, "Rewrite the parser by hand")["description"]
    for s in team.records.search("Story", limit=None):   # and no story still to do or done is shown a pull request open
        if s["status"] in ("todo", "done"):
            assert s.get("github_state") not in ("open", "draft", "review-requested", "changes-requested", "approved"), s["title"]


def test_the_epic_of_the_pull_requests_has_nine_stories_and_is_still_open(team):
    epic = one(team, "Epic", title="Command line tool 4.0")
    assert epic["status"] == "in-progress"
    below = under(team, epic)
    assert len(below) == 9 and sum(r["points"] for r in below) == 26
    assert sorted(r["status"] for r in below).count("done") == 2


# ----------------------------------------------------------------------------------------------------- the closing
def test_finishing_the_last_story_of_the_nearly_done_epic_closes_the_epic_by_itself(team):
    epic = one(team, "Epic", title="Finish the plugin guide")
    ref = ref_of(epic)
    below = under(team, epic)
    assert sorted(r["status"] for r in below) == ["done", "done", "in-progress"] and epic["status"] == "in-progress"
    last = next(r for r in below if r["status"] == "in-progress")
    assert last["title"] == "Proofread the whole guide"
    (run,) = running(team, ref_of(last), "project-management-simple")
    team.engine.complete(team.member(last["assignee"]), item_for(team, run, "work"),
                         {"outcome": "finished", "note": "Read it end to end."})
    assert status(team, ref_of(last)) == "done" and status(team, ref) == "done"
    assert [r["status"] for r in team.engine.runs(record=ref) if r["workflow_id"] == "project-management-epic"] == ["completed"]
    assert team.track.verify()["ok"]


def test_the_other_epics_keep_their_open_work_and_stay_open(team):
    for title, where in (("Command line tool 4.0", "in-progress"),
                         ("Migrate the reporting stack", "reviewing-stories"), ("Self-service environments", "in-progress")):
        assert status(team, ref_of(one(team, "Epic", title=title))) == where, title
    lake = one(team, "Epic", title="Migrate the reporting stack")  # drafted, and the lead's to make the stories
    assert lake["breakdown"] and len(lake["breakdown"]) == 2
    assert not one_epic_with_rows_in_progress(team)


def one_epic_with_rows_in_progress(h):
    """An epic that is in progress with Draft stories still on it: there must be none."""
    return [e for e in h.records.search("Epic", limit=None) if e["status"] == "in-progress" and e.get("breakdown")]


# -------------------------------------------------------------------------------------------- the review agent's run
def test_the_review_agents_run_on_the_pull_request_with_a_review_asked_for_ends_posted_under_the_stand_in(team):
    pr = pulls(team)[102]
    ref = ref_of(pr)
    (run,) = running(team, ref, "github-review")
    assert team.db.items.get(item_for(team, run, "review"))["role"] == "github-reviewer"
    # only the pull request with a review asked for, in the repository that opted in, has a run: not the draft, not the
    # one already approved, not the merged or the closed
    assert [n for n, r in pulls(team).items() if running(team, ref_of(r), "github-review")] == [102]
    standin(team, REVIEWER)
    run_all_local(team, log=quiet)
    assert team.engine.run(run["id"])["status"] != "running"
    got = team.records.read("GitHubPullRequest", pr["id"])
    assert got["reviews"] == 1 and not got.get("review_wanted")           # posted once, under the stand-in
    # nothing left Nova, and what the agent found is written into no record but the demo's: the comment kept on the pull
    # request, as it would have been posted, marked not sent
    kept = [r for r in team.db.records.find({}) if "Demo review" in json.dumps(r["data"], default=str)]
    assert [r["id"] for r in kept] == [pr["id"]]
    row = [c for c in got["comments_sent"] if "Demo review" in c["text"]][0]
    assert row["sent"] is False and row["note"] == "Review agent: Not sent: GitHub is not connected here."
    assert team.track.verify()["ok"]
    # the agent that did it holds no write and no direct writes
    reviewer = team.member(REVIEWER)
    assert team.is_web_agent(reviewer) and not team.writes_directly(reviewer)


def test_the_reviewer_is_given_githubs_read_only_tools_and_the_researcher_the_web_and_none_of_them(team, monkeypatch):
    monkeypatch.setenv(web_access.ENV, "1")
    web_access.forget_tools()
    server = next(s for s in team.pack.internet["mcp"] if s["id"] == "github")
    assert server["agents"] == [REVIEWER] and server["auth_env"] == "GITHUB_READ_TOKEN"
    assert server["tools"] and not [t for t in server["tools"] if not t.startswith("get_") or any(w in t for w in (
        "create", "merge", "comment", "update", "add", "delete"))]
    monkeypatch.setattr(web_access, "_outside_tools",
                        lambda srv: [{"name": t, "description": t} for t in srv["tools"] + ["add_issue_comment"]])
    names = {t["name"] for t in web_access.internet_tools(team, team.member(REVIEWER))}
    assert {f"mcp_github_{t}" for t in server["tools"]} <= names and "mcp_github_add_issue_comment" not in names
    # the researcher has the web and, through its own server on the same read token, GitHub's tools that read code and
    # nothing of the reviewer's pull request tools
    code = next(s for s in team.pack.internet["mcp"] if s["id"] == "github-code")
    assert code["agents"] == [RESEARCHER] and code["auth_env"] == "GITHUB_READ_TOKEN"
    monkeypatch.setattr(web_access, "_outside_tools",
                        lambda srv: [{"name": t, "description": t} for t in srv["tools"] + ["create_or_update_file"]])
    got = {t["name"] for t in web_access.internet_tools(team, team.member(RESEARCHER))}
    assert got == {"web_search", "web_fetch"} | {f"mcp_github_code_{t}" for t in code["tools"]}
    assert "mcp_github_code_create_or_update_file" not in got and not {n for n in got if n.startswith("mcp_github_get_")}
    # whichever it is given, MCP offers the reviewer nothing that writes in Nova
    for server in ("project-management",):
        assert not [t["name"] for t in mcp.tools(team, server, team.member(REVIEWER))
                    if t["name"].startswith(("create_", "update_", "move_"))]

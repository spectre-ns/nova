"""The OpenTeams overlay's whole path, on its demo: research or a plan kept as a wiki page, an epic, its stories, the pull
requests that follow them, their review and the epic's closing. No model and no network: the models are stand-ins and
GitHub is the module's own stand-in (``stand_in = true``).

What they rely on: the overlay loads with every module it names; the researcher (internet access, a role that only reads)
writes nothing and cannot make or move an issue or make or publish a page; there is no separate planner agent; an agent that writes directly (a
test's own) changes a page only while it is a draft; the researcher holds the role of the research step; the demo has a
researcher's kept answer, the researcher's plan, an epic planned from it with its breakdown waiting, a question waiting for research,
pull requests in every state with their stories moved as GitHub's word says, and an epic one story from closing, which
closes by itself when the last is finished; and the review agent's run on the pull request with a review asked for ends
posted under the stand-in, with its findings in no record."""

import json

import pytest

from conftest import a_space, item_for, openteams_demo, quiet, openteams_full
from nova import definitions, keep, mcp
from nova import pack as packmod
from nova import web_access
from nova.agents.runner import run_all_local
from nova.models import ModelGateway
from nova.web.server import App

ETHAN, OLIVIA, SOPHIE = "ethan", "olivia", "sophie"
RESEARCHER, REVIEWER = "projects-researcher", "pr-reviewer"
WRITER = "page-writer"   # a test's own agent that writes directly (no agent of the overlay does)
PLAN = "Plan: faster plugin loading"
RESEARCH = "How other libraries load plugins"
QUESTION = "Which licences do plugin authors usually choose?"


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
    assert [m.id for m in p.modules] == ["wiki", "project-management", "dms", "crm"]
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
    assert sorted(researcher["roles"]) == sorted([RESEARCHER, "project-management-researcher"])
    assert p.grants[RESEARCHER] == {"read": ["project-management", "project-management-work", "wiki", "directory", "relationships"]}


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
    assert 'with Publish on the page' in words["projects-researcher"]
    assert '"Plan an epic from this page"' in words["projects-researcher"]


def test_the_hub_has_the_modules_their_types_and_workflows(team):
    assert [m.id for m in team.pack.modules] == ["wiki", "project-management", "dms", "crm"]
    assert [c.id for c in team.pack.connectors] == ["github"] and not team.connector_problems
    assert team.record_type("GitHubPullRequest") is not None
    for wid in ("project-management-epic-plan", "project-management-research-page", "github-follow", "github-review", "github-comment",
                "project-management-epic-close"):
        assert team.workflow(wid)[0].id == wid, wid
    # the two web agents hold the roles of the steps that read outside words, and the check of their workflows passes
    assert {"project-management-researcher", "github-reviewer", "sbir-analyst"} <= team.web_roles()
    for wid in ("project-management-research-page", "github-review"):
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
    assert "direct_writes" not in agent["profile"] and sorted(agent["roles"]) == sorted([RESEARCHER, "project-management-researcher"])
    assert team.is_web_agent(agent) and not team.writes_directly(agent)
    assert team.may_read(agent, "WikiPage") and team.may_read(agent, "Story")
    assert team.may_read(agent, "Organization")   # it keeps the reach it had: the client directory too
    for rtype in ("WikiPage", "Story", "Epic"):
        assert not team.may_write(agent, rtype), rtype
    assert not team.can(agent, "starter", "workflow:project-management-epic-plan")   # it plans the page; a lead plans the epic
    web_access.check_pack(team.pack)                                     # the web agents' check passes
    # no agent of the overlay writes directly
    assert [m["id"] for m in team.members("agent") if (m.get("profile") or {}).get("direct_writes")] == []
    assert agent["profile"]["skills"] == ["projects-researcher", "project-management-research"]


def test_the_researcher_cannot_make_or_move_an_issue_nor_make_or_publish_a_page(team):
    """Over MCP it is given the reads of the wiki and of the work and no tool that writes; a call to one is refused."""
    researcher = team.member(RESEARCHER)
    for server in ("wiki", "project-management"):
        names = {t["name"] for t in mcp.tools(team, server, researcher)}
        assert names and all(n.startswith(("search_", "read_", "view_")) for n in names), (server, names)
    assert {"search_wikipage", "read_wikipage"} <= {t["name"] for t in mcp.tools(team, "wiki", researcher)}
    stories, pages = len(team.records.search("Story", limit=None)), len(team.records.search("WikiPage", limit=None))
    created = team.db.events.count({"actor": RESEARCHER, "action": "record.created"})
    draft = ref_of(one(team, "WikiPage", title=RESEARCH))
    proj = one(team, "Project", code="PLAT")
    for server, tool, args in (("project-management", "create_story", {"title": "Sneaked in", "owned_by": ref_of(proj)}),
                               ("wiki", "create_wikipage", {"title": "Sneaked", "keeper": ETHAN}),
                               ("wiki", "move_wikipage", {"id": draft.split("/")[1], "version": "1", "to": "published"}),
                               ("wiki", "update_wikipage", {"id": draft.split("/")[1], "version": "1", "title": "Changed"})):
        out = mcp.call_tool(team, server, researcher, tool, args)
        assert out["isError"] and "not one of the tools" in out["content"][0]["text"], (tool, out)
    assert len(team.records.search("Story", limit=None)) == stories
    assert len(team.records.search("WikiPage", limit=None)) == pages and status(team, draft) == "draft"
    assert team.db.events.count({"actor": RESEARCHER, "action": "record.created"}) == created


@pytest.fixture
def writer(team):
    """The demo with an agent that writes directly, a test's own (no agent of the overlay does): it edits the wiki and
    its approved profile lets it write without a step, so the core's rule holds it (``mcp.left_its_start``)."""
    team._create_member(team.member(SOPHIE), {
        "id": WRITER, "kind": "agent", "name": "Page writer", "sponsor": SOPHIE, "roles": ["team-member", "wiki-editor"],
        "profile": {"model": "standin", "direct_writes": True}})
    assert team.writes_directly(team.member(WRITER)) and team.may_write(team.member(WRITER), "WikiPage")
    return team


def _writer_says(h, *calls):
    """The writing agent's calls over MCP (the wiki server), each as ``(tool, args)``: what each came back with."""
    return [mcp.call_tool(h, "wiki", h.member(WRITER), tool, args) for tool, args in calls]


def _said(out):
    return out["content"][0]["text"]


def _page(h, ref):
    return {k: v for k, v in h.records.read(*ref.split("/", 1)).items() if k != "meta"}


def test_an_agent_that_writes_directly_makes_a_draft_and_changes_it_while_it_is_a_draft(writer):
    """Rule: an agent that writes directly writes a record only at its start: it makes a wiki page, a draft, and changes
    its title, text, parent and labels while it is a draft."""
    team = writer
    home = ref_of(one(team, "WikiPage", title=RESEARCH))
    made, = _writer_says(team, ("create_wikipage", {
        "title": "Plan: search", "body": "## Goal\n\nFind things.", "keeper": ETHAN, "owned_by": a_space(team)}))
    assert not made["isError"], _said(made)
    ref = made["structuredContent"]["ref"]
    version = made["structuredContent"]["version"]
    changed, = _writer_says(team, ("update_wikipage", {
        "id": ref.split("/")[1], "version": version, "title": "Plan: faster search",
        "body": "## Goal\n\nFind things quickly.", "labels": ["plan"]}))
    assert not changed["isError"], _said(changed)
    page = _page(team, ref)
    assert page["status"] == "draft" and page["title"] == "Plan: faster search" and page["labels"] == ["plan"]
    assert page["body"].endswith("quickly.") and page["keeper"] == ETHAN
    assert team.db.events.exists({"subject": ref, "action": "record.updated", "actor": WRITER})
    assert team.track.verify()["ok"] and home


def _published(h):
    return next(r for r in h.records.search("WikiPage", limit=None) if r.get("status") == "published")


def test_an_agent_that_writes_directly_changes_nothing_of_a_page_that_is_published_flagged_or_archived(writer):
    """Rule: an agent that writes directly changes a record only while it is at its start, whatever fields it names: a
    published page's title, text, parent, owner and labels are refused in words, and so is a page a person has flagged
    as out of date or archived. The page is as it was, and nothing is on the track as changed."""
    team = writer
    sophie = team.member(SOPHIE)
    pub = ref_of(_published(team))
    archived = ref_of(one(team, "WikiPage", title=RESEARCH))
    team.update_record(sophie, archived, {"status": "archived"})   # a person's move
    flagged = ref_of(next(r for r in team.records.search("WikiPage", limit=None)
                          if r["status"] == "published" and ref_of(r) != pub))
    team.update_record(sophie, flagged, {"status": "needs-check"})
    for ref, word in ((pub, "published"), (flagged, "needs a check"), (archived, "archived")):
        before = _page(team, ref)
        version = team.records.read(*ref.split("/", 1))["meta"]["versionId"]
        lines = _writer_says(team, *[("update_wikipage", {"id": ref.split("/")[1], "version": version, **f}) for f in (
            {"title": "Changed"}, {"body": "Rewritten by a stranger's words."}, {"parent": archived},
            {"keeper": ETHAN}, {"labels": ["x"]})])
        assert all(m["isError"] for m in lines), lines
        assert all(f"a wiki page that is {word} is a person's to change" in _said(m) for m in lines), _said(lines[0])
        assert "Ask a person to make the change" in _said(lines[0])
        assert _page(team, ref) == before
        assert not team.db.events.exists({"subject": ref, "action": "record.updated", "actor": WRITER})


def test_an_agent_that_writes_directly_cannot_publish_archive_flag_or_restore_a_page_and_has_no_move(writer):
    """Rule: no move is offered to an agent that writes directly, so a call to one is refused as no tool it was given;
    the state is no field either. Over MCP the move tool is not its own to use. A person keeps every move."""
    team = writer
    draft = ref_of(one(team, "WikiPage", title=RESEARCH))
    pub = _published(team)
    tools = {t["name"]: t for t in mcp.tools(team, "wiki", team.member(WRITER))}
    assert "move_wikipage" not in tools and "status" not in tools["update_wikipage"]["inputSchema"]["properties"]
    rt = team.record_type("WikiPage")
    assert mcp.moves_for(rt, team.member(WRITER)) == [] and mcp.moves_for(rt, team.member(ETHAN))
    for ref, to in ((draft, "published"), (draft, "archived"), (ref_of(pub), "needs-check"), (ref_of(pub), "archived")):
        before = _page(team, ref)
        move, = _writer_says(team, ("move_wikipage", {"id": ref.split("/")[1], "version": "1", "to": to}))
        assert move["isError"] and "not one of the tools" in _said(move)
        assert _page(team, ref) == before
    version = team.records.read(*draft.split("/", 1))["meta"]["versionId"]
    out = mcp.call_tool(team, "wiki", team.member(WRITER), "move_wikipage", {"id": draft.split("/")[1],
                                                                            "version": version, "to": "archived"})
    assert out["isError"] and "not one of the tools" in out["content"][0]["text"]
    with pytest.raises(mcp.Refused, match="a person moves a wiki page on, never an agent"):   # and if it were reached
        mcp._run(team, "wiki", team.member(WRITER), "move", "WikiPage",
                 {"id": draft.split("/")[1], "version": version, "to": "archived"}, 0, "test")
    assert status(team, draft) == "draft"


def test_a_person_still_moves_and_edits_the_pages_an_agent_that_writes_directly_may_not(team):
    sophie = team.member(SOPHIE)
    ref = ref_of(_published(team))
    team.update_record(sophie, ref, {"body": "A person rewrote it."})
    assert _page(team, ref)["body"] == "A person rewrote it."
    team.update_record(sophie, ref, {"status": "archived"})
    assert _page(team, ref)["status"] == "archived"


# --------------------------------------------------------------------------------------------------- the researcher
def test_the_researcher_writes_nothing_and_holds_the_role_of_the_research_step(team, monkeypatch):
    monkeypatch.setenv(web_access.ENV, "1")
    researcher = team.member(RESEARCHER)
    assert sorted(researcher["roles"]) == sorted([RESEARCHER, "project-management-researcher"]) and team.is_web_agent(researcher)
    assert not (researcher["profile"].get("direct_writes")) and not team.may_write(researcher, "WikiPage")
    assert team.may_read(researcher, "Story") and team.may_read(researcher, "WikiPage")   # it reads the work and the wiki
    # asked to make a page, it is given no tool to: the call is refused and nothing is made
    pages = len(team.records.search("WikiPage", limit=None))
    out = mcp.call_tool(team, "wiki", researcher, "create_wikipage", {"title": "Sneaked", "keeper": ETHAN})
    assert out["isError"] and len(team.records.search("WikiPage", limit=None)) == pages
    # an editor asks for research on the empty question page: the step waits for the role it holds
    question = ref_of(one(team, "WikiPage", title=QUESTION))
    assert "/start/project-management-research-page" in App(team, dev=False).start_buttons(team.member(ETHAN), "WikiPage", question)
    run = team.engine.start(team.member(ETHAN), "project-management-research-page", record=question,
                            inputs={"question": "Which licences do plugin authors usually choose?"})
    row = team.db.items.get(item_for(team, run, "draft"))
    assert row["role"] == "project-management-researcher" and row["status"] == "open"
    # nothing is on the page until the person who asked keeps the draft
    assert not team.records.read(*question.split("/", 1)).get("body")


# ------------------------------------------------------------------------------------------------ the demo's pages
def test_the_demo_has_a_researchers_kept_answer_as_a_draft_page(team):
    page = one(team, "WikiPage", title=RESEARCH)
    assert page["status"] == "draft" and page["keeper"] in {m["id"] for m in team.members("person")}
    body = page["body"]
    assert body.startswith("> Kept from a conversation with Project researcher agent on ")
    assert "check what it says before you rely on it" in body        # it read the web
    assert body.count("https://") == 3 and "## Sources" in body
    assert "docs.example.org/plugins/entry-points" in body
    assert (page["parent"] or {}).get("reference") == ref_of(one(team, "WikiPage", title="Delivery handbook"))


def test_the_demo_has_the_researchers_plan_kept_by_the_lead_from_its_answer(team):
    page = one(team, "WikiPage", title=PLAN)
    # kept as a draft in the lead's name; she, its owner, published it before planning the epic from it
    assert page["status"] == "published" and page["keeper"] == OLIVIA
    assert [e["actor"] for e in team.db.events.find({"subject": ref_of(page), "action": "record.created"})] == [OLIVIA]
    mark = team.records.read("WikiPage", page["id"])["meta"]["kept"]
    assert mark["by"] == RESEARCHER and mark["outside"] is True              # kept from the researcher, after the web
    assert page["body"].startswith("> Kept from a conversation with Project researcher agent on ")
    assert keep.CHECK_WORDS in page["body"] and "# Plan" not in page["body"]
    for heading in ("Goal", "Design", "Stages", "Out of scope", "Risks", "Open questions", "Verification", "Sources"):
        assert f"## {heading}" in page["body"], heading
    assert "### Stage 1: " in page["body"] and page["body"].count("https://docs.example.org/plugins/entry-points") == 2
    research = one(team, "WikiPage", title=RESEARCH)
    assert f"[[{team.key_of(ref_of(research))}]]" in page["body"]     # the page it read, named as a link


def test_the_demo_has_an_empty_question_ready_for_research(team):
    page = one(team, "WikiPage", title=QUESTION)
    assert page["status"] == "draft" and not page.get("body")
    app = App(team, dev=False)
    assert "/start/project-management-research-page" in app.start_buttons(team.member(ETHAN), "WikiPage", ref_of(page))
    assert "/start/project-management-research-page" not in app.start_buttons(team.member(ETHAN), "WikiPage",
                                                                ref_of(one(team, "WikiPage", title=PLAN)))


def test_the_epic_planned_from_the_plan_names_it_and_is_in_drafting_stories_for_the_assistant(team):
    plan = ref_of(one(team, "WikiPage", title=PLAN))
    epic = one(team, "Epic", title="Faster plugin loading")
    ref = ref_of(epic)
    assert epic["source"]["reference"] == plan and epic["reporter"] == OLIVIA
    assert epic["owned_by"]["reference"] == ref_of(one(team, "Project", code="COMM"))
    assert epic["status"] == "drafting-stories"
    (run,) = running(team, ref, "project-management-epic")
    row = team.db.items.get(item_for(team, run, "draft"))
    assert row["role"] == "project-management-assistant" and row["status"] == "open"
    # the assistant drafts it from the page; nothing is made until the lead makes the stories
    stories = len(team.records.search("Story", limit=None))
    run_all_local(team, ModelGateway(team, scripted=True), log=quiet)  # the assistant is on hosted Claude
    assert len(team.records.search("Story", limit=None)) == stories
    (run,) = running(team, ref, "project-management-epic")      # drafted, so the epic is in Reviewing stories: the lead's turn
    assert team.db.items.get(item_for(team, run, "review"))["role"] == "project-management-lead"
    got = team.records.read("Epic", epic["id"])
    assert got["breakdown"] and got["status"] == "reviewing-stories"
    assert team.track.verify()["ok"]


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
    for title, where in (("Faster plugin loading", "drafting-stories"), ("Command line tool 4.0", "in-progress"),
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
    for server in ("wiki", "project-management"):
        assert not [t["name"] for t in mcp.tools(team, server, team.member(REVIEWER))
                    if t["name"].startswith(("create_", "update_", "move_"))]

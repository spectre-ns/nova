"""A web agent (an agent that reads the web) is shown the reads of Nova's own MCP server and no write, and a call by name
to one it is not shown is refused in words, whoever lists it. The agent is OpenTeams' SBIR analyst on its demo; the
tool is the core server's own inbox, which a person is shown and a web agent is not."""

from conftest import M
from nova import mcp, web_access
from test_internet_isolation import WEB, own_events, team  # noqa: F401 - a fixture


def ask(h, who, name):
    return mcp.handle(h, "core", M(h, who), {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                             "params": {"name": name, "arguments": {}}})[0]


def test_a_tool_a_person_has_and_a_web_agent_has_not_is_refused_to_the_agent_as_a_result_and_a_name_that_is_none_is_an_error(
        team):
    h = team
    person = {t["name"] for t in mcp.tools(h, "core", M(h, "priya"))}
    web = {t["name"] for t in mcp.tools(h, "core", M(h, WEB))}
    assert "list_inbox" in person and "list_inbox" not in web
    assert not ask(h, "priya", "list_inbox").get("error")  # the control: a person is given it
    said = ask(h, WEB, "list_inbox")  # it exists, for someone else: told so, as the result of the call
    assert "error" not in said and said["result"]["isError"] is True
    assert "list_inbox is not one of the tools" in said["result"]["content"][0]["text"]
    gone = ask(h, WEB, "no_such_tool")  # it does not exist at all: the protocol's own error
    assert gone["error"]["code"] == mcp.INVALID_PARAMS and gone["error"]["message"] == "Unknown tool: no_such_tool"
    assert ask(h, "priya", "no_such_tool")["error"]["message"] == "Unknown tool: no_such_tool"


def test_a_web_agent_handed_a_list_that_has_a_write_in_it_is_still_refused_it_in_words_and_it_is_on_the_track(team):
    """Whatever listed the tool (a caller in the hub that uses the tools, with a list it made for someone else): the
    call runs only if it reads (``mcp._run``)."""
    h = team
    web, ts = M(h, WEB), mcp.tools(h, "core", M(h, "priya"))
    assert any(t["name"] == "list_inbox" and t["_call"][0] not in web_access.READ_CALLS for t in ts)
    out = mcp.call_tool(h, "core", web, "list_inbox", {}, ts=ts)
    assert out["isError"] is True and out["structuredContent"]["error"] == "denied"
    text = out["content"][0]["text"]
    assert text.startswith(f"{web['name']} may not use this tool: ") and web_access.WHY in text
    (refusal,) = [e for e in own_events(h, WEB) if e["action"] == "mcp.refused"]
    assert refusal["data"]["tool"] == "list_inbox" and web_access.WHY in refusal["data"]["reason"]
    assert not mcp.call_tool(h, "core", M(h, "priya"), "list_inbox", {}, ts=ts)["isError"]

"""The track says each event, and a condition, in words (``App._events``, ``_event_words``, ``_event_on``, ``cond_words``):
an event with no subject is on nothing, a list an event went over is named by its field's label, a value that is a
dictionary inside a dictionary says nothing, and a step that goes over a list of a record's references is conditioned in
the words of each one's type. Walked on the trail outfitter (tests/packs/flows) for the track and on the repair workshop
(tests/packs/workshop) for the condition."""

import html
import re
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import M, snapshot_hub
from nova.web.server import App, cond_words, make_handler
from test_web import call, token

FLOWS = str(Path(__file__).parent / "packs" / "flows")


@pytest.fixture
def firm(monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    return snapshot_hub("flow-details:outfitter", FLOWS, lambda h: h.install(FLOWS))


@pytest.fixture
def web(firm):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(firm, dev=False)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def _row(page: str, seq: int) -> str:
    """The cells of the track's row of one event, as the words a reader reads."""
    row = page.split(f'<a href="/track/{seq}">', 1)[1].split("</tr>", 1)[0].split("<details>", 1)[0]
    return html.unescape(row)


def test_an_event_of_no_subject_is_on_nothing_and_one_over_a_list_names_the_list_by_its_label(firm, web):
    lee = M(firm, "lee")
    trip = f"Trip/{firm.create_record(lee, 'Trip', {'title': 'Ridge walk'})['id']}"
    (run,) = firm.engine.runs(record=trip)
    bare = firm.track.append(lee, "outing.noted", data={"plain": "kept"})
    walked = firm.track.append(lee, "outing.noted", trip, run_id=run["id"],
                               data={"for_each": "{{record.legs}}", "nested": {"inner": {"deep": "too deep"}}})
    page = call(web, "GET", "/track", token(firm, "lee"))[1]
    cells = re.findall(r"<td[^>]*>(.*?)</td>", page.split(f'<a href="/track/{bare}">', 1)[1].split("</tr>", 1)[0], flags=re.S)
    assert cells[3] == "" and "Plain" in cells[-1] and "kept" in cells[-1]            # (on) nothing; (words) its data
    row = _row(page, walked)
    trip_words = firm.record_type("Trip").field("legs")["label"]
    assert f"For each: {trip_words}" in " ".join(re.sub(r"<[^>]+>", " ", row).split())  # the field's own words
    assert "record.legs" not in row and "{{" not in row
    assert "Nested" not in row and "too deep" not in row                               # a dictionary in a dictionary: nothing


def test_a_condition_over_the_records_a_step_goes_through_is_said_in_the_words_of_each_one_s_type(hub):
    report, reading = hub.record_type("InspectionReport"), hub.record_type("Reading")
    step = SimpleNamespace(id="check", title="Check each result", fields=[], for_each="{{record.results}}")
    wf = SimpleNamespace(record="InspectionReport", inputs=[], steps=[step], shape=None)
    assert report.field("results")["target"] == ["Reading"]
    got = cond_words(wf, "each_record.review == 'closed'", hub.record_type, step)
    assert got == f"when each {reading.label.lower()} is {reading.state_label('closed')}"
    # with no step that goes over a list, there is no "each" to say
    other = SimpleNamespace(id="check", title="Check", fields=[], for_each=None)
    assert "each" not in cond_words(SimpleNamespace(record="InspectionReport", inputs=[], steps=[other], shape=None),
                                    "each_record.review == 'closed'", hub.record_type, other)


def test_an_agents_written_output_reads_as_formatted_text_not_a_run_of_marks(firm, web):
    """An event whose output is written text (a heading, a list, a table, a script tag) is shown as that text,
    formatted by the app's safe renderer and one field to a line (F14, 2026-12-11), not flattened into one run."""
    lee = M(firm, "lee")
    body = ("## Technical objectives\n\n- first aim\n- second aim\n\n| topic | fit |\n| --- | --- |\n| A | weak |\n\n"
            "<script>alert(1)</script>")
    ev = firm.track.append(lee, "outing.noted", data={"output": {"title": "Application", "body": body}})
    page = call(web, "GET", "/track", token(firm, "lee"))[1]
    row = page.split(f'<a href="/track/{ev}">', 1)[1].split('<a href="/track/', 1)[0].split("<details>", 1)[0]
    assert '<ul class="plain ev-fields">' in row and 'class="ev-text"' in row
    assert re.search(r"<h\d[^>]*>Technical objectives</h\d>", row)
    assert "<li>first aim</li>" in row and "<table" in row and "weak</td>" in row
    assert "<script>" not in row and "| --- |" not in row and "## " not in row

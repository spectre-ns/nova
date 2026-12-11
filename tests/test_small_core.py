"""Small core rules from the 2026-12-10 workflow panel: duplicates on a type with no base, titles that say references
and people in words, decimals that keep their places, a model that falls back to Nova's default, and the lifecycle
(not English words) saying a source is retired."""
from decimal import Decimal

from nova import decimals, models, sources
from nova.models import ModelGateway
from tests.conftest import M

AGENCY = '''id = "Agency"
data_class = "clinic-clinical"
[[field]]
name = "label"
match = true
[[field]]
name = "city"
match = true
'''
INSTRUMENT = '''id = "Instrument"
data_class = "clinic-clinical"
title = "{name}"
[[field]]
name = "name"
'''
CALIBRATION = '''id = "Calibration"
data_class = "clinic-clinical"
title = "Calibrate {instrument} for {checker}"
[[field]]
name = "instrument"
type = "reference"
target = ["Instrument"]
[[field]]
name = "checker"
type = "member"
'''


def _type(hub, src, tid):
    hub.approve(M(hub, "dr-amara"), "type", tid, hub.propose("type", M(hub, "rana"), src)["version"])


def test_duplicates_are_found_for_a_type_with_no_base_by_its_match_fields(hub):
    _type(hub, AGENCY, "Agency")
    amara = M(hub, "dr-amara")
    first = hub.create_record(amara, "Agency", {"label": "Côté Surveys", "city": "Ottawa"})
    same = {"resourceType": "Agency", "label": "cote surveys", "city": "OTTAWA"}
    assert [d["id"] for d in hub.duplicates("Agency", same)] == [first["id"]]
    assert hub.duplicates("Agency", {**same, "city": "Calgary"}) == []
    assert hub.duplicates("Agency", {"resourceType": "Agency"}) == []


def test_a_title_says_a_reference_by_its_title_and_a_member_by_name(hub):
    _type(hub, INSTRUMENT, "Instrument")
    _type(hub, CALIBRATION, "Calibration")
    amara = M(hub, "dr-amara")
    inst = hub.create_record(amara, "Instrument", {"name": "Scale 4"})
    cal = hub.create_record(amara, "Calibration", {"instrument": {"reference": f"Instrument/{inst['id']}"},
                                                   "checker": "dr-amara"})
    title = hub.title(hub.records.read("Calibration", cal["id"]))
    assert title == f"Calibrate Scale 4 for {hub.member('dr-amara')['name']}"
    assert "Instrument/" not in title


def test_a_decimal_keeps_its_places_in_words(hub):
    assert decimals.words(Decimal("0.040")) == "0.040"
    assert decimals.words(Decimal("12.30")) == "12.30"
    assert decimals.words(Decimal("2.50"), "kg") == "2.5"  # a measure at two places drops padding zeros
    assert decimals.words(Decimal("2.50"), "CAD") == "2.50"


def test_an_agent_with_no_model_answers_with_nova_default_and_a_scripted_gateway_with_the_standin(monkeypatch):
    monkeypatch.delenv("NOVA_DEFAULT_MODEL", raising=False)
    bare = {"id": "a", "profile": {}}
    assert ModelGateway(None).spec_of(bare) == models.default_model() != "standin"
    assert ModelGateway(None, scripted=True).spec_of(bare) == "standin"
    assert ModelGateway(None).spec_of({"profile": {"model": "standin"}}) == "standin"


def test_a_source_is_retired_by_its_lifecycle_not_by_an_english_state_name():
    class Type:
        lifecycle = {"field": "status", "in_use": "live", "gone": ["set-aside"], "final": ["closed"],
                     "tones": {"replaced": "done", "ended-here": "ended", "draft": "waiting"}}
    rec = lambda st: {"status": st}  # noqa: E731
    assert [sources._retired(Type, rec(s)) for s in ("live", "draft", "set-aside", "closed", "replaced", "ended-here")] \
        == [False, False, True, True, True, True]
    assert sources._retired(Type, rec("archived")) is False  # an English word means nothing without the lifecycle


def test_a_field_is_read_through_the_base_not_by_its_name():
    from nova import schema
    rt = schema.parse('''id = "Note"
extends = "Page"
data_class = "clinic-clinical"
[base]
title = "heading"
keeper = "writer"
[[field]]
name = "heading"
required = true
[[field]]
name = "writer"
type = "member"
''')
    assert rt.base_field("title")["name"] == "heading" and rt.base_field("keeper")["name"] == "writer"
    assert rt.base_field("nothing") is None

"""A reference field that may name a record of any type (``target = ["*"]``) is added only to a record its writer may
read, and the refusal says the same whether or not the record is there, so a write never tells anyone what exists that
they may not read (``Hub._check_refs_readable``)."""

import pytest

from conftest import M
from nova.hub import Invalid

NOTE = '''id = "Aside"
key = "ASD"
data_class = "workshop-visits"
title = "{text}"
[[field]]
name = "text"
[[field]]
name = "about"
type = "reference"
target = ["*"]
rel = "about"
[[field]]
name = "more"
type = "reference"
target = ["*"]
rel = "more"
'''
CHORE = 'id = "Chore"\nkey = "CHR"\ndata_class = "workshop-service"\n[[field]]\nname = "name"\n'


def _type(hub, src, tid):
    hub.approve(M(hub, "amara"), "type", tid, hub.propose("type", M(hub, "rana"), src)["version"])


def test_a_reference_to_any_record_is_refused_in_the_same_words_whether_or_not_the_record_is_there(hub):
    _type(hub, CHORE, "Chore")
    _type(hub, NOTE, "Aside")
    amara, jo = M(hub, "amara"), M(hub, "jo")
    real = f"Chore/{hub.create_record(amara, 'Chore', {'name': 'secret'})['id']}"
    absent = "Chore/no-such-one"
    assert hub.may_read(amara, "Chore") and not hub.may_read(jo, "Chore")
    said = {}
    for ref in (real, absent):
        with pytest.raises(Invalid) as exc:
            hub.create_record(jo, "Aside", {"text": "x", "about": {"reference": ref}})
        said[ref] = exc.value.problems
        assert exc.value.problems == [f"Aside: about names {ref}, which is not a record you may read"]
    assert said[real][0].replace(real, "REF") == said[absent][0].replace(absent, "REF")  # nothing says which is there
    with pytest.raises(Invalid) as exc:  # a plain "Type/id" says the same as the reference object
        hub.create_record(jo, "Aside", {"text": "x", "about": real})
    assert exc.value.problems == [f"Aside: about names {real}, which is not a record you may read"]
    both = hub.create_record(amara, "Aside", {"text": "ok", "about": {"reference": real}})  # a reader may name it
    assert both["about"]["reference"] == real


def test_what_a_record_already_names_is_kept_when_its_writer_may_not_read_it_and_an_update_that_adds_one_is_refused(hub):
    _type(hub, CHORE, "Chore")
    _type(hub, NOTE, "Aside")
    amara, jo = M(hub, "amara"), M(hub, "jo")
    real = f"Chore/{hub.create_record(amara, 'Chore', {'name': 'secret'})['id']}"
    made = hub.create_record(amara, "Aside", {"text": "ok", "about": {"reference": real}})
    ref = f"Aside/{made['id']}"
    hub.update_record(jo, ref, {"text": "reworded"})  # what it had before is kept
    assert hub.read_record(jo, ref)["text"] == "reworded"
    with pytest.raises(Invalid) as exc:
        hub.update_record(jo, ref, {"more": {"reference": "Chore/no-such-one"}})
    assert exc.value.problems == ["Aside: more names Chore/no-such-one, which is not a record you may read"]
    assert hub.read_record(jo, ref).get("more") in (None, "")

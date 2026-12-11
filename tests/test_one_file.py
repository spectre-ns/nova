"""A record type's ``one_file``: it, and every kind of it, holds one attachment field (a single file at a plain path)."""

import pytest

from nova import schema
from nova.workflows import DefinitionError

HEAD = 'id = "Leaflet"\ndata_class = "workshop-service"\nlabel = "Leaflet"\n'
FILE = '[[field]]\nname = "file"\ntype = "attachment"\n'
KIND = 'id = "Flyer"\nextends = "Leaflet"\n'


def load(parent: str, kind: str = "") -> dict:
    return schema.parse_all({"leaflet": parent, "flyer": KIND + kind} if kind else {"leaflet": parent})


def refused(parent: str, kind: str = "") -> list[str]:
    with pytest.raises(DefinitionError) as e:
        load(parent, kind)
    return e.value.problems


def test_a_type_with_one_file_and_one_attachment_loads_and_its_kind_inherits_it():
    out = load(HEAD + "one_file = true\n" + FILE, '[[field]]\nname = "note"\ntype = "string"\n')
    assert out["Leaflet"].doc["one_file"] is True and out["Flyer"].doc["one_file"] is True
    assert [f["name"] for f in out["Flyer"].fields if f["type"] == "attachment"] == ["file"]
    # a kind of it that narrows the file it has (no second field) is fine
    assert load(HEAD + "one_file = true\n" + FILE, '[[field]]\nname = "file"\nrequired = true\n')["Flyer"]


def test_a_kind_that_adds_a_second_attachment_is_refused_naming_both_fields():
    got = refused(HEAD + "one_file = true\n" + FILE, '[[field]]\nname = "extra"\ntype = "attachment"\n')
    assert got == ["Flyer: a Leaflet holds one file (`file`); `extra` would be a second. Keep that file in its own "
                   "Leaflet and link it"]


def test_a_type_that_says_one_file_with_two_attachments_is_refused_too():
    got = refused(HEAD + "one_file = true\n" + FILE + '[[field]]\nname = "scan"\ntype = "attachment"\n')
    assert any("a Leaflet holds one file (`file`); `scan` would be a second" in p for p in got), got


def test_a_list_of_attachments_is_refused():
    got = refused(HEAD + "one_file = true\n" + '[[field]]\nname = "files"\ntype = "attachment"\nlist = true\n')
    assert any("a Leaflet holds one file" in p and "`files` is a list of files" in p for p in got), got


def test_an_attachment_inside_a_list_or_an_object_is_refused_and_a_table_column_never_was_one():
    inside = '[[field]]\nname = "proof"\ntype = "attachment"\npath = "{}"\n'
    got = refused(HEAD + "one_file = true\n" + inside.format("scan.proof"))
    assert any("`proof` sits inside an object (scan.proof)" in p for p in got), got
    got = refused(HEAD + "one_file = true\n" + inside.format("scans.*.proof"))
    assert any("`proof` is a list of files, or in one" in p for p in got), got
    table = '[[field]]\nname = "lines"\ntype = "table"\n[[field.column]]\nname = "proof"\ntype = "attachment"\n'
    assert any("not attachment" in p for p in refused(HEAD + "one_file = true\n" + table))   # refused for every type


def test_a_kind_cannot_set_one_file_false():
    got = refused(HEAD + "one_file = true\n" + FILE, "one_file = false\n")
    assert any("one_file is Leaflet's" in p for p in got), got


def test_a_kind_may_ask_for_one_file_itself_and_it_must_be_true_or_false():
    two = FILE + '[[field]]\nname = "scan"\ntype = "attachment"\n'
    got = refused(HEAD + two, "one_file = true\n")   # its parent holds two files: the kind that asks cannot
    assert any("a Flyer holds one file (`file`); `scan` would be a second" in p for p in got), got
    assert load(HEAD + FILE, "one_file = true\n")["Flyer"].doc["one_file"] is True
    with pytest.raises(DefinitionError) as e:
        schema.parse(HEAD + 'one_file = "yes"\n')
    assert any("one_file: true or false" in p for p in e.value.problems)


def test_a_type_without_one_file_may_still_hold_several_attachment_fields():
    two = FILE + '[[field]]\nname = "scan"\ntype = "attachment"\n' + '[[field]]\nname = "more"\ntype = "attachment"\nlist = true\n'
    out = load(HEAD + two, '[[field]]\nname = "extra"\ntype = "attachment"\n')
    assert [f["name"] for f in out["Flyer"].fields if f["type"] == "attachment"] == ["file", "scan", "more", "extra"]
    assert "one_file" not in out["Flyer"].doc

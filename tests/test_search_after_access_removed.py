"""A search never shows what the person may no longer reach, however it was found before: the index of words is built
once, and what each search leaves out is decided at the search, from the access the person has then. A member taken
out of a client no longer finds its records by their words (nor lists or counts them), a customer's directive made
after a search withholds what it names from the next one, and what names a record out of reach is dropped from a
copy of record data (``visibility.without_kept``)."""

from conftest import M
from nova import visibility
from test_reach_reads import _set_up, _titles
from test_rules import _lockbox


def test_a_member_taken_out_of_a_client_no_longer_finds_its_records_by_their_words(hub):
    a, b, ours, theirs = _set_up(hub)
    amara, noor = M(hub, "amara"), M(hub, "noor")
    found = lambda who, **kw: sorted(_titles(hub.search_records(who, "Matter", text="alpha", limit=None, **kw)))  # noqa: E731
    assert found(amara) == ["Alpha one", "Alpha three", "Alpha two"]    # the index is built by this search
    assert len(hub.search_records(amara, None, text="alpha", limit=None)) == 3
    assert hub.count_records(amara, "Matter") == 3
    hub.update_record(amara, a, {"members": ["jo"]})                     # she leaves the client herself
    assert found(amara) == [] and hub.search_records(amara, None, text="alpha", limit=None) == []
    assert hub.search_records(amara, "Matter", limit=None) == [] and hub.count_records(amara, "Matter") == 0
    assert found(noor) == ["Alpha one", "Alpha three", "Alpha two"]      # the override role reaches it still
    hub.update_record(noor, a, {"members": ["jo", "amara"]})             # and when she is let back in, it is hers again
    assert found(amara) == ["Alpha one", "Alpha three", "Alpha two"] and hub.count_records(amara, "Matter") == 3


def test_a_directive_made_after_a_search_keeps_what_it_names_from_the_next_one(hub):
    visit = hub.records.search("Visit", limit=1)[0]
    ref, subject = f"Visit/{visit['id']}", hub.subject_of(visit)
    word = visit["id"]                      # found by the words it is written with
    liam, amara = M(hub, "liam"), M(hub, "amara")
    seen = lambda who: [f"Visit/{r['id']}" for r in hub.search_records(who, "Visit", text=word, limit=None)  # noqa: E731
                        if not (r.get("meta") or {}).get("withheld")]
    assert ref in seen(liam) and ref in seen(amara)
    _lockbox(hub, subject, withhold_classes=["workshop-visits"], allow_members=[{"reference": "Practitioner/amara"}])
    assert ref not in seen(liam)            # kept from him: not found by its words, though the words were found before
    assert ref in seen(amara)               # the one the directive lets in finds it as before


def test_what_names_a_record_out_of_reach_is_dropped_from_a_copy_of_data_and_the_rest_stays(hub):
    a, b, ours, theirs = _set_up(hub)
    amara, noor = M(hub, "amara"), M(hub, "noor")
    mine, other = ours[0], theirs[0]
    without = lambda value, who=amara: visibility.without_kept(hub, who, value)  # noqa: E731
    assert without(mine) == mine and without("no record here") == "no record here"
    assert without(other) is None                                       # a reference to what she may not reach: all of it goes
    assert without(f"Made {other}.") is None                            # so does a sentence that names one
    assert without({"reference": other, "display": "Bravo one"}) is None   # with what sits beside it
    assert without({"reference": mine, "display": "Alpha one"}) == {"reference": mine, "display": "Alpha one"}
    assert without([mine, other, "a note"]) == [mine, "a note"]         # each item of a list goes by itself
    assert without([other, f"about {other}"]) is None                   # none left: nothing, not an empty list
    assert without([]) == [] and without(()) == []                      # nothing in it to drop is nothing dropped
    assert without([mine, other], noor) == [mine, other]   # who reaches all, keeps all
    assert not visibility.names_kept(hub, amara, mine) and visibility.names_kept(hub, amara, [mine, other])

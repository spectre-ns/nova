"""The states a board and a list's status picker offer for a type whose workflow its scope record chooses
(``workflow = { from = "client.workflow" }``): ``views.card_states`` for a board with no card yet, and
``views.list_states``, which asks the database which workflows the reader's records follow and which each reader-visible
scope record names. Run on test_rules' engagements: a client that lists two workflows (one with a review state) and the
audits under it."""

from conftest import M
from nova import views as viewmod
from test_rules import (AUDIT, CLIENT, ENGAGEMENT, ENGAGEMENT_PLAIN, ENGAGEMENT_REVIEW, ENGAGEMENT_SIMPLE, FROM_CLIENT,
                        _audit, _client, _engagements, _put)

SIMPLE = ["todo", "doing", "done"]
REVIEWED = ["todo", "doing", "review", "done"]


def _read(hub, ref):
    return hub.records.read(*ref.split("/", 1))


def test_a_board_with_no_card_yet_has_the_states_of_the_workflow_its_scope_record_chose(hub):
    _engagements(hub)
    rt = hub.record_type("Engagement")
    simple, reviewed = _client(hub, "Acme", "engagement-simple"), _client(hub, "Bolt", "engagement-review")
    undecided = _client(hub, "Cove", code="CVE")
    assert viewmod.card_states(hub, rt, [], _read(hub, simple)) == SIMPLE
    assert viewmod.card_states(hub, rt, [], _read(hub, reviewed)) == REVIEWED
    assert viewmod.card_states(hub, rt, [], _read(hub, undecided)) == SIMPLE  # it chose none: the type's own
    # the scope's own choice is added to what the cards follow, not put in place of it
    card = _read(hub, _audit(hub, "Year end", simple))
    assert viewmod.card_states(hub, rt, [card], _read(hub, reviewed)) == REVIEWED
    assert viewmod.card_states(hub, rt, [card]) == SIMPLE  # no scope given: the cards' workflow alone
    # a record that is no scope, or one that names a workflow the choice does not list, leaves the type's own
    assert viewmod.card_states(hub, rt, [], {"resourceType": "Nothing"}) == SIMPLE
    assert viewmod.card_states(hub, rt, [], {**_read(hub, reviewed), "workflow": "engagement-gone"}) == SIMPLE


def test_the_status_picker_offers_the_states_of_each_workflow_a_record_or_a_scope_record_names(hub):
    _engagements(hub)
    rt = hub.record_type("Engagement")
    amara = M(hub, "amara")
    assert viewmod.list_states(hub, rt, amara) == SIMPLE  # nothing chose another workflow
    simple = _client(hub, "Acme", "engagement-simple")
    _client(hub, "Cove", code="CVE")  # a client that chose none follows the type's default
    assert viewmod.list_states(hub, rt, amara) == SIMPLE
    reviewed = _client(hub, "Bolt", "engagement-review")  # offered before it has a record of its own
    assert viewmod.list_states(hub, rt, amara) == REVIEWED
    # and one whose records follow the reviewed workflow offers it too
    _audit(hub, "Plain", simple)
    _audit(hub, "Checked", reviewed)
    assert viewmod.list_states(hub, rt, amara) == REVIEWED


def test_the_status_picker_offers_no_state_of_a_workflow_a_reader_cannot_see_anything_follow(hub):
    _engagements(hub)
    rt = hub.record_type("Engagement")
    _audit(hub, "Checked", _client(hub, "Bolt", "engagement-review"))
    jo = M(hub, "jo")  # the front desk reads no service record: neither engagements nor the clients that choose for them
    assert not hub.may_read(jo, "Engagement") and not hub.may_read(jo, "Client")
    assert viewmod.list_states(hub, rt, jo) == SIMPLE
    assert viewmod.list_states(hub, rt, M(hub, "amara")) == REVIEWED


def test_the_status_picker_never_offers_a_workflow_the_scope_s_choice_no_longer_lists(hub):
    _engagements(hub)
    rt = hub.record_type("Engagement")
    _client(hub, "Bolt", "engagement-review")
    assert viewmod.list_states(hub, rt, M(hub, "amara")) == REVIEWED
    _put(hub, "type", CLIENT.replace("{choices}", '["engagement-simple"]'))  # the choice is narrowed afterwards
    assert viewmod.list_states(hub, rt, M(hub, "amara")) == SIMPLE


# a workflow with no "doing": a state only the others have, so which workflows a list reads can be told apart. The whole
# state goes (with the edge out of it), or the checker refuses a state nothing leads into
_DOING = ENGAGEMENT_SIMPLE[ENGAGEMENT_SIMPLE.index('[[state]]\nid = "doing"'):ENGAGEMENT_SIMPLE.index('[[state]]\nid = "done"')]
DIRECT = ENGAGEMENT_SIMPLE.replace('id = "engagement-simple"\ntitle = "Simple engagement"',
                                   'id = "engagement-direct"\ntitle = "Direct engagement"').replace(_DOING, "").replace(
    'id = "started"\nfrom = "todo"\nto = "doing"\n', 'id = "started"\nfrom = "todo"\nto = "done"\n')
assert 'id = "doing"' not in DIRECT and 'to = "done"' in DIRECT
THREE = '["engagement-simple", "engagement-review", "engagement-direct"]'
DIRECT_ONLY = ["todo", "done"]


def _three(hub):
    for src in (CLIENT.replace("{choices}", THREE), ENGAGEMENT_PLAIN, AUDIT):
        _put(hub, "type", src)
    for src in (ENGAGEMENT_SIMPLE, ENGAGEMENT_REVIEW, DIRECT):
        _put(hub, "workflow", src)
    _put(hub, "type", ENGAGEMENT.replace("{top}", FROM_CLIENT), "walked")


def test_the_status_picker_adds_the_type_s_default_for_a_scope_record_that_chose_no_workflow(hub):
    _three(hub)
    rt = hub.record_type("Engagement")
    amara = M(hub, "amara")
    assert viewmod.list_states(hub, rt, amara) == SIMPLE  # no record, no scope record: the type's own
    _client(hub, "Acme", "engagement-direct")
    assert viewmod.list_states(hub, rt, amara) == DIRECT_ONLY  # only what the one workflow has
    _client(hub, "Cove", code="CVE")  # one that chose none follows the type's default workflow
    assert viewmod.list_states(hub, rt, amara) == SIMPLE

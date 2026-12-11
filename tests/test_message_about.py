"""Whose message it is (``Hub.message_about``), as the file it is kept in and the directives on it are read: the record
it is sent to when that is a customer's or in a customer's file; else the record its run is about; else the record
it is sent to."""

import pytest

from conftest import M, visit_run

CRATE = '''id = "Crate"
data_class = "workshop-service"
title = "{title}"
[[field]]
name = "title"
required = true
'''


def test_a_message_is_about_the_customer_it_is_sent_to_or_whose_file_it_is_sent_into_else_what_its_work_is_about(hub):
    hub.approve(M(hub, "amara"), "type", "Crate", hub.propose("type", M(hub, "rana"), CRATE, "crates")["version"])
    run = visit_run(hub)
    about = run["record"]
    visit = hub.records.search("Visit", limit=1)[0]
    visit_ref, customer = f"Visit/{visit['id']}", hub.subject_of(visit)
    crate = f"Crate/{hub.create_record(M(hub, 'amara'), 'Crate', {'title': 'Spare'})['id']}"
    said = lambda to, run_id=run["id"]: hub.message_about({"recipient": to, "run_id": run_id})  # noqa: E731
    assert said(customer) == customer                  # sent to a customer: about them, whatever the run is about
    assert said(visit_ref) == visit_ref                # sent into a customer's file (a record that has a subject)
    assert said(crate) == about                        # a record no customer holds: the work it came from
    assert said("role:workshop-technician") == about   # a page to a role, a letter to a member
    assert said("member:rana") == about and said("") == about
    assert said(crate, None) == crate                  # no work it came from: where it is sent
    assert said(visit_ref, None) == visit_ref
    assert hub.message_about({"recipient": ""}) is None and hub.message_about({}) is None

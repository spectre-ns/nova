"""What an import says and does with a choice and with the rows of one record (``nova/importer.py``): a cell
of a choice column is one of its choices as written, a word that is not one is refused at its row, and a
problem in rows that make one record names those rows in words (one row, two or three, or the first and last of
many)."""

import pytest

from conftest import M
from nova import importer

TICKET = '''id = "Ticket"
label = "Ticket"
key = "TKX"
data_class = "workshop-service"
title = "{ref}"
[[field]]
name = "ref"
required = true
[[field]]
name = "priority"
type = "choice"
choices = ["low", "high"]
[[field]]
name = "lines"
type = "table"
[[field.column]]
name = "what"
[[field.column]]
name = "qty"
type = "number"
'''

SPEC = '''type = "Ticket"
format = "csv"
group = "Ref"
[columns]
ref = "Ref"
priority = "Priority"
"lines.*.what" = "What"
"lines.*.qty" = "Qty"
'''


@pytest.fixture
def desk(hub):
    hub.approve(M(hub, "amara"), "type", "Ticket", hub.propose("type", M(hub, "rana"), TICKET)["version"])
    return hub


def load(hub, rows, dry_run=False):
    csv = "Ref,Priority,What,Qty\n" + "".join(",".join(r) + "\n" for r in rows)
    return importer.run(hub, M(hub, "amara"), SPEC, csv.encode(), dry_run=dry_run)


def test_a_choice_cell_is_one_of_the_fields_choices_and_a_word_that_is_not_one_is_refused_at_its_row(desk):
    got = load(desk, [["T1", "high", "bolt", "2"], ["T2", "low", "nut", "5"]])
    assert got["written"] and got["problems"] == [] and len(got["created"]) == 2
    made = {r["ref"]: r for r in desk.records.search("Ticket", limit=None)}
    assert {k: v["priority"] for k, v in made.items()} == {"T1": "high", "T2": "low"}
    bad = load(desk, [["T3", "urgent", "bolt", "1"]], dry_run=True)
    assert not bad["written"] and bad["created"] == []
    (problem,) = bad["problems"]
    assert problem.startswith("row 2: ") and "urgent" in problem, problem
    assert load(desk, [["T4", "High", "bolt", "1"]], dry_run=True)["problems"], "a choice is matched as written"


def test_a_problem_in_the_rows_of_one_record_names_them_in_words(desk):
    def said(n):
        # n rows of one ticket (T9), the last of which disagrees with the first about its priority
        rows = [["T9", "low", f"part {i}", "1"] for i in range(n - 1)] + [["T9", "high", "last", "1"]]
        (problem,) = load(desk, rows, dry_run=True)["problems"]
        return problem.split(": ", 1)[0]
    assert load(desk, [["T8", "low", "one", "1"], ["T8", "oops", "two", "1"]], dry_run=True)["problems"][0] \
        .startswith("rows 2 and 3: ")
    assert said(2) == "rows 2 and 3"
    assert said(3) == "rows 2, 3 and 4"
    assert said(4) == "rows 2-5 (4 rows)"
    assert said(7) == "rows 2-8 (7 rows)"

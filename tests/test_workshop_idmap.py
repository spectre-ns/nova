"""The map from a clinic's words to the workshop's (tests/packs/workshop/idmap.json) and the script that applies it
(scripts/clinic-to-workshop.py): ordered longest first, whole tokens only, Python read by its tokens."""
import importlib.util
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("clinic_to_workshop", ROOT / "scripts" / "clinic-to-workshop.py")
c2w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c2w)


def rewrite_py(src):
    table, rx = c2w.load()
    return c2w.rewrite_py(src, table, rx, Counter())


def test_the_pairs_are_ordered_longest_first_and_say_each_old_word_once():
    pairs = json.loads((ROOT / "tests" / "packs" / "workshop" / "idmap.json").read_text())["pairs"]
    assert [len(a) for a, _ in pairs] == sorted((len(a) for a, _ in pairs), reverse=True)
    assert len({a for a, _ in pairs}) == len(pairs)


def test_an_id_is_one_pair_and_a_word_inside_another_id_still_changes():
    out = rewrite_py('ROLE = "clinic-patient-portal"\nWF = "clinic-patient-question"\nX = "a-patient-id"\n')
    assert out == 'ROLE = "workshop-customer-portal"\nWF = "workshop-customer-question"\nX = "a-customer-id"\n'


def test_a_word_is_whole_and_a_camel_case_name_is_not_a_word():
    out = rewrite_py('x = ["patients", "clinicalStatus", "patient_name", "impatient", "Patient/1"]\n')
    assert out == 'x = ["customers", "clinicalStatus", "customer_name", "impatient", "Customer/1"]\n'


def test_python_keeps_its_names_its_imports_and_the_shared_helpers():
    src = ("from tests.test_clinic_records import LAB, _pat\n"
           "def test_x(hub, patient):\n    pat = _pat(hub)\n    assert patient and LAB and 'Patient' in str(pat)\n")
    out = rewrite_py(src)
    assert out.splitlines()[0] == src.splitlines()[0]          # the module path and the shared names stay
    assert "def test_x(hub, customer):" in out and "_pat(hub)" in out and "'Customer'" in out


def test_a_written_newline_is_not_a_letter_of_the_word_after_it():
    assert rewrite_py('x = "CBC\\nHbA1c"\n') == 'x = "CBC\\nHumidity"\n'


def test_two_words_are_joined_by_the_name_or_the_url_they_are_in():
    out = rewrite_py('a = "record.prescriptions"\nb = "/patients/1/prescriptions/2"\nc = "your prescriptions are due"\n')
    assert out == 'a = "record.parts_orders"\nb = "/customers/1/parts-orders/2"\nc = "your parts orders are due"\n'

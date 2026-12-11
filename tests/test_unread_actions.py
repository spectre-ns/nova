"""An action a module names as one that sends an agent's words unread (``UNREAD``), and the text strangers wrote that it
names (``OUTSIDE``), are tables the owners are shown and the checks read wherever the pack is loaded, whether its code is
run or not. The fixture is the thin root (tests/packs/thin-root) over a copy of the kit module (tests/packs/thin-modules)
whose pack.py is given the two tables."""

import shutil
from pathlib import Path

import pytest

from nova import pack as packmod
from nova import web_access

HERE = Path(__file__).parent / "packs"
THIN = str(HERE / "thin-root")
NOTE = "kit.note"
MAIL = "kit-mail"
CODE = '''

ACTIONS = {"kit.note": lambda *a: {}}
PROVIDERS = {"kit-mail": lambda *a: []}
UNREAD = {"kit.note": {"params": ["body"], "words": "adds the agent's words to the widget's notes"}}
OUTSIDE = {"kit-mail": "the text of an email someone outside wrote"}
'''


@pytest.fixture(autouse=True)
def kit_with_an_unread_action(tmp_path, monkeypatch):
    """The module the thin root requires, with a pack.py that names one unread action and one outside provider."""
    modules = tmp_path / "modules"
    shutil.copytree(HERE / "thin-modules", modules, ignore=shutil.ignore_patterns("__pycache__"))
    with (modules / "kit" / "pack.py").open("a") as f:
        f.write(CODE)
    monkeypatch.setattr(packmod, "MODULES_DIR", modules)
    monkeypatch.setenv("NOVA_SECRET", "test-secret")


def test_the_overlay_that_names_a_module_s_unread_action_loads_wherever_its_code_is_not_run():
    """An overlay that requires a module whose pack.py lists an unread action and an outside provider shows both to its
    owners when the code is not run (a hub that opens before its code is reviewed, a plan of an upgrade), and when it is
    run. Where the code is not run they are only read: nothing is runnable, and no action is there to be dispatched."""
    for kw in ({"run_modules": False}, {"run_code": False}, {}):
        loaded = packmod.load(THIN, **kw)
        assert any(NOTE in line for line in web_access.unread_list(loaded)), kw
        assert any(line.startswith(f"outside: {MAIL}: ") for line in web_access.unread_list(loaded)), kw
    cold = packmod.load(THIN, run_code=False)
    assert cold.unread == {} and cold.outside == {} and NOTE not in cold.actions  # nothing runnable
    assert NOTE in cold.unread_read and MAIL in cold.outside_read
    assert any(NOTE in line for line in web_access.unread_declared(cold))  # and the plan of an upgrade names them
    assert NOTE in packmod.load(THIN).unread  # when run, it is the code's own table

"""A refusal that is a whole sentence ending in a full stop is not given a second one in the strip's words of what is not offered."""

from test_dms_required_fields import dms, made, send  # noqa: F401  (the dms fixture and helpers)
from test_module_workflows import open_run
from test_web import call, server, token  # noqa: F401 - server is a fixture


def test_a_move_the_record_refuses_in_a_sentence_of_its_own_is_said_in_the_strip_with_one_full_stop(dms, server):
    h = dms
    pkg = made(h, values={"client": "Acme (invented)"})
    open_run(h, "dms-package", pkg)
    code, page = call(server, "GET", f"/records/{pkg}", token(h, "sam"))
    assert code == 200
    assert "then try again." in page, page[:3000]
    assert "try again.." not in page

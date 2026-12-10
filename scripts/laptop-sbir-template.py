#!/usr/bin/env python3
"""Make the SBIR batch template ("SBIR monthly batch", one Document "Monthly summary" holding an invented Word template) on
an existing hub, from the openteams overlay's own code (overlays/openteams/scripts/sbir_templates.py, read from this
checkout, not from the hub's reviewed scripts: nothing to review or upgrade first). Run it through the laptop CLI's
environment (database, secret, state), which `scripts/laptop-nova.sh --run` sets:

    scripts/laptop-nova.sh --run scripts/laptop-sbir-template.py --author <person> [--release-by <other person>]

* It is made as a draft by ``--author`` (holds document-author; making the document space "Templates" takes a document
  controller, so ``--author`` is one too, or ``--release-by`` makes it) and left a draft: it is never released unless
  ``--release-by`` names a different document controller, and only on a hub set up as a demo.
* Idempotent: a second run finds it and makes nothing (a draft is released when ``--release-by`` is given).
* It prints counts and record ids only, never a title.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nova.cli import build_hub  # noqa: E402
from nova.hub import Denied, Invalid  # noqa: E402

SCRIPT = ROOT / "overlays" / "openteams" / "scripts" / "sbir_templates.py"


def load():
    spec = importlib.util.spec_from_file_location("sbir_templates", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--author", required=True, help="the person who writes and keeps it (holds document-author)")
    ap.add_argument("--release-by", help="a different person (holds document-controller) who releases it: demo hubs only")
    ap.add_argument("--state", help="state directory (default $NOVA_STATE)")
    args = ap.parse_args(argv)
    if args.release_by and args.release_by == args.author:
        raise SystemExit("the template is released by someone other than the person who wrote it")
    hub = build_hub(argparse.Namespace(state=args.state))
    if args.release_by and not hub.is_demo():
        raise SystemExit("this hub was not set up as a demo (nova init --demo): a template is released here by its controllers, "
                         "not by this script; leave out --release-by")
    people = {}
    for role, mid in (("author", args.author), ("release-by", args.release_by)):
        if not mid:
            continue
        try:
            people[role] = hub.member(mid)
        except Exception:
            raise SystemExit(f"there is no member {mid}") from None
        if people[role]["kind"] != "person" or people[role]["status"] != "active":
            raise SystemExit(f"{mid} is not an active person")
    mod = load()
    try:
        got = mod.ensure_batch_template(hub, people["author"], people.get("release-by"))
    except (Invalid, Denied) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    if got["status"] == "released":
        mod.remember(hub, got["template"])
    print(f"batch template: {'made' if got['made'] else 'found'} {got['template']} ({got['status']}), "
          f"{1 if got['document'] else 0} document {got['document'] or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

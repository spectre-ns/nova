#!/usr/bin/env python3
"""Does anything but Tapas's gateway reach Nova's pod? (docs/plans/nova-in-tapas.md Phase 4I: every app on the twin shares
the namespace javo-apps.) Makes a throwaway probe app owned by `carol` and one owned by `nova-service`, each given the pod
address(es) of Nova's apps; each tries 8200 (with forged X-Tapas-* headers), 27017 and 8888 and logs the outcome. Prints
the probes' lines, and deletes both probes. Exit status 1 when any try got through (a finding: stop and tell the owner).

    scripts/tapas_access_probe.py <pod ip> [<pod ip> ...]      (the IPs from the twin's `kubectl get pods -n javo-apps -o wide`)
"""
import subprocess
import sys
import time
from pathlib import Path

import tapas_local as tl

HERE = Path(__file__).resolve().parent
OWNERS = ["carol", "nova-service"]
REASONS = ("CONNECTED", "ANSWERED")


def main():
    targets = sys.argv[1:]
    if not targets:
        raise SystemExit(__doc__)
    subprocess.run(["docker", "build", "-q", "-t", "localhost:5001/nova-access-probe:dev", str(HERE / "tapas-access-probe")],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["docker", "push", "-q", "localhost:5001/nova-access-probe:dev"], check=True, stdout=subprocess.DEVNULL)
    ref = tl.digest_ref("nova-access-probe", "dev")
    got_through = []
    for owner in OWNERS:
        tw = tl.Twin(owner)
        name = f"access-probe-{owner}"[:30]
        env = [{"name": "NOVA_PROBE_WHO", "value": owner}, {"name": "NOVA_PROBE_TARGETS", "value": ",".join(targets)}]
        if tw.app(name) is None:
            tw.api("POST", "/api/workspaces", {"displayName": f"Access probe {owner}", "template": "container", "image": ref,
                                               "port": 8200, "size": "small", "apiAccess": "None", "idleStopMinutes": 0,
                                               "env": env}, ok=(200, 201))
        try:
            tw.wait_running(name)
            time.sleep(50)  # two rounds of tries (each try waits up to 4 s)
            lines = [x.split(" ", 1)[1] for x in tw.logs(name, tail=500).splitlines() if "access-probe[" in x]
            print(f"--- {name} (owned by {owner}), the last round:")
            last = lines[-(1 + 5 * len(targets)):]
            for x in last:
                print("  " + x)
            got_through += [x for x in last if any(r in x for r in REASONS) and "control" not in x]
            if not any("control" in x and "CONNECTED" in x for x in last):
                print("  (the control line did not connect: this probe's network may be down, so a silence proves nothing)")
        finally:
            tw.api("DELETE", f"/api/workspaces/{name}", ok=(200, 202, 204, 404))
            print(f"deleted {name}")
    print("probe: " + ("A TRY GOT THROUGH: " + "; ".join(got_through) if got_through else "every try failed"))
    sys.exit(1 if got_through else 0)


if __name__ == "__main__":
    main()

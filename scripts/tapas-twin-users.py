#!/usr/bin/env python3
"""Test accounts in the twin's Keycloak (realm javo), made through its admin API and safe to run again.

    tapas-twin-users.py <twin checkout> <keycloak port> <passwords dir>

  nova-service   owns the apps on the twin, as on powershift
  alice, bob     the testers (Tapas's own scripts make them; their passwords are copied to the dir)
  carol          someone the apps are never shared with

Passwords live in 0600 files in the passwords dir and are never printed. The dev Keycloak keeps its realm in memory,
so a restart of its pod forgets the accounts made here: run this again. Each account gets a fixed id (derived from
its name), so Tapas names the person the same way after the accounts are made again.
"""
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

NAMESPACE = uuid.UUID("6f0b3b4e-2d0a-4a53-9a6e-5b7f1b0e0c11")
NEW = {  # name: display name
    "nova-service": ("Nova", "Service"),
    "carol": ("Carol", "Tester"),
}


class Keycloak:
    def __init__(self, port: int, admin_pw: str):
        self.base = f"http://127.0.0.1:{port}/auth"
        self.host = f"keycloak.localhost:{port}"
        data = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli", "username": "admin",
                                       "password": admin_pw}).encode()
        self.token = self.call("POST", "/realms/master/protocol/openid-connect/token", form=data)["access_token"]

    def call(self, method, path, body=None, form=None):
        headers = {"Host": self.host}
        data = form
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if form is None and hasattr(self, "token"):
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 409:
                return {"conflict": True}
            raise SystemExit(f"keycloak {method} {path}: HTTP {e.code}")


def main() -> None:
    checkout, port, pwdir = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    pwdir.mkdir(parents=True, exist_ok=True)
    pwdir.chmod(0o700)
    # alice and bob: Tapas's scripts made them with passwords in .dev; copy those (never printed)
    for name in ("alice", "bob"):
        src, dst = checkout / ".dev" / f"{name}.keycloak.password", pwdir / f"{name}.password"
        if src.is_file() and (not dst.exists() or dst.read_text() != src.read_text()):
            dst.write_text(src.read_text())
        if dst.exists():
            dst.chmod(0o600)
    kc = Keycloak(port, (checkout / ".dev" / "keycloak-admin.password").read_text().strip())
    for name, (first, last) in NEW.items():
        pwfile = pwdir / f"{name}.password"
        if not pwfile.exists():
            fd = os.open(pwfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_urlsafe(24))
        pwfile.chmod(0o600)
        uid = str(uuid.uuid5(NAMESPACE, name))
        found = kc.call("GET", f"/admin/realms/javo/users?username={name}&exact=true")
        if found and found[0]["id"] != uid:  # made before with an id of Keycloak's own: make it again
            kc.call("DELETE", f"/admin/realms/javo/users/{found[0]['id']}")
            found = []
        if not found:
            # a partial import keeps the id we give (a plain create does not)
            kc.call("POST", "/admin/realms/javo/partialImport", {
                "ifResourceExists": "SKIP",
                "users": [{"id": uid, "username": name, "email": f"{name}@example.com", "emailVerified": True,
                           "enabled": True, "firstName": first, "lastName": last,
                           "credentials": [{"type": "password", "value": pwfile.read_text().strip(),
                                            "temporary": False}]}]})
        else:
            kc.call("PUT", f"/admin/realms/javo/users/{uid}/reset-password",
                    {"type": "password", "value": pwfile.read_text().strip(), "temporary": False})
    print("keycloak accounts: nova-service, alice, bob, carol (passwords in " + str(pwdir) + ")")


if __name__ == "__main__":
    main()

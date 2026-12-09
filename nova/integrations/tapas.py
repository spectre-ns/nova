"""Nova as a Tapas app: whether it is on, and where the app is.

``NOVA_AUTH=tapas`` turns it on (``docs/plans/nova-in-tapas.md``, Phase 3). Tapas's gateway signs people in and names
them in ``X-Tapas-*`` headers, and Nova's own sign-in is off. ``NOVA_PUBLIC_URL`` is the app's address as Tapas gives it
(the app's ``status.url``). Its path is the prefix the gateway serves the app under in path mode, and it is empty in
subdomain mode."""

from __future__ import annotations

import os
import urllib.parse


def enabled(env=None) -> bool:
    """Whether Nova runs as a Tapas app (``NOVA_AUTH=tapas``)."""
    env = os.environ if env is None else env
    return str(env.get("NOVA_AUTH", "")).strip().lower() == "tapas"


def public_url(env=None) -> str:
    """The app's address (``NOVA_PUBLIC_URL``), or "" when it is not set."""
    env = os.environ if env is None else env
    return str(env.get("NOVA_PUBLIC_URL", "")).strip()


def expected_prefix(env=None) -> str:
    """The path of ``NOVA_PUBLIC_URL`` with no slash at the end: what the gateway sends as ``X-Forwarded-Prefix`` in
    path mode (``/u/<owner>/<app>``). "" when the app is at the root of its host (subdomain mode) or no address is set."""
    return urllib.parse.urlsplit(public_url(env)).path.rstrip("/")

"""The SBIR demo: the agencies, the SBIR document space with the two invented Word templates a batch's and a proposal's own file are made from (released by two different
people), and the roles in a demo that holds none. It makes no company material: the
analyst draws on the company's own controlled documents, which a person loads, and a fresh demo has none (the analyst says so).
The private document space the settings name ("SBIR documents" by default; each month's folder, "December 2026", with its Topics, Proposals and Submissions, is made
when the month's batch is opened: the batch in Topics, the proposals picked from it in Proposals, each proposal's package in
Submissions). No batch is made: the lead starts the month's (the monthly workflow), and it runs as a real month does,
collected from the stand-in. Made only where the organization says ``stand_in = true`` in ``[organization.sbir]`` (nothing
is read from SBIR.gov then), and only for what an organization has: it reaches its people by role and returns when it cannot."""

from nova.hub import member_ref

# the agencies a demo knows by their codes (the names the stand-in's solicitations give them); any other code is its own name
AGENCY_NAMES = {"DOE": "Department of Energy", "NSF": "National Science Foundation", "NASA": "National Aeronautics and Space Administration",
                "DOD": "Department of Defense", "HHS": "Department of Health and Human Services"}


def _agencies(hub, me: dict, cfg: dict, lead: dict) -> None:
    """One Agency record for each code ``organization.sbir.agencies`` lists, when the organization has none of that code yet."""
    if hub.record_type("Agency") is None:
        return
    have = {str(a.get("identifier") or "").upper() for a in hub.records.search("Agency", limit=None)}
    for code in cfg["agencies"]:
        if code.upper() not in have:
            hub.create_record(me, "Agency", {"name": AGENCY_NAMES.get(code.upper(), code), "identifier": code, "responsible": lead["id"]})


def _holders(hub, role: str) -> list[dict]:
    return [m for m in hub.members("person") if m.get("status") == "active" and role in (m.get("roles") or [])]


def _grant(hub, role: str, people: list[dict]) -> None:
    """The role to those who should hold it in a demo, when nobody does (an overlay that gave it to its people keeps its choice)."""
    if not _holders(hub, role):
        hub.authz.write([(f"role:{role}", "assignee", member_ref(m["id"])) for m in people])


def ensure_document_space(hub, maker: dict) -> str:
    """The organization's SBIR document space (the one its settings name: "SBIR documents" when they name none), found or made by
    ``maker`` (a document controller): each month's folders are made in it when the month's batch is opened
    (``sbir_pages.month_folders``). Returns the space's ref. The space is private."""
    cfg = scripts.sbir_config.settings(hub)   # noqa: F821
    found = scripts.sbir_pages.space_of(hub, cfg)   # noqa: F821
    space = f"DocumentSpace/{found['id']}" if found else None
    if space is None:
        made = hub.create_record(maker, "DocumentSpace", {
            "name": cfg["space"][:100], "private": True, "reach_roles": list(scripts.sbir_config.SBIR_ROLES),   # noqa: F821
            "description": "A folder for each month: its SBIR batch (Topics), the proposals picked from it (Proposals) and each one's package of documents (Submissions). Private: only the SBIR roles see it."})
        space = f"DocumentSpace/{made['id']}"
    else:
        # SBIR work is private, whatever space it was kept in before; the roles it lists are filled in only when it lists none
        scripts.sbir_pages.fill_roles(hub, maker, hub.records.read(*space.split("/", 1)))   # noqa: F821
    return space


def make(hub) -> None:
    lb = scripts   # noqa: F821
    try:
        cfg = lb.sbir_config.settings(hub)
    except ValueError:
        return
    if not cfg["stand_in"] or not hub.record_type("DocumentSpace"):
        return
    people = [m for m in hub.members("person") if m.get("status") == "active"]
    owners = [m for m in people if hub.is_policy_owner(m)] or people[:1]
    if not owners:
        return
    for role in ("sbir-lead", "sbir-manager", "sbir-sme", "document-controller"):
        _grant(hub, role, owners if role != "sbir-sme" else people)
    lead = next((m for m in _holders(hub, "sbir-lead") if m["id"] == cfg["lead"]), None) or _holders(hub, "sbir-lead")[0]
    me = {"id": "pack:openteams-sbir", "kind": "automation", "name": "Demo", "status": "active"}
    _agencies(hub, me, cfg, lead)
    maker = next(iter(_holders(hub, "document-controller")), None)
    if maker is not None:   # the document space each batch and its package are kept in (a document controller makes a space)
        ensure_document_space(hub, maker)
    lb.sbir_pages.ensure_space(hub, me, cfg, lead["id"])   # the organization's SBIR space, when it names another: each month's batch goes in it
    lb.sbir_templates.make_demo(hub, cfg)   # the two Word templates a batch's and a proposal's file are made from, released by two people

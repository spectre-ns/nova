"""The SBIR demo: the agencies, the SBIR document space, and the roles in a demo that holds none. It makes no company material: the
analyst draws on the company's own controlled documents, which a person loads, and a fresh demo has none (the analyst says so).
The private document space "SBIR documents" with its Proposals folder (a proposal is kept in Proposals, beside the package the proposal workflow makes there with dms.make-package; a batch is kept in the space itself). No batch is made: the lead starts the month's (the monthly workflow), and it runs as a real month does,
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


DOCUMENT_SPACE = "SBIR documents"
DOCUMENT_FOLDERS = ("Proposals",)   # the place the proposal workflow names in its ``into``


def ensure_document_space(hub, maker: dict) -> str:
    """The document space "SBIR documents" and its Proposals folder, each found or made by ``maker`` (a document controller): the
    places a batch (in the space) and a proposal with its package (in the folder) are kept. Returns the space's ref. The space is private."""
    space = next((f"DocumentSpace/{r['id']}" for r in sorted(hub.records.search("DocumentSpace", limit=None), key=lambda r: str(r["id"]))
                  if " ".join(str(r.get("name") or "").split()) == DOCUMENT_SPACE), None)
    if space is None:
        made = hub.create_record(maker, "DocumentSpace", {
            "name": DOCUMENT_SPACE, "private": True,
            "description": "Each month's SBIR batch, and each proposal picked from it with its package of documents. Private: only the SBIR roles see it."})
        space = f"DocumentSpace/{made['id']}"
    else:
        rec = hub.records.read(*space.split("/", 1))
        if rec.get("private") is not True:   # SBIR work is private, whatever space it was kept in before
            hub.update_record(maker, space, {**rec, "private": True})
    have = {" ".join(str(r.get("title") or "").split()) for r in hub.records.search("DocumentFolder", limit=None)
            if (r.get("owned_by") or {}).get("reference") == space}
    for name in DOCUMENT_FOLDERS:
        if name not in have:
            hub.create_record(maker, "DocumentFolder", {"title": name, "owned_by": {"reference": space}})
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

"""OpenTeams' demo: the SBIR process alone (sbir_demo.py: the agencies and the SBIR space). It makes no batch: the lead starts the
month's. It makes no company material and no controlled document: an organization's are its own files, loaded into its Nova,
never a demo's, and the analyst draws on them there (a fresh demo has none, and the analyst says so). The document control module's own demo
is left out (``DEMO_REPLACES``): it is written for any organization, and is a clinic's
procedure.

It names no member: the demo reaches the people by their roles, and makes only what document control can hold."""

# the modules' own demos are generic; this organization's demo is its SBIR process alone
DEMO_REPLACES = ["dms"]


def demo(hub) -> None:
    if "dms" in (hub.db.get_setting("modules") or []):
        scripts.sbir_demo.make(hub)  # the SBIR opportunities: they sit in a document space of their own  # noqa: F821

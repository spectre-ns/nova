"""What a newer version of this overlay does to records an older one left (``UPGRADES``, run once each when the overlay is upgraded)."""


def upgrade_space_roles(hub, actor):
    """openteams-1-sbir-space-roles: the private SBIR document space lists the roles that reach it (``reach_roles``). A space made
    before it did lists none, and the rule that let the SBIR roles in without listing them is gone, so the space is filled in
    with the four SBIR roles. A space that lists roles already, or is not there, is left as it is. None until the space type
    has the field in force."""
    space_type = hub.record_type("DocumentSpace")
    if space_type is None or space_type.field("reach_roles") is None:
        return None
    try:
        cfg = scripts.sbir_config.settings(hub)   # noqa: F821
    except ValueError:
        return {"spaces": 0}
    space = scripts.sbir_pages.space_of(hub, cfg)   # noqa: F821
    if space is None or list(space.get("reach_roles") or []):
        return {"spaces": 0}
    scripts.sbir_pages.fill_roles(hub, actor, space)   # noqa: F821
    return {"spaces": 1}


def upgrade_templates(hub, actor):
    """openteams-4-sbir-templates: the Word template a batch's own file is made from (``sbir_templates``) is
    made as a draft directly in the SBIR templates space (made when it is not there), kept by the lead, for a person to send for review and have released; a
    template that exists already (a document marked as one with its title) is left as it is, so a second run makes nothing. A batch
    is made from a template only once it is released: until then it is written as a plain document, as before. It once made the
    proposal template too; that template is gone, and the upgrade keeps its name for the one that remains. None
    until document control's folders and documents are in force."""
    if hub.record_type("Document") is None or hub.record_type("DocumentFolder") is None:
        return None
    try:
        cfg = scripts.sbir_config.settings(hub)   # noqa: F821
    except ValueError:
        return {"templates": 0}
    return {"templates": len(scripts.sbir_templates.make_drafts(hub, actor, cfg))}   # noqa: F821


UPGRADES = {"openteams-1-sbir-space-roles": upgrade_space_roles, "openteams-4-sbir-templates": upgrade_templates}

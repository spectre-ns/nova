"""SBIR opportunities: a monthly batch of new SBIR and STTR topics (collected by the clock from SBIR.gov's public API, or read
from an export a person attaches), an analyst agent's review of them against the company's own controlled documents (read through the step's sources), and the proposals a
person picks from it, taken through SME and management review to the agency's answer. Which agencies, programs and words, who
leads, and the space the batches sit in are the overlay's settings (``[organization.sbir]``).

What it holds: ``ACTIONS`` (open the month's batch, read an export, keep a review or an application as the record's own body, accept a batch (one proposal for each topic the lead assigned on its page), make a batch's or a proposal's document package from its template, tell the lead and the managers of a withdrawal or the agency's answer),
``PROVIDERS`` (what the analyst is shown: the topics, framed as words from outside, and a proposal's kept review), ``GUARDS`` (the hard
rules on its drafts and on a person's decisions on them, and the monthly start's own words), ``STANDINS`` (the model-free analyst),
``TICKS`` (the collection, every 60 seconds, one page at a time), ``OUTSIDE`` and ``UNREAD``. The other ``sbir_*.py`` scripts
hold what these call; ``sbir_demo.py`` is the demo.

The agent only drafts. What it reads of a stranger's words reaches it through ``OUTSIDE`` (below), so the core checks that every
step of it leads to a person's own decision (``nova/web_access.py``), and nothing is written, made or moved before that."""


# ----------------------------------------------------------------------------------------------------------- actions
def _act(part, name):
    def run(engine, run, step, params, actor):
        return getattr(getattr(scripts, f"sbir_{part}"), name)(engine, run, step, params, actor)   # noqa: F821
    run.__name__ = name
    return run


ACTIONS = {"openteams.sbir-open-batch": _act("collect", "act_open_batch"), "openteams.sbir-load-export": _act("collect", "act_load_export"),
           "openteams.sbir-stop-collecting": _act("collect", "act_stop_collecting"),
           "openteams.sbir-keep-review": _act("pages", "act_keep_review"), "openteams.sbir-keep-application": _act("pages", "act_keep_application"),
           "openteams.sbir-accept-batch": _act("assign", "act_accept_batch"), "openteams.sbir-tell": _act("tell", "act_tell"),
           "openteams.sbir-make-package": _act("packages", "act_make_package")}


# --------------------------------------------------------------------------------------------------------- providers
def _provide_batch(engine, run, step, member):
    return scripts.sbir_providers.provide_batch(engine, run, step, member)   # noqa: F821


def _provide_topic(engine, run, step, member):
    return scripts.sbir_providers.provide_topic(engine, run, step, member)   # noqa: F821


def _provide_kept_review(engine, run, step, member):
    return scripts.sbir_providers.provide_kept_review(engine, run, step, member)   # noqa: F821


PROVIDERS = {"openteams-sbir-batch": _provide_batch, "openteams-sbir-topic": _provide_topic, "openteams-sbir-kept-review": _provide_kept_review}

# What the core's check of outside work reads (nova/web_access.py): the providers whose words strangers wrote. A step an agent
# does that reads one is outside work, so its answer is only a draft a person decides on. openteams-sbir-kept-review is listed too: it carries
# the kept review, itself made of words from outside. Written as a literal table: it is read with ast, never run.
OUTSIDE = {"openteams-sbir-batch": "the titles and descriptions of solicitation topics (SBIR and STTR ones, for instance), written by the agencies and whoever republished them",
           "openteams-sbir-topic": "the title and description of one solicitation topic (an SBIR or STTR one, for instance) and its solicitation, written by the agency",
           "openteams-sbir-kept-review": "the batch's kept review of a month's topics, made of words from outside"}


# ------------------------------------------------------------------------------------------------------------ guards
def _review_guard(values, ctx, hub=None):
    return scripts.sbir_guards.guard_review(values, ctx, hub=hub)   # noqa: F821


def _application_guard(values, ctx, hub=None):
    return scripts.sbir_guards.guard_application(values, ctx, hub=hub)   # noqa: F821


def _start_guard(values, ctx, hub=None):
    return scripts.sbir_guards.start_allowed(values, ctx, hub=hub)   # noqa: F821


GUARDS = {"openteams-sbir-review": _review_guard, "openteams-sbir-application": _application_guard, "openteams.sbir-start": _start_guard}


# ----------------------------------------------------------------------------------------------------------- stand-ins
def _review_standin(ctx):
    return scripts.sbir_drafts.review_standin(ctx)   # noqa: F821


def _application_standin(ctx):
    return scripts.sbir_drafts.application_standin(ctx)   # noqa: F821


def _research_standin(ctx):
    return scripts.sbir_drafts.research_standin(ctx)   # noqa: F821


STANDINS = {"openteams-sbir-review": _review_standin, "openteams-sbir-application": _application_standin,
            "research:openteams-sbir-review": _research_standin, "research:openteams-sbir-application": _research_standin}


# ------------------------------------------------------------------------------------------------------------ checks
def _ref(v):
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else None


def check_owned_in_tree(record: dict, hub, before=None) -> list[str]:
    """openteams.sbir-owned-in-tree, a rule of every write of a batch or a proposal: it is owned by the record it sits under (a
    batch under a wiki page is owned by that page; a proposal by its batch), and a batch at the top of the tree is owned by a
    wiki space. The write of a record fills the owner from the parent (``Hub.owner_follows_parent``), so only a disagreement
    reaches here."""
    owner, kind = _ref(record.get("owned_by")), record.get("resourceType")
    if kind == "SbirProposal":
        return [] if owner == _ref(record.get("batch")) else ["A proposal is owned by the batch it sits under: change its Batch, not only its owner."]
    up = _ref(record.get("parent"))
    if up:
        return [] if owner == up else ["A batch under a wiki page is owned by that page: change its Under, not only its owner."]
    if owner and not owner.startswith("WikiSpace/"):
        return ["A batch at the top of the tree is owned by a wiki space: pick the space, or the page it sits under."]
    return []


CHECKS = {"openteams.sbir-owned-in-tree": check_owned_in_tree}


# -------------------------------------------------------------------------------------------------------------- clock
def _collect(hub, now):
    return scripts.sbir_collect.collect(hub, now)   # noqa: F821


TICKS = {"openteams.sbir-collect": {"every": 60, "run": _collect, "name": "SBIR topics collection"}}

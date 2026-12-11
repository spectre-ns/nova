"""SBIR opportunities: a monthly batch of new SBIR and STTR topics (collected by the clock from SBIR.gov's public API, or read
from an export a person attaches), an analyst agent's review of them against the company's own controlled documents (read through the step's sources), and the proposals a
person picks from it, taken through SME and management review to the agency's answer. Which agencies, programs and words, who
leads, and the space the batches sit in are the overlay's settings (``[organization.sbir]``).

What it holds: ``ACTIONS`` (open the month's batch, read an export, write the analyst's draft review or application into the record's own
Word document, keep it or drop it, accept a batch (one proposal for each topic the lead assigned in its topics workbook), write the closed
batch's summary into its Word document, send a submitted proposal's package for release and see how it left review, tell the lead and the managers of a withdrawal
or the agency's answer),
``PROVIDERS`` (what the analyst is shown: the topics, framed as words from outside, a proposal's kept review, and the fields of its
package still to fill), ``GUARDS`` (the hard
rules on its drafts and on a person's decisions on them, and the monthly start's own words), ``STANDINS`` (the model-free analyst),
``TICKS`` (the collection, every 60 seconds, one page at a time), ``OUTSIDE`` and ``UNREAD``. The other ``sbir_*.py`` scripts
hold what these call; ``sbir_demo.py`` is the demo.

The agent only drafts. What it reads of a stranger's words reaches it through ``OUTSIDE`` (below), so the core checks that every
step of it leads to a person's own decision (``nova/web_access.py``), and nothing is made or moved before that. The one write before
it is ``UNREAD``'s: the draft, as the agent wrote it, into the draft record's own Word document, under a note that no person has
checked it, and (for an application) its answers to the fields of the proposal's package into that package's draft documents,
what it could not answer marked ``{REQUIRES INPUT}`` in red, for the person to read there and keep, send back or drop."""


# ----------------------------------------------------------------------------------------------------------- actions
def _act(part, name):
    def run(engine, run, step, params, actor):
        return getattr(getattr(scripts, f"sbir_{part}"), name)(engine, run, step, params, actor)   # noqa: F821
    run.__name__ = name
    return run


ACTIONS = {"openteams.sbir-open-batch": _act("collect", "act_open_batch"), "openteams.sbir-load-export": _act("collect", "act_load_export"),
           "openteams.sbir-stop-collecting": _act("collect", "act_stop_collecting"),
           "openteams.sbir-write-draft": _act("pages", "act_write_draft"),
           "openteams.sbir-write-application-draft": _act("pages", "act_write_application_draft"),
           "openteams.sbir-keep-review": _act("pages", "act_keep_review"), "openteams.sbir-keep-application": _act("pages", "act_keep_application"),
           "openteams.sbir-accept-batch": _act("assign", "act_accept_batch"), "openteams.sbir-tell": _act("tell", "act_tell"),
           "openteams.sbir-write-summary": _act("summary", "act_write_summary"),
           "openteams.sbir-make-package": _act("release", "act_make_package"),
           "openteams.sbir-release-package": _act("release", "act_release_package"),
           "openteams.sbir-package-missing": _act("release", "act_package_missing"),
           "openteams.sbir-package-ended": _act("release", "act_package_ended")}


# --------------------------------------------------------------------------------------------------------- providers
def _provide_batch(engine, run, step, member):
    return scripts.sbir_providers.provide_batch(engine, run, step, member)   # noqa: F821


def _provide_topic(engine, run, step, member):
    return scripts.sbir_providers.provide_topic(engine, run, step, member)   # noqa: F821


def _provide_kept_review(engine, run, step, member):
    return scripts.sbir_providers.provide_kept_review(engine, run, step, member)   # noqa: F821


def _provide_fields(engine, run, step, member):
    return scripts.sbir_providers.provide_fields(engine, run, step, member)   # noqa: F821


def _provide_package_left(engine, run, step, member):
    return scripts.sbir_providers.provide_package_left(engine, run, step, member)   # noqa: F821


PROVIDERS = {"openteams-sbir-batch": _provide_batch, "openteams-sbir-topic": _provide_topic, "openteams-sbir-kept-review": _provide_kept_review,
             "openteams-sbir-fields": _provide_fields, "openteams-sbir-package-left": _provide_package_left}

# What the core's check of outside work reads (nova/web_access.py): the providers whose words strangers wrote. A step an agent
# does that reads one is outside work, so its answer is only a draft a person decides on. openteams-sbir-kept-review is listed too: it carries
# the kept review, itself made of words from outside. Written as a literal table: it is read with ast, never run.
OUTSIDE = {"openteams-sbir-batch": "the titles and descriptions of solicitation topics (SBIR and STTR ones, for instance), written by the agencies and whoever republished them",
           "openteams-sbir-topic": "the title and description of one solicitation topic (an SBIR or STTR one, for instance) and its solicitation, written by the agency",
           "openteams-sbir-kept-review": "the batch's kept review of a month's topics, made of words from outside"}

# The automations that may carry an outside-work step's answer before a person has read it (nova/web_access.py): the one unread
# automation on the edge out of each of the analyst's steps. Each writes the draft, as the agent wrote it, into the draft record's own
# Word document, under a note that no person has checked it; the person's next step reads it there and keeps it, asks for another
# draft or drops it, and nothing is made, moved or released before. A literal table, read with ast, never run.
UNREAD = {"openteams.sbir-write-draft": {
              "params": ["title", "body", "assessments", "gaps", "agent", "by_kind", "outside"],
              "words": "writes the analyst agent's review, as it wrote it, into the batch's own Word document while the batch is a draft, "
                       "under a note that no person has checked it, for the lead to keep, send back or drop"},
          "openteams.sbir-write-application-draft": {
              "params": ["body", "gaps", "agent", "by_kind", "outside", "fields"],
              "words": "writes the analyst agent's draft application, as it wrote it, into the proposal's own Word document while the "
                       "proposal is a draft, under a note that no person has checked it, and the fields it answered into the draft "
                       "documents of the proposal's package while the package is drafting (each field it could not answer marked "
                       "{REQUIRES INPUT} in red, each document's history saying the analyst agent filled them), for the SME to keep, "
                       "send back or drop"}}


# ------------------------------------------------------------------------------------------------------------ guards
def _review_guard(values, ctx, hub=None):
    return scripts.sbir_guards.guard_review(values, ctx, hub=hub)   # noqa: F821


def _application_guard(values, ctx, hub=None):
    return scripts.sbir_guards.guard_application(values, ctx, hub=hub)   # noqa: F821


def _start_guard(values, ctx, hub=None):
    return scripts.sbir_guards.start_allowed(values, ctx, hub=hub)   # noqa: F821


def _withdraw_start_guard(values, ctx, hub=None):
    return scripts.sbir_guards.withdraw_late_allowed(values, ctx, hub=hub)   # noqa: F821


GUARDS = {"openteams-sbir-review": _review_guard, "openteams-sbir-application": _application_guard, "openteams.sbir-start": _start_guard,
          "openteams.sbir-withdraw-start": _withdraw_start_guard}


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


def check_final_once_released(record: dict, hub, before=None) -> list[str]:
    """openteams.sbir-final-once-released, a rule of every write of a batch or a proposal. They are controlled documents that sit in
    their own workflow's hands: a released one is the record of what was decided and stays released (it is never revised, sent back or
    superseded), none is proposed for superseding, a batch is released by the lead's decision (never sent for review by hand) and is never
    discarded, and a proposal is discarded only by the workflow's withdrawal (which says why)."""
    now, was = record.get("status"), (before or {}).get("status")
    kind = "batch" if record.get("resourceType") == "SbirBatch" else "proposal"
    if was == "released" and now != "released":
        return [f"A released {kind} is the record of what was decided: it stays released, and is never revised or superseded."]
    if now == was:
        return []
    if now == "retiring":
        return [f"A {kind} is never proposed for superseding: it is released, and stays so."]
    if kind == "batch" and now == "review":
        return ["A batch is released by the lead's decision, never sent for review."]
    if kind == "batch" and now == "discarded":
        return ["A batch is never discarded: it is released when its month closes, even with no new topics."]
    if kind == "proposal" and now == "discarded" and not str(record.get("withdrawn_reason") or "").strip():
        return ["Withdraw a proposal from its work (Withdraw the proposal), which asks why: it is not discarded by hand."]
    return []


def check_package_filled(record: dict, hub) -> list[str]:
    """What stops management's submission of a proposal (the gate ``manage``, its outcome ``submitted``; the skill's guard,
    ``sbir_guards.manage_decision``): a proposal whose package is still a draft is not submitted while any field of its documents is still to
    fill, when the package requires every field (the dms module's ``dms.package-filled``, said in its words: each document by its key and
    title, each field by its title). Checked before the manager signs, so a refusal leaves nothing signed. A proposal with no package,
    or whose package is no longer a draft, goes on (its documents are not sent for review by the controller, and it says so)."""
    from nova import schema
    pkg = _ref(record.get("package"))
    have = hub.records.read(*pkg.split("/", 1)) if pkg else None
    if have is None or have.get("status") != "drafting":
        return []
    fields = next(m.module for m in hub.pack.modules if m.id == "dms").lib.package_fields
    said = fields.check_package_filled(have, hub)
    if not said:
        return []
    return [schema.Sentence(f"The proposal is not submitted while its package has fields to fill. {said[0]}")]


CHECKS = {"openteams.sbir-final-once-released": check_final_once_released}


# -------------------------------------------------------------------------------------------------------------- clock
def _collect(hub, now):
    return scripts.sbir_collect.collect(hub, now)   # noqa: F821


TICKS = {"openteams.sbir-collect": {"every": 60, "run": _collect, "name": "SBIR topics collection"}}

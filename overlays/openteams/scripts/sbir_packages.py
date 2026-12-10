"""A document package for each SBIR batch and each SBIR proposal, made from its released template and kept in the SBIR document space.

``openteams.sbir-make-package`` is the one automation, on the start of ``openteams-sbir-batch`` and of ``openteams-sbir-proposal`` (the
run's record says which). It finds the released template (``[organization.sbir] batch_template`` or ``proposal_template``, a
``Template/<id>``; with none set, the Template titled "SBIR monthly batch" or "SBIR proposal template"), the document space
(``document_space``, by name or key), and has the document control module make the package (its action ``dms.use-template``,
the one a person's "Use this template" runs): titled as the record is, held by the batch's lead or the proposal's SME. The record
then names the package in ``package``.

It never fails the record's workflow. A template that is missing or not released, a space that is not there, or anything else
the document control module refuses is said in words in the record's ``package_note`` ("No document package was made: ..."), and
the batch or proposal goes on. It makes one package once: a record that already names its package is left as it is, and one that
the run (or an earlier one) made in the space from the same template under the same title is found, never made twice.

A package is never kept inside another (the document control module refuses it), so a proposal's package is kept in the document
space beside the batch's, not inside it. Nothing here gives an agent a right: the automation writes, as it does for every edge."""

import types

BATCH_TITLE = "SBIR monthly batch"
PROPOSAL_TITLE = "SBIR proposal template"
NO_PACKAGE = "No document package was made"
USE = "dms.use-template"
START_GUARD = "dms.use-template-start"


def _lb():
    """The overlay's SBIR scripts by their short names (``config``, ``templates``...)."""
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


def _ref(v) -> str:
    v = v.get("reference") if isinstance(v, dict) else v
    return str(v or "")


def _plain(text) -> str:
    return " ".join(str(text or "").split())


# ------------------------------------------------------------------------------------------------ what it is made from
def find_template(hub, named: str, title: str) -> tuple[str | None, str]:
    """``(ref, "")`` of the Template to use, else ``(None, why)`` in words. ``named`` is the organization's own setting (a
    ``Template/<id>``, or the bare id): it is the only one looked for when given. With none, the Template called ``title``,
    a released one before any other (the first by id among equals); a withdrawn one is never found."""
    if hub.record_type("Template") is None:
        return None, "the document control module here has no templates (version 15 or later)"
    named = _plain(named)
    if named:
        ref = named if "/" in named else f"Template/{named}"
        rec = hub.records.read(*ref.split("/", 1)) if ref.startswith("Template/") else None
        if rec is None:
            return None, f"the template the settings name ({named}) is not there"
        return ref, ""
    rows = [t for t in hub.records.search("Template", limit=None) if _plain(t.get("title")) == title and t.get("status") != "withdrawn"]
    if not rows:
        return None, f"there is no template called “{title}”"
    rows.sort(key=lambda t: (t.get("status") != "released", str(t["id"])))
    return f"Template/{rows[0]['id']}", ""


def find_space(hub, name: str) -> tuple[str | None, str]:
    """``(ref, "")`` of the document space ``name`` (its name or its key, case aside), else ``(None, why)``."""
    text = _plain(name)
    found = hub.find_key(None, text) if text else None
    if found and str(found.get("ref", "")).startswith("DocumentSpace/"):
        return found["ref"], ""
    for sp in sorted(hub.records.search("DocumentSpace", limit=None), key=lambda r: str(r.get("id"))):
        if _plain(sp.get("name")).casefold() == text.casefold():
            return f"DocumentSpace/{sp['id']}", ""
    return None, f"there is no document space called “{text}”"


def ensure_space(hub, maker: dict, cfg: dict) -> str:
    """The document space the organization names, found, or made by ``maker`` (a document controller) when it is not there. A name
    that is a key and finds nothing is not made: said in words."""
    ref, _ = find_space(hub, cfg["document_space"])
    if ref:
        return ref
    name = _plain(cfg["document_space"])
    if len(name.split("-")) == 2 and name.split("-")[1].isdigit() and name.split("-")[0].isupper():
        raise ValueError(f"[organization.sbir] document_space names {name!r}, a key that is not there: name the space by its name, or make it")
    made = hub.create_record(maker, "DocumentSpace", {
        "name": name[:100], "description": f"The documents made for each {cfg['name']} batch and proposal from its template, one package each."})
    return f"DocumentSpace/{made['id']}"


# ---------------------------------------------------------------------------------------------------------- the making
def _claimed(hub, package: str, by: str) -> bool:
    """Whether a batch or proposal other than ``by`` names ``package``."""
    return any(f"{t}/{r['id']}" != by and _ref(r.get("package")) == package
               for t in ("SbirBatch", "SbirProposal") for r in hub.records.search(t, limit=None))


def _existing(hub, where: str, tpl: str, title: str, by: str) -> str | None:
    """A package called ``title`` in ``where`` made from ``tpl`` (by any run), as ``dms.use-template`` names them, when no other record
    of ours has it; refused in words when another has."""
    owned = hub.owned_directly(where)
    for ref, rec in (hub.records.read_many(owned) if owned else {}).items():
        if ref.startswith("DocumentPackage/") and _ref(rec.get("made_from")) == tpl and rec.get("title") == title:
            if _claimed(hub, ref, by):
                raise ValueError(f"a package called {title} made from that template is already there, for another record")
            return ref
    return None


def _keeper(hub, rec: dict) -> str:
    """Who holds the package: a proposal's SME, else the lead of its batch; a batch's own lead."""
    if rec.get("resourceType") == "SbirProposal":
        if rec.get("sme"):
            return str(rec["sme"])
        batch = hub.records.read(*_ref(rec.get("batch")).split("/", 1)) if "/" in _ref(rec.get("batch")) else None
        return str((batch or {}).get("keeper") or "")
    return str(rec.get("keeper") or "")


def _make(engine, run, step, actor, ref: str, rec: dict) -> tuple[str, list[str]]:
    """The package for ``rec`` (found or made) and what the making left out. Raises ValueError, in words, for what stops it."""
    hub = engine.hub
    cfg = _lb().config.settings(hub)
    batch = rec.get("resourceType") == "SbirBatch"
    tpl, why = find_template(hub, cfg["batch_template"] if batch else cfg["proposal_template"], BATCH_TITLE if batch else PROPOSAL_TITLE)
    if tpl is None:
        raise ValueError(why)
    where, why = find_space(hub, cfg["document_space"])
    if where is None:
        raise ValueError(why)
    keeper = _keeper(hub, rec)
    title = _plain(hub.title(rec))
    if not keeper or not title:
        raise ValueError("the record has no title or no one to hold the package")
    guard, use = hub.pack.guards.get(START_GUARD), hub.pack.actions.get(USE)
    if guard is None or use is None:
        raise ValueError("the document control module here cannot make a package from a template")
    # The document control module reads the template as the person who started the run (a workflow's own automation reads
    # nothing): here the one who will hold the package, who then has to be able to read what it is made from.
    as_keeper = {**run, "started_by": keeper}
    problems = guard({"title": title}, {"run": {"record": tpl, "started_by": keeper}}, hub=hub)   # no place given: only whether it is released
    if problems:
        raise ValueError(" ".join(problems))
    found = _existing(hub, where, tpl, title, ref)
    if found:
        return found, []
    made = use(engine, as_keeper, step, {"template": tpl, "where": where, "title": title, "keeper": keeper}, actor)
    return str(made["package"]), list(made.get("gaps") or [])


def act_make_package(engine, run, step, params, actor):
    """``openteams.sbir-make-package``: the batch's, or the proposal's, own document package (see above). Always answers: a package
    made, one found, or the reason none was made, written on the record."""
    hub = engine.hub
    ref = str(run.get("record") or "")
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if not rec or rec.get("resourceType") not in ("SbirBatch", "SbirProposal"):
        raise ValueError("openteams.sbir-make-package: the run is about a batch or a proposal")
    have = _ref(rec.get("package"))
    if have and hub.records.read(*have.split("/", 1)) is not None:
        return {"package": have, "made": False, "summary": "Its document package is already there: nothing was made."}
    say = None
    try:
        with hub.db:   # a savepoint: a package made halfway is undone
            package, gaps = _make(engine, run, step, actor, ref, rec)
        note = f"The document package was made, but: {' '.join(gaps)}" if gaps else ""
        say = {"package": {"reference": package}, "package_note": note}
        words = f"Made its document package ({hub.key_of(package) or package})."
        out = {"package": package, "made": True, "gaps": gaps, "summary": words}
    except Exception as exc:  # noqa: BLE001 - the batch or proposal goes on without it, and says why
        problems = getattr(exc, "problems", None)
        why = _plain(" ".join(problems) if problems else exc)
        note = f"{NO_PACKAGE}: {why[:300].rstrip('.')}."
        say = {"package_note": note}
        out = {"package": None, "made": False, "summary": note}
    try:
        hub.update_record(actor, ref, say, run_id=run.get("id"))
    except Exception as exc:  # noqa: BLE001 - the answer still says it; the record is not held up
        out["summary"] += f" (It could not be written on the record: {_plain(exc)[:120]}.)"
    return out

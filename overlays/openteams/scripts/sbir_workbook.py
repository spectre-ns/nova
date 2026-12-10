"""A batch's topics as an Excel workbook: one sheet (Topics), one row per topic, written with the document control module's
``lib/xlsx_write.py`` (the standard library alone).

The columns are the topic (its number, or SOLICITATION/TOPIC when two solicitations share a number: the id the analyst's review
names it by), its title, agency and program, when it closes and its link; the analyst's Fit, whether it recommends the topic
(Recommended) and why (Reason), empty until the lead keeps the review; the Assignee, a drop-down of the member ids of the active
people who hold ``sbir-sme``; and the Proposal, the key of the proposal made for the topic when the batch is accepted.

It is the batch's second file (its ``workbook`` field, ``office: true``): shown on the batch's page under its Word document, viewed
and edited live in the office editor while the batch is a draft, and read only once it is released, as the Word document is. The
batch's ``topics`` table is Nova's own copy of what was collected (written by the workflow alone, shown nowhere): the analyst, the
proposals and the summary read it, and people work in the workbook.

:func:`make` writes the workbook from the batch's topics (the collection, ``collect.write``), :func:`fill_review` writes the kept
review's fit, recommendation and reason into its rows (``pages.act_keep_review``), :func:`assignments` reads its Assignee column
for accepting the batch (``assign.problems``: each problem in words naming the workbook's row) and :func:`write_proposals` writes
the keys of the proposals made into its Proposal column (``assign.act_accept_batch``). :func:`current` is the workbook as people
left it, a copy still open in the office editor included; :func:`attach` keeps new bytes as the record's next version. What a
person typed in the workbook is data: it is read by its headers, never run."""

import types

FIELD = "workbook"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

SHEET = "Topics"
TOPIC, TITLE, AGENCY, CLOSES, LINK = "Topic", "Title", "Agency / program", "Closes", "Link"
FIT, RECOMMENDED, REASON, ASSIGNEE, PROPOSAL = "Fit", "Recommended", "Reason", "Assignee", "Proposal"
FITS = {"strong": "Strong", "possible": "Possible", "weak": "Weak"}
NONE_ASSIGNED = ("No topic is assigned yet. In the topics workbook, pick a person in Assignee for each topic to pursue, then accept "
                 "the batch (or reject the whole batch).")


def _lb():
    """The overlay's SBIR scripts by their short names (``assign``, ``source``...)."""
    return types.SimpleNamespace(**{k[5:]: v for k, v in vars(scripts).items() if k.startswith("sbir_")})   # noqa: F821


def _xw(hub):
    """The document control module's workbook writer (``modules/dms/lib/xlsx_write.py``)."""
    return next(m.module for m in hub.pack.modules if m.id == "dms").lib.xlsx_write


def _one(text) -> str:
    return " ".join(str(text or "").split())


def smes(hub) -> list[dict]:
    """The active people who hold ``sbir-sme``, by member id: the Assignee column's choices."""
    return sorted(hub.active_holders("sbir-sme", persons_only=True), key=lambda m: str(m["id"]))


def columns(hub) -> list[dict]:
    """The sheet's columns, in order, for ``xlsx_write.workbook``."""
    people = smes(hub)
    who = ", ".join(f"{m['id']} ({_one(m.get('name')) or m['id']})" for m in people)
    prompt = (f"The SME who writes this topic's proposal: {who}." if people else
              "Nobody holds the SME role yet: give the role to the people who write proposals.")
    return [{"header": TOPIC, "width": 18}, {"header": TITLE, "width": 48, "wrap": True},
            {"header": AGENCY, "width": 26, "wrap": True}, {"header": CLOSES, "width": 12}, {"header": LINK, "width": 36},
            {"header": FIT, "width": 10}, {"header": RECOMMENDED, "width": 14}, {"header": REASON, "width": 60, "wrap": True},
            {"header": ASSIGNEE, "width": 16, "choices": [m["id"] for m in people], "prompt": prompt[:255],
             "error": "Pick a person who holds the SME role from the list, or leave it blank."},
            {"header": PROPOSAL, "width": 14}]


def _row(hub, r: dict, ident: str) -> list:
    where = ", ".join(_one(r.get(k)) for k in ("agency", "branch", "program", "phase") if _one(r.get(k)))
    fit = str(r.get("fit") or "")
    pursue = ("Yes" if r.get("pursue") is True else "No") if fit else ""
    prop = r.get("proposal")
    prop = prop.get("reference") if isinstance(prop, dict) else prop
    key = (hub.key_of(prop) or prop.split("/", 1)[-1]) if isinstance(prop, str) and "/" in prop else ""
    return [ident, _one(r.get("title")), where, str(r.get("close_date") or ""), str(r.get("link") or ""), FITS.get(fit, fit),
            pursue, str(r.get("reason") or ""), str(r.get("assignee") or ""), key]


def file_name(batch: dict) -> str:
    """The workbook's file name: the batch's title, without the marks a file name may not hold."""
    return _lb().pages.file_name(batch.get("title") or "SBIR topics")[:-len(".docx")] + ".xlsx"


def make(hub, batch: dict) -> bytes:
    """The workbook of ``batch``: a row for each of its topics, in its order, with what the batch already holds of each (the
    analyst's kept fit and reason, an assignee, a proposal)."""
    rows = batch.get("topics") or []
    ids = _lb().source.row_ids(rows)
    return _xw(hub).workbook(columns(hub), [_row(hub, r, ident) for r, ident in zip(rows, ids)], sheet=SHEET)


def current(hub, batch: dict) -> bytes | None:
    """The batch's workbook as people left it: the copy open in the office editor that is not yet a version (what the lead has
    picked but not yet closed), else the file the batch holds; None when it holds none."""
    from nova.integrations import wopi
    att = batch.get(FIELD)
    blob = att.get("blob") if isinstance(att, dict) else None
    if not (isinstance(blob, str) and blob):
        return None
    ref = f"{batch.get('resourceType') or 'SbirBatch'}/{batch.get('id')}"
    for sess in hub.db[wopi.DRAFTS].find({"ref": ref, "field": FIELD, "base": blob}):
        if sess.get("working"):
            got = hub.db.get_file(sess["working"])
            if got:
                return got[0]
    got = hub.db.get_file(blob)
    return got[0] if got else None


def attach(hub, actor: dict, ref: str, batch: dict, data: bytes) -> dict:
    """``data`` kept as a file of the batch (named after it), for ``hub.update_record(..., {"workbook": <this>})``."""
    return hub.add_file(actor, ref.split("/", 1)[0], data, file_name(batch), XLSX)


def check_person(hub, mid: str, holders: set[str], where: str) -> tuple[str, str]:
    """``(member id, "")`` when ``mid`` is an active person holding ``sbir-sme`` (``holders``: their ids), else ``("", what is
    wrong, in words)``, the person placed as ``where`` says ("row 3, for N252-001")."""
    try:
        m = hub.member(mid)
    except Exception:  # noqa: BLE001 - an id of nobody
        m = None
    name = str((m or {}).get("name") or mid)
    if m is None or m.get("status") != "active" or m.get("kind") != "person":
        return "", f"{name} ({where}) is not an active person of the organization: assign a person who is."
    if m["id"] not in holders:
        return "", f"{name} ({where}) does not hold the subject-matter expert role: assign someone who does."
    return m["id"], ""


def _rows(hub, data: bytes) -> tuple[list[str], list[tuple[int, dict]]]:
    """The sheet's headers and rows, each row's cells keyed by header, case aside."""
    headers, rows = _xw(hub).read_rows(data, SHEET)
    return [h.casefold() for h in headers], [(n, {k.casefold(): _one(v) for k, v in cells.items()}) for n, cells in rows]


def fill_review(hub, data: bytes, notes: dict[str, dict]) -> bytes:
    """The workbook with the kept review written into the rows of the topics it assessed: ``notes`` is the review by topic id,
    case aside (``pages.review_notes``: ``fit``, ``pursue``, ``reason``), and each row whose Topic it names gets its Fit, its
    Recommended (Yes or No) and its Reason. Every other cell, a person's own words in any column included, stays as it was."""
    _, rows = _rows(hub, data)
    edits = {}
    for n, cells in rows:
        got = notes.get(cells.get(TOPIC.casefold(), "").casefold())
        if got:
            edits.update({(n, FIT): FITS.get(got["fit"], got["fit"]), (n, RECOMMENDED): "Yes" if got["pursue"] else "No",
                          (n, REASON): got["reason"]})
    return _xw(hub).set_cells(data, edits, SHEET)


def assignments(hub, batch: dict, data: bytes) -> tuple[list[tuple[int, str, str]], list[str]]:
    """``(assignments, problems)`` for accepting ``batch`` from the workbook ``data``: each assignment ``(row index of the batch's topics, member id, the topic's id)`` in the batch's order; each problem in
    words naming the workbook's row (an assignee who is not an active person holding ``sbir-sme``, a row whose topic is not one of
    the batch's, a topic assigned in two rows, nothing assigned). An Assignee is a member id, case aside."""
    lb = _lb()
    try:
        headers, rows = _rows(hub, data)
    except ValueError as exc:
        return [], [f"The topics workbook could not be read: {exc}"]
    missing = [h for h in (TOPIC, ASSIGNEE) if h.casefold() not in headers]
    if missing:
        return [], [f"The topics workbook has no column headed {' or '.join(missing)} in its first row: put it back as it was."]
    tops = batch.get("topics") or []
    ids = lb.source.row_ids(tops)
    index = {ident.casefold(): k for k, ident in enumerate(ids)}
    holders = {m["id"] for m in hub.active_holders("sbir-sme")}
    members = {str(m["id"]).casefold(): m["id"] for m in hub.members()}
    picks, bad, first = [], [], {}
    for n, cells in rows:
        who = cells.get(ASSIGNEE.casefold(), "")
        if not who:
            continue
        topic = cells.get(TOPIC.casefold(), "")
        k = index.get(topic.casefold())
        if k is None:
            named = f"names {topic}, which is not a topic of this batch" if topic else "names no topic"
            bad.append(f"Row {n} of the topics workbook is assigned to {who} but {named}: put its topic back as it was, or clear its Assignee.")
            continue
        if k in first:
            bad.append(f"Rows {first[k]} and {n} of the topics workbook both assign {ids[k]}: assign each topic in one row.")
            continue
        first[k] = n
        mid, why = check_person(hub, members.get(who.casefold(), who), holders, f"row {n}, for {ids[k]}")
        if why:
            bad.append(why)
        else:
            picks.append((k, mid, ids[k]))
    if bad:
        return [], bad
    if not picks:
        return [], [NONE_ASSIGNED]
    return sorted(picks), []


def write_proposals(hub, data: bytes, made: list[tuple[str, str, str]]) -> bytes:
    """The workbook with each proposal made (``made``: ``[(the topic's id, SbirProposal/<id>, its key)]``, as
    ``assign.act_accept_batch`` makes them) written as its key into the Proposal column of the row that assigned its topic."""
    keys = {ident.casefold(): key for ident, _, key in made}
    _, rows = _rows(hub, data)
    edits = {(n, PROPOSAL): keys[cells.get(TOPIC.casefold(), "").casefold()] for n, cells in rows
             if cells.get(ASSIGNEE.casefold()) and cells.get(TOPIC.casefold(), "").casefold() in keys}
    return _xw(hub).set_cells(data, edits, SHEET)

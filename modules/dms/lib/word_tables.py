"""A record's table field written into its Word file as a table, with a drop-down of people in a column, and what people chose
read back, as two actions any workflow's edge may call (the settings are the edge's params, so the workflow editor sets them).

``dms.write-table`` writes the rows of a table field of the record (the run's, or ``record``) into the record's Word file (``file``,
the field that holds it) as a table: in the place tagged ``place`` (a template's field on a line of its own), or at the end of the
file under ``heading`` when the file has no such place. Each column is a ``label`` and the row's ``field`` it shows; a column may
also have a ``link`` (the row's field holding an address, which makes its words a link), a ``group`` (a drop-down of the active
people in it, shown by name, their member id the value, and an empty choice ``none`` first; ``role`` is its older name) and a
``weight`` (its relative width). The first column's cell holds its words in a field tagged ``<key field>:<key>`` so a row is found again by its key (the
key field's words, or ``<key_extra field>/<key>`` for a row whose key another row has too), never by its place in the table.
Called again, it updates the table it finds in place: each row's cells are set from the row's values (a value that is empty
leaves the cell as it is, and never replaces a choice a person made), and only the columns the call lists are touched; with
``make`` false it never makes a table. What people left open in the office editor is saved first, as the record's own writes do.

``dms.read-table-choices`` reads the drop-downs of one column back from the record's Word file into the row field of the table
field, row by row by key: the person chosen (checked: an active person in the ``group``) becomes the row's value, and
"not assigned" empties it. It refuses in words, naming each row by its key and its ``title`` field, before it writes anything."""

import json
import re

from nova import schema

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ALL_CHOSEN = "Correct the choices in the Word document, then try again."
NONE_WORDS = "Not assigned"


# ----------------------------------------------------------------------------------------------------------- the params
def _one(text) -> str:
    return " ".join(str(text or "").split())


def _list(raw, what: str) -> list[dict]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else []
        except ValueError:
            raise ValueError(f"{what} is a list of columns, as JSON.") from None
    if not isinstance(raw, list) or not all(isinstance(c, dict) and _one(c.get("label")) and _one(c.get("field")) for c in raw):
        raise ValueError(f"{what} is a list of columns, each with a label and the row's field it shows.")
    return raw


def _record(hub, run, params) -> tuple[str, dict]:
    ref = schema.ref_text(params.get("record")) or str(run.get("record") or "").strip()
    rec = hub.records.read(*ref.split("/", 1)) if "/" in ref else None
    if rec is None:
        raise ValueError("Name the record whose Word file holds the table: Type/<id>.")
    return ref, rec


def table_of(hub, rec: dict, field: str) -> tuple[dict, dict]:
    """``(the table field's spec, its columns by name)``."""
    rt = hub.type_for(hub.record_type(rec["resourceType"]), rec)
    spec = rt.field(_one(field)) if field else None
    if spec is None or spec.get("type") != "table":
        raise ValueError(f"{(rt.label or rt.id)} has no table field named {field!r}.")
    return spec, {c["name"]: c for c in spec.get("columns") or []}


def keys_of(rows: list[dict], key: str, extra: str = "") -> list[str]:
    """What names each row, parallel to ``rows``: its ``key`` field's words, or ``<extra field>/<key>`` when another row of the table
    has the same words (two rows are never named alike)."""
    count: dict = {}
    for r in rows:
        k = _one(r.get(key)).casefold()
        count[k] = count.get(k, 0) + 1
    return [_one(r.get(key)) if count[_one(r.get(key)).casefold()] == 1 or not extra else f"{_one(r.get(extra))}/{_one(r.get(key))}"
            for r in rows]


# ------------------------------------------------------------------------------------------- the record's Word file
def save_open_edits(hub, ref: str) -> None:
    """What people are writing in the record's Word file in the office editor, saved as a version now (as the last of them to change
    it, as the editor's own save would be), so what is written next starts from it. It never fails: a copy that cannot be saved
    here stays for the editor to save."""
    from nova.hub import HubError
    from nova.integrations import wopi
    w = None
    for sess in list(hub.db[wopi.DRAFTS].find({"ref": ref, "working": {"$ne": None}})):
        who = sess.get("editors") or sess.get("joined") or []
        try:
            m = hub.member(who[-1]) if who else None
            if m and m.get("status") == "active":
                w = w or wopi.Wopi(hub, None)
                w.commit(m, sess, reason="before the workflow's write")
        except HubError:
            pass


def file_as_left(hub, ref: str, file_field: str) -> tuple[dict, bytes | None]:
    """``(the record, its Word file's bytes)`` as people left them: what was open in the office editor saved first; the bytes are None
    when the record holds no readable file."""
    save_open_edits(hub, ref)
    rec = hub.records.read(*ref.split("/", 1)) or {}
    att = rec.get(file_field)
    blob = att.get("blob") if isinstance(att, dict) else None
    got = hub.db.get_file(blob) if isinstance(blob, str) and blob else None
    return rec, (got[0] if got else None)


def current_file(hub, ref: str, rec: dict, file_field: str) -> bytes | None:
    """The record's Word file as people have it now, for a read that writes nothing: the copy open in the office editor that is
    not yet a version (what has been written but not saved), else the file the record holds; None when it holds none."""
    from nova.integrations import wopi
    att = rec.get(file_field)
    blob = att.get("blob") if isinstance(att, dict) else None
    if not (isinstance(blob, str) and blob):
        return None
    for sess in hub.db[wopi.DRAFTS].find({"ref": ref, "field": file_field, "base": blob}):
        got = hub.db.get_file(sess["working"]) if sess.get("working") else None
        if got:
            return got[0]
    got = hub.db.get_file(blob)
    return got[0] if got else None


def _is_word(rec: dict, file_field: str) -> bool:
    att = rec.get(file_field)
    return isinstance(att, dict) and str(att.get("name") or "").lower().endswith((".docx", ".docm"))


# ----------------------------------------------------------------------------------------------------- what a cell says
def _member_name(hub, v) -> str:
    mid = _one(v.get("reference") if isinstance(v, dict) else v).removeprefix("member:").removeprefix("Member/")
    if not mid:
        return ""
    try:
        return _one(hub.member(mid)["name"]) or mid
    except Exception:  # noqa: BLE001 - a member that is gone: its id says who
        return mid


def shown(hub, spec: dict, v) -> str:
    """A row value as the words of a cell: yes or no, a person's name, a record's key, a choice with its first letter capital."""
    if v in (None, "", []):
        return ""
    kind = (spec or {}).get("type")
    if kind == "boolean":
        return "Yes" if v is True else "No"
    if kind == "member":
        return _member_name(hub, v)
    if kind == "reference":
        ref = v.get("reference") if isinstance(v, dict) else v
        return (hub.key_of(ref) or str(ref).split("/", 1)[-1]) if isinstance(ref, str) and "/" in ref else _one(ref)
    text = _one(v)
    return text[:1].upper() + text[1:] if kind == "choice" else text


def group_of(spec: dict) -> str:
    """The group a column or a call names: ``group``, or ``role``, its older name."""
    return _one(spec.get("group")) or _one(spec.get("role"))


def people(hub, group: str) -> list[dict]:
    """The active people in ``group``, by member id."""
    return sorted(hub.active_holders(group, persons_only=True), key=lambda m: str(m["id"]))


def choices_for(hub, group: str, none: str) -> list[tuple[str, str]]:
    """What a drop-down of the people in ``group`` offers, ``(words, member id)``: ``none`` (value empty) first, then each person by
    name (two people with the same name are told apart by their id)."""
    out = [(none, "")]
    names = [_one(m.get("name")) or str(m["id"]) for m in people(hub, group)]
    for m, name in zip(people(hub, group), names):
        out.append((f"{name} ({m['id']})" if names.count(name) > 1 else name, str(m["id"])))
    return out


# ------------------------------------------------------------------------------------------------------ writing a table
def act_write_table(engine, run, step, params, actor):
    """``dms.write-table``: see this file's words. Never fails for a record with no Word file, or a file whose table cannot be
    written: it says what it did not do."""
    hub = engine.hub
    ref, rec = _record(hub, run, params)
    ww, wc, flat = lib.word_write, lib.word_controls, lib.office_flip   # noqa: F821
    file_field = _one(params.get("file")) or "file"
    spec, by_name = table_of(hub, rec, params.get("field"))
    columns = _list(params.get("columns"), "columns")
    key, extra = _one(params.get("key")), _one(params.get("key_extra"))
    rows = [r for r in rec.get(spec["name"]) or [] if isinstance(r, dict)]
    if not rows:
        return {"written": False, "summary": f"The {spec.get('label') or spec['name']} table has no rows, so none was written."}
    rec, data = file_as_left(hub, ref, file_field)
    if data is None or not _is_word(rec, file_field):
        return {"written": False, "summary": "The record has no Word file to write the table in."}
    keys = keys_of(rows, key, extra) if key else [""] * len(rows)
    held = set()
    try:
        zf = flat.open_zip(data, "The Word file")
        held = {c.tag for c in wc.scan(ww._main(zf)[1]) if c.tag}
    except flat.OfficeError as exc:
        return {"written": False, "summary": f"The table was not written: {exc}"}
    meet = [(i, k) for i, k in enumerate(keys) if key and f"{key}:{k}" in held]
    placed = 0
    try:
        if meet:   # the table is there already: its cells are set in place, a row by its key
            for i, k in meet:
                row, words, pick = rows[i], {}, []
                for col in columns:
                    cs = by_name.get(col["field"]) or {}
                    if group_of(col):
                        if _one(row.get(col["field"])):
                            pick.append((f"{col['field']}:{k}", str(row[col["field"]])))
                    elif col["field"] != key:
                        text = shown(hub, cs, row.get(col["field"]))
                        if text:
                            words[_one(col["label"])] = text
                if words:
                    data = ww.set_row_cells(data, f"{key}:{k}", words)
                for tag, value in pick:
                    if tag in held:
                        data = ww.choose(data, tag, value)
            placed = len(meet)
            what = f"Updated {placed} row(s) of the table in the Word file."
        elif params.get("make") is False:
            return {"written": False, "summary": "The Word file has no such table, so none was made."}
        else:
            header = [_one(c["label"]) for c in columns]
            built = []
            for i, row in enumerate(rows):
                cells = []
                for n, col in enumerate(columns):
                    cs = by_name.get(col["field"]) or {}
                    if group_of(col):
                        pick = {"tag": f"{col['field']}:{keys[i]}", "alias": f"{_one(col['label'])} for {keys[i] or i + 1}",
                                "items": choices_for(hub, group_of(col), _one(col.get("none")) or NONE_WORDS),
                                "value": _one(row.get(col["field"]))}
                        cells.append({"choose": pick})
                        continue
                    cell = {"text": shown(hub, cs, row.get(col["field"]))}
                    if _one(col.get("link")) and _one(row.get(col["link"])):
                        cell["link"] = _one(row[col["link"]])
                    if n == 0 and key and col["field"] == key:
                        cell.update(tag=f"{key}:{keys[i]}", alias=f"{_one(col['label'])} {keys[i]}")
                    cells.append(cell)
                built.append({"cells": cells})
            weights = [int(c.get("weight") or 0) or 10 for c in columns]
            data = ww.put_table(data, _one(params.get("place")), header, built,
                                heading=_one(params.get("heading")) or _one(spec.get("label")),
                                size=int(float(params.get("size") or 9) * 2), weights=weights)
            what = f"Wrote the {spec.get('label') or spec['name']} table in the Word file: {len(rows)} row(s)."
    except (flat.OfficeError, ValueError, KeyError) as exc:
        why = _one(" ".join(getattr(exc, "problems", None) or [str(exc)]))[:300]
        return {"written": False, "summary": f"The table in the Word file was left as it was: {why}"}
    att = rec[file_field]
    new = hub.add_file(actor, rec["resourceType"], data, att.get("name") or "document.docx", DOCX)
    hub.update_record(actor, ref, {file_field: new}, run_id=run.get("id"), comment=what)
    return {"written": True, "summary": what}


# ------------------------------------------------------------------------------------------------ reading the choices back
def read_choices(hub, rec: dict, data: bytes | None, spec: dict, params: dict) -> tuple[list[dict], list[str], list[str]]:
    """``(rows, problems, chosen)`` for the table field ``spec`` of ``rec`` and its Word file ``data``: the rows with the chosen member
    id in the row field ``column`` (taken out where "not assigned" is chosen), each problem in words naming the row by its key and its
    ``title`` field, and the keys of the rows with a person chosen."""
    ww = lib.word_write   # noqa: F821
    column, group = _one(params.get("column")), group_of(params)
    key, extra, title = _one(params.get("key")), _one(params.get("key_extra")), _one(params.get("title"))
    by_name = {c["name"]: c for c in spec.get("columns") or []}
    label = _one((by_name.get(column) or {}).get("label")) or column
    rows = [dict(r) for r in rec.get(spec["name"]) or [] if isinstance(r, dict)]
    keys = keys_of(rows, key, extra)
    index = {k.casefold(): i for i, k in enumerate(keys)}
    missing = _one(params.get("missing")) or (f"The Word document has no drop-down lists for {label}: it was made without them, "
                                              f"so nothing can be read from it.")
    if data is None:
        return rows, [f"The record has no Word file to read the {label} choices from."], []
    try:
        lists = [f for f in ww.fields(data) if f["kind"] == "drop-down-list" and f["tag"].startswith(f"{column}:")]
    except lib.office_flip.OfficeError as exc:   # noqa: F821
        return rows, [f"The Word file could not be read: {exc}"], []
    if not lists:
        return rows, [missing], []
    holders = {m["id"] for m in hub.active_holders(group)} if group else None
    group_name = group
    if group:
        try:
            group_name = _one(hub.role(group).get("name")) or group
        except Exception:  # noqa: BLE001 - a group no longer defined: its id
            group_name = group
    members = {str(m["id"]).casefold(): m["id"] for m in hub.members()}
    problems, chosen, seen = [], [], {}
    for f in lists:
        name = f["tag"][len(column) + 1:]
        i = index.get(name.casefold())
        if i is None:
            problems.append(f"A drop-down in the Word document is for {name}, which is not a row of the table: put it back as it was.")
            continue
        words = f"{keys[i]}, {_one(rows[i].get(title))}" if title and _one(rows[i].get(title)) else keys[i]
        if i in seen:
            problems.append(f"{keys[i]} has two drop-downs for {label} in the Word document: keep one.")
            continue
        seen[i] = True
        if f["value"] is None:
            problems.append(f"The {label} choice for {words} cannot be read: choose again from the list.")
            continue
        if not f["value"]:
            rows[i].pop(column, None)
            continue
        mid = members.get(f["value"].casefold(), f["value"])
        try:
            m = hub.member(mid)
        except Exception:  # noqa: BLE001 - an id of nobody
            m = None
        who = _one((m or {}).get("name")) or f["value"]
        if m is None or m.get("status") != "active" or m.get("kind") != "person":
            problems.append(f"{who} ({label} for {words}) is not an active person of the organization: choose a person who is.")
        elif holders is not None and m["id"] not in holders:
            problems.append(f"{who} ({label} for {words}) is not in the {group_name} group: choose someone who is.")
        else:
            rows[i][column] = m["id"]
            chosen.append(keys[i])
    return rows, problems, chosen


def check_choices(hub, rec: dict, data: bytes | None, spec: dict, params: dict) -> tuple[list[dict], list[str], str]:
    """``(rows, chosen, refusal)``: :func:`read_choices` with the refusal made whole, in words (``refusal`` leading it, ``none`` when
    nobody is chosen); "" when nothing is refused."""
    rows, problems, chosen = read_choices(hub, rec, data, spec, params)
    none = _one(params.get("none"))
    if not problems and not chosen and none:
        problems = [none]
    if not problems:
        return rows, chosen, ""
    only_none = not chosen and problems == [none]
    return rows, chosen, " ".join(x for x in [_one(params.get("refusal")), *problems, "" if only_none else ALL_CHOSEN] if x)


def act_read_table_choices(engine, run, step, params, actor):
    """``dms.read-table-choices``: see this file's words. Refused in words, nothing written, when a choice is wrong, a drop-down is
    not a row's, the file holds none (``missing`` says so in the workflow's words), or nobody is chosen when ``none`` says what to
    do about it (the refusal is that text). ``refusal`` leads each refusal."""
    hub = engine.hub
    ref, rec = _record(hub, run, params)
    spec, _ = table_of(hub, rec, params.get("field"))
    rec, data = file_as_left(hub, ref, _one(params.get("file")) or "file")
    rows, chosen, refusal = check_choices(hub, rec, data, spec, params)
    if refusal:
        raise ValueError(refusal)
    hub.update_record(actor, ref, {spec["name"]: rows}, run_id=run.get("id"),
                      comment=f"Read the choices in the Word document: {len(chosen)} chosen")
    return {"chosen": chosen, "summary": f"Read the {_one(params.get('column'))} choices in the Word document: {len(chosen)} chosen."}


ACTIONS = {"dms.write-table": act_write_table, "dms.read-table-choices": act_read_table_choices}

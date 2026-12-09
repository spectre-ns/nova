"""Document control, templates: a released Word document with fill-in fields (content controls) is filled through
Collabora and filed as a new draft document. This file holds what the dms-template-fill workflow runs: the start
guard, the action that reads the template's fields, the guard on the values a person or an agent gives, the action
that fills the file and files the draft, and the stand-in answer.

Collabora is the core's (``nova.integrations.collabora``); what a template is, who may fill one and where the result
goes is this module's."""

import json
import re

from nova import filetext

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
KINDS = {"plain-text": "text", "rich-text": "text (its words only, no formatting)", "drop-down-list": "one of its choices",
         "combo-box": "one of its choices, or other words", "date": "a date as it should read in the document"}
MAX_TEXT = 6000  # characters of the template's words handed to whoever fills it
MAX_VALUES = 200000  # characters of an answer (the skill's field says the same)


def _cool():
    from nova.integrations import collabora
    return collabora


def _ref(v) -> str:
    return str(v.get("reference") or "") if isinstance(v, dict) else str(v or "")


def template_problems(hub, doc: dict | None) -> list[str]:
    """Why ``doc`` (a Document record) is not one that can be filled now, in words; [] when it can. Only a document in
    force that its author marked as a template, with a Word file, is filled: a draft or a superseded template is not,
    and nothing is filled where Collabora is not set up."""
    if doc is None:
        return ["There is no such document."]
    name = hub.short_title(doc)
    if not doc.get("template"):
        return [f"{name} is not a template: its author marks a document as one on its page (Template)."]
    if doc.get("status") != "released":
        return [f"{name} is a template that is not in force (it is {doc.get('status') or 'new'}): only a released "
                f"template is filled."]
    att = doc.get("file") if isinstance(doc.get("file"), dict) else None
    if not att or not att.get("blob"):
        return [f"{name} has no file: a template is a Word file (.docx) with fill-in fields."]
    ext = filetext.extension(att.get("name") or "") or _cool().extension("", att.get("contentType") or "")
    if ext != "docx":
        return [f"{name}'s file is not a Word document (.docx): only a .docx template is filled."]
    if not _cool().convert_url():
        return [_cool().NOT_CONFIGURED]
    return []


def start_guard(values, ctx, hub=None) -> list[str]:
    """``trigger.start_guard`` of dms-template-fill: said in words before anything is made."""
    ref = str((ctx.get("run") or {}).get("record") or "")
    doc = hub.records.read(*ref.split("/", 1)) if hub is not None and ref.startswith("Document/") else None
    if hub is None:
        return []
    if not str(values.get("title") or "").strip():
        return ["Give the new document a title."]
    return template_problems(hub, doc)


def _template(hub, ref: str) -> tuple[dict, bytes]:
    """The released template and its file's bytes, or a ValueError in words."""
    ref = _ref(ref)
    doc = hub.records.read(*ref.split("/", 1)) if ref.startswith("Document/") else None
    problems = template_problems(hub, doc)
    if problems:
        raise ValueError(problems[0])
    got = hub.db.get_file(doc["file"]["blob"])
    if got is None:
        raise ValueError(f"{hub.short_title(doc)}'s file is not there.")
    return doc, got[0]


def read_fields(data: bytes) -> dict:
    """What a doer is told of a template: ``fields`` (one per tag: ``tag``, ``alias``, ``kind``, ``times`` it appears,
    ``around``: the template's own words by it), ``skipped`` (what is left alone, in words) and ``text``: the
    template's words, cut at :data:`MAX_TEXT`. Raises the Collabora error, in words."""
    cool = _cool()
    controls = cool.structure(data, "docx")
    around: dict[str, list[str]] = {}
    for c in filetext.docx_controls(data):
        lines = around.setdefault(c["tag"], [])
        if c["around"] not in lines and len(lines) < 3:
            lines.append(c["around"])
    fields, skipped = {}, []
    for c in controls:
        who = c["alias"] or c["tag"] or f"field {c['index'] + 1}"
        if not c["tag"]:
            skipped.append(f"{who} has no tag, so it cannot be filled: its author gives it one in Word.")
        elif c["type"] in cool.FILLABLE:
            f = fields.setdefault(c["tag"], {"tag": c["tag"], "alias": c["alias"], "kind": KINDS.get(c["type"], c["type"]),
                                             "times": 0, "around": around.get(c["tag"], [])})
            f["times"] += 1
        else:
            what = cool.SKIPPED.get(c["type"]) or f"a field of a kind ({c['type'] or 'unknown'}) that is not filled"
            skipped.append(f"{who} is {what}: it stays as the template has it.")
    text = cool.convert(data, "docx", "txt")
    words = text.decode("utf-8", "replace").lstrip("﻿").strip() if text else ""
    return {"fields": list(fields.values()), "skipped": list(dict.fromkeys(skipped)),
            "text": words[:MAX_TEXT] + (" ..." if len(words) > MAX_TEXT else "")}


def act_fields(engine, run, step, params, actor):
    """``dms.template-fields``: the released template's fields and its words, for whoever supplies the values."""
    doc, data = _template(engine.hub, params.get("template") or run.get("record"))
    got = read_fields(data)
    got["summary"] = (f"{engine.hub.short_title(doc)} has {len(got['fields'])} field(s) to fill"
                      + (f" and {len(got['skipped'])} it leaves alone." if got["skipped"] else "."))
    return got


def parse_values(raw, tags: list[str]) -> tuple[dict | None, list[str]]:
    """The answer (a JSON object, as text or already one) against the template's tags: ``(values, problems)``. An
    unknown tag and a missing tag are each named; a value may be long, and ``""`` leaves its field blank."""
    if isinstance(raw, dict):
        got = raw
    else:
        text = str(raw or "").strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()  # a model fences its JSON
        try:
            got = json.loads(text)
        except ValueError:
            return None, ['The values are a JSON object with a text for each field, keyed by its tag, e.g. {"%s": "..."}.'
                          % (tags[0] if tags else "tag")]
    if not isinstance(got, dict):
        return None, ["The values are a JSON object keyed by each field's tag, not a list or a single value."]
    problems = []
    unknown = [k for k in got if k not in tags]
    if unknown:
        problems.append(f"These are not fields of the template: {', '.join(map(str, unknown))} "
                        f"(its fields are {', '.join(tags)}).")
    missing = [t for t in tags if t not in got]
    if missing:
        problems.append(f'No value for: {", ".join(missing)} (give "" to leave a field blank).')
    bad = [k for k, v in got.items() if k in tags and (isinstance(v, (bool, list, dict)) or v is None)]
    if bad:
        problems.append(f"The value of {', '.join(bad)} is not text.")
    if problems:
        return None, problems
    return {k: str(v) for k, v in got.items()}, []


def guard_values(values, ctx, hub=None) -> list[str]:
    """The hard rule on the values someone gives for a template: a text for every field the template has (named by
    its tag, pictures left out) and for no other."""
    shown = ((ctx.get("context") or {}).get("fields") or {})
    fields = shown.get("fields") if isinstance(shown, dict) else None
    if fields is None:
        return ["The template's fields were not read, so the values cannot be checked."]
    got, problems = parse_values(values.get("values"), [f["tag"] for f in fields])
    if got is not None and not any(v.strip() for v in got.values()):
        problems.append("Every value is empty, so nothing would be filled: give words for at least one field.")
    return problems


def act_fill(engine, run, step, params, actor):
    """``dms.fill-template``: fill the released template with ``values`` (a JSON object keyed by tag) through
    Collabora and file the result as a new draft Document, ``title``, kept by ``keeper``, that names the template (and
    ``record``, what it is for). Returns the new document's reference."""
    hub = engine.hub
    cool = _cool()
    doc, data = _template(hub, params.get("template") or run.get("record"))
    title = str(params.get("title") or "").strip()
    if not title:
        raise ValueError("Give the new document a title.")
    controls = cool.structure(data, "docx")
    tags = [c["tag"] for c in controls if c["tag"] and c["type"] in cool.FILLABLE]
    values, problems = parse_values(params.get("values"), list(dict.fromkeys(tags)))
    if problems:
        raise ValueError(" ".join(problems))
    by_index = {c["index"]: values[c["tag"]] for c in controls if c["tag"] in values and c["type"] in cool.FILLABLE}
    made = cool.fill(data, "docx", by_index)
    att = hub.add_file(actor, "Document", made, f"{title}.docx", DOCX)
    about = _ref(params.get("record"))
    target = hub.records.read(*about.split("/", 1)) if "/" in about else None
    lines = [f"Filled from the template [[Document/{doc['id']}|{hub.short_title(doc)}]] on {engine.now().date().isoformat()}."]
    if target is not None:
        lines.append(f"It is for [[{about}|{hub.short_title(target)}]].")
    where = {k: doc[k] for k in ("owned_by", "parent") if doc.get(k)}  # kept beside the template
    new = hub.create_record(actor, "Document", {
        **where, "title": title, "keeper": params.get("keeper"), "file": att,
        "change_summary": f"First issue, filled from the template {hub.short_title(doc)}.",
        "body": "\n\n".join(lines),
    }, run_id=run["id"])
    ref = f"Document/{new['id']}"
    return {"reference": ref, "id": new["id"], "blob": att["blob"],
            "summary": f"Filled {hub.short_title(doc)} and filed {ref} as a draft."}


def standin_values(ctx) -> dict:
    """The stand-in model's values: a short line for each field, from its name. A person or a model writes the real ones."""
    shown = ((ctx.get("context") or {}).get("fields") or {})
    fields = shown.get("fields") if isinstance(shown, dict) else None
    if not fields:
        return {"answer": {}, "escalate": True, "reason": "the template's fields were not read"}
    values = {f["tag"]: f"{f.get('alias') or f['tag']} (to be written)" for f in fields}
    return {"answer": {"values": json.dumps(values, ensure_ascii=False)}, "reason": "a line for each field of the template"}


ACTIONS = {"dms.template-fields": act_fields, "dms.fill-template": act_fill}
GUARDS = {"dms-template-values": guard_values, "dms.template-start": start_guard}
STANDINS = {"dms-template-values": standin_values}

"""JSON Schemas of the definitions, for an editor to complete and check them as they are written.

``nova schema export`` writes one schema for each kind of definition (a record type, a workflow, a view, a skill, a block,
an overlay's ``pack.json``, a module's ``module.json``, a connector's ``connector.json``, the base organization's
``base.json``, and what a module adds to another's definition) into ``docs/schema/``. A file points at one with
``"$schema": "<relative path>"``; that key is dropped where a definition is read, as ``remark`` is.

The schemas are made from the lists the checks themselves use (``schema.KEYS`` for a record type, ``states.KEYS`` for a
workflow, ``views.TOP``...), so they say what Nova accepts and cannot drift from it. A table whose keys the checks refuse
unknown ones of is ``additionalProperties: false``; one they do not check is left open, listing the keys it is known to
take. ``remark`` (text, or a list of lines) and ``$schema`` are allowed on every table. :func:`validate` checks data against
a schema as made here (the subset of JSON Schema these use), for the test that holds every shipped definition to them.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import pack as packmod
from . import blocks, schema, states, views

DRAFT = "https://json-schema.org/draft/2020-12/schema"
TEXT = {"anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]}   # text, or its lines
ANY: dict = {}


def _table(keys, props: dict | None = None, *, closed: bool, top: bool = False, title: str = "") -> dict:
    """An object that may hold ``keys`` (each with the schema ``props`` gives it, else any), ``remark`` among them."""
    p = {k: (props or {}).get(k, ANY) for k in sorted(keys)}
    p["remark"] = TEXT
    if top:
        p["$schema"] = {"type": "string"}
    out: dict = {"type": "object", "properties": p}
    if title:
        out["title"] = title
    if closed:
        out["additionalProperties"] = False
    return out


def _list(item: dict) -> dict:
    return {"type": "array", "items": item}


def _obj(**props) -> dict:
    return _table(props, props, closed=False)


def _prose(*names: str) -> dict:
    return {n: TEXT for n in names}


# ------------------------------------------------------------------------------------------------ the record type
def _type() -> dict:
    k = schema.KEYS
    # ``drop``: a type under another drops one of its parent's moves (``schema._lifecycle_narrowed``)
    transition = _table(k["transition"], {"from": {"type": ["string", "array"]}, "label": TEXT,
                                          "drop": {"type": "boolean"}}, closed=True)
    lifecycle = _table(k["lifecycle"], {"transition": _list(transition), "final": _list({"type": "string"}),
                                        "gone": _list({"type": "string"}),
                                        "edit_by": {"type": "object"}, "comment_by": {"type": "object"}, "obsolete": {"type": "object"},
                                        "states": _list({"type": "string"}), "labels": {"type": "object"},
                                        "tones": {"type": "object"}}, closed=True)
    field = _table(k["field"], {"name": {"type": "string"}, "type": {"type": "string"},
                                "choices": {"type": "array"}, "help": TEXT,
                                "required": {"type": ["boolean", "string"]}}, closed=True)
    tab = _table(k["tab"], {"fields": _list({"type": "string"})}, closed=True)
    screen = _table(k["screen"], {"tab": _list(tab), "fields": _list({"type": "string"}), "on": _list({"type": "string"})},
                    closed=True)
    root = {"field": _list(field), "lifecycle": lifecycle, "screen": _list(screen),
            "signature": _list(_table(k["signature"], closed=True)),
            "link": _list(_table(k["link"], closed=True)), "links": {"type": "object"},
            "check": _list(_table(k["check"], {"message": TEXT}, closed=True)),
            "also": {"type": "object"}, "summary": TEXT, "id": {"type": "string"}, "extends": {"type": "string"},
            "abstract": {"type": "boolean"}, "one_file": {"type": "boolean"}}
    out = _table(k[""], root, closed=True, top=True, title="A Nova record type")
    out["required"] = ["id"]
    return out


# ------------------------------------------------------------------------------------------------------ a workflow
def _workflow() -> dict:
    k = states.KEYS
    work = _table(k["work"], {"instructions": TEXT, "fields": {"type": "array"}}, closed=True)
    auto = _table(k["automation"], {"params": {"type": "object"}}, closed=True)
    state = _table({"id", "label", "tone", "help", "work", "remark"}, {"work": _list(work), "id": {"type": "string"}},
                   closed=False)
    edge = _table({"id", "label", "from", "to", "when", "do", "help", "outcome", "remark"}, {"do": _list(auto)}, closed=False)
    root = {"trigger": _table(k["trigger"], {"starters": {"type": "array"}}, closed=True),
            "start": _table(k["start"], {"do": _list(auto)}, closed=True), "state": _list(state), "edge": _list(edge),
            "summary": TEXT, "id": {"type": "string"}, "title": {"type": "string"}, "input": {"type": "array"}}
    out = _table(k["workflow"] | {"steps"}, root, closed=True, top=True, title="A Nova workflow")
    out["required"] = ["id", "title"]
    return out


def _view() -> dict:
    widget = _table(set(views.WIDGET_KEYS) | {"where", "remark"}, {"columns": {"type": "array"}, "grid": {"type": "object"}},
                    closed=False)
    out = _table(set(views.TOP) | {"widget"}, {"widget": _list(widget), "summary": TEXT, "id": {"type": "string"},
                                              "roles": _list({"type": "string"})}, closed=False, top=True,
                 title="A Nova view")
    out["required"] = ["id", "title"]
    return out


def _skill() -> dict:
    out = _table({"id", "title", "instructions", "output", "reading", "organization_rules"},
                 {**_prose("instructions"), "output": {"type": "array"}, "id": {"type": "string"}}, closed=False, top=True,
                 title="A Nova skill")
    out["required"] = ["id", "instructions"]
    return out


def _block() -> dict:
    out = _table({"id", "title", "runtime", "summary", "input", "output", "code", "prompt", "extends", "engine", "target"},
                 {**_prose("summary", "code", "prompt"), "runtime": {"enum": list(blocks.RUNTIMES)},
                  "input": {"type": "array"}, "output": {"type": "array"}}, closed=False, top=True, title="A Nova block")
    out["required"] = ["id", "title", "runtime"]
    return out


# --------------------------------------------------------------------------------------- the files of a unit itself
COMMON = {"roles", "groups", "data_classes", "schemes", "grants", "events", "portal", "calendar", "members", "models", "internet", "shortcuts"}


def _access() -> dict:
    """An organization's ``access``: lists of groups (ids) for each scheme's actions, each workflow's start and exits, and the
    organization's powers (``pack.check_access`` says which groups and schemes exist)."""
    groups = _list({"type": "string"})
    return _table(packmod.ACCESS_KEYS, {
        "schemes": {"type": "object", "additionalProperties": _table(packmod.ACCESS_ACTIONS, dict.fromkeys(packmod.ACCESS_ACTIONS, groups), closed=True)},
        "workflows": {"type": "object", "additionalProperties": _table(
            {"start", "exits"}, {"start": groups, "exits": {"type": "object", "additionalProperties": groups}}, closed=True)},
        "organization": _table(packmod.ORGANIZATION_POWERS, dict.fromkeys(packmod.ORGANIZATION_POWERS, groups), closed=True)},
        closed=True, title="Lists of groups: who may take each action")


def _pack() -> dict:
    keys = (packmod.BASE_KEYS | COMMON | {"organization", "subjects", "types", "role_words", "connectors", "modules", "leave_out",
                                          "requires", "base", "version"})
    return _table(keys, {"requires": _list({"type": "string"}), "organization": {"type": "object"},
                         "subjects": _list(_table(packmod.SUBJECT_KEYS, closed=True)), "roles": {"type": "array"},
                         "groups": {"type": "array"}, "schemes": {"type": "array"}, "access": _access(),
                         "members": {"type": "array"}, "base": {"type": "string"}}, closed=False, top=True,
                  title="A Nova overlay (pack.json)")


def _module() -> dict:
    return _table(COMMON | {"module", "requires"}, {"module": _table(
        {"id", "name", "version", "requires", "requires_core", "summary", "changes", "replaces", "replaces_types",
         "shortcuts"}, {**_prose("summary", "changes"), "id": {"type": "string"}}, closed=False),
        "roles": {"type": "array"}, "groups": {"type": "array"}, "schemes": {"type": "array"}}, closed=False, top=True,
        title="A Nova module (module.json)")


def _connector() -> dict:
    return _table(COMMON | {"connector", "needs"}, {"connector": _table(
        {"id", "name", "version", "needs", "requires_core", "summary", "settings"}, _prose("summary"), closed=False)},
        closed=False, top=True, title="A Nova connector (connector.json)")


def _base() -> dict:
    return _table(packmod.BASE_KEYS, {"base": {"type": "object"}, "requires": _list({"type": "string"})}, closed=True,
                  top=True, title="The base organization (base.json)")


def _extension() -> dict:
    """What a module adds to a type, view or workflow another part owns: lists of tables, and for a type a ``links``
    and an ``also`` table."""
    return {"type": "object", "title": "What a module adds to another part's definition (extends/<kind>/<id>.json)",
            "properties": {"remark": TEXT, "$schema": {"type": "string"}, "links": {"type": "object"},
                           "also": {"type": "object"}},
            "additionalProperties": {"type": ["array", "object"]}}


def schemas() -> dict[str, dict]:
    """``{file name: schema}`` for every kind of definition."""
    out = {"type": _type(), "workflow": _workflow(), "view": _view(), "skill": _skill(), "block": _block(),
           "pack": _pack(), "module": _module(), "connector": _connector(), "base": _base(), "extension": _extension()}
    return {f"{name}.json": {"$schema": DRAFT, "$id": f"{name}.json", **body} for name, body in out.items()}


def export(out: Path) -> list[Path]:
    """Write the schemas into ``out`` (one ``<kind>.json`` each, in the writer's layout); returns the paths."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, body in schemas().items():
        p = out / name
        p.write_text(json.dumps(body, indent=2, ensure_ascii=False) + "\n")
        written.append(p)
    return written


# ------------------------------------------------------------------------------------------------------- the check
def schema_for(path: Path) -> str | None:
    """The schema file that holds a definition file of a unit (by where it is), or None for a file that is none."""
    parts = path.parts
    if path.suffix != ".json":
        return None
    if path.stem in ("pack", "module", "connector", "base") and "extends" not in parts \
            and path.parent.name not in ("types", "workflows", "skills", "blocks", "views"):
        return f"{path.stem}.json"
    if path.parent.parent.name == "extends" or (len(parts) > 2 and parts[-3] == "extends"):
        return "extension.json"
    return {"types": "type.json", "workflows": "workflow.json", "skills": "skill.json", "blocks": "block.json",
            "views": "view.json", "base": "type.json"}.get(path.parent.name)


def validate(sch: dict, data, where: str = "") -> list[str]:
    """What is wrong with ``data`` against a schema made here (``type``, ``properties``, ``additionalProperties``,
    ``items``, ``required``, ``enum``, ``anyOf``): a list of sentences, empty when it fits."""
    out: list[str] = []
    at = where or "the file"
    if "anyOf" in sch and not any(not validate(s, data, where) for s in sch["anyOf"]):
        return [f"{at}: matches none of the allowed forms"]
    t = sch.get("type")
    kinds = [t] if isinstance(t, str) else list(t or [])
    names = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float), "integer": int}
    if kinds and not any(isinstance(data, names[k]) and not (k in ("number", "integer") and isinstance(data, bool))
                         for k in kinds):
        return [f"{at}: should be {' or '.join(kinds)}"]
    if "enum" in sch and data not in sch["enum"]:
        out.append(f"{at}: should be one of {', '.join(map(str, sch['enum']))}")
    if isinstance(data, dict):
        props = sch.get("properties", {})
        for k in sch.get("required", []):
            if k not in data:
                out.append(f"{at}: {k} is required")
        for k, v in data.items():
            here = f"{where}.{k}" if where else k
            if k in props:
                out += validate(props[k], v, here)
            elif sch.get("additionalProperties") is False:
                out.append(f"{at}: {k} is not a key it takes")
            elif isinstance(sch.get("additionalProperties"), dict):
                out += validate(sch["additionalProperties"], v, here)
    if isinstance(data, list) and "items" in sch:
        for i, v in enumerate(data):
            out += validate(sch["items"], v, f"{where}[{i}]")
    return out

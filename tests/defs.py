"""Definition files in tests: read and changed as data, written back in the one layout (``nova/remarks.py``).

A test that changes a module's or an overlay's definition does it here, not by replacing text in the file:

    defs.edit(copy / "pack", lambda d: d["organization"].update(name="Other"))      # pack.json (or pack.toml, still read)
    d = defs.load(modules / "dms" / "views" / "dms-board")                          # the data, remarks and all

A path is given with or without its suffix: ``.json`` is looked for first, then ``.toml``.
"""
from __future__ import annotations

from pathlib import Path

from nova import definitions, remarks


def path_of(p) -> Path:
    """The file a definition is in: the path as it is when it is there, else the same with ``.json``, else ``.toml``."""
    p = Path(p)
    if p.is_file():
        return p
    for suffix in (".json", ".toml"):
        q = p.with_name(p.name + suffix) if p.suffix not in (".json", ".toml") else p.with_suffix(suffix)
        if q.is_file():
            return q
    raise FileNotFoundError(p)


def load(p) -> dict:
    """The file's data, with its remarks."""
    return remarks.raw(path_of(p).read_text())


def meaning(p) -> dict:
    """The file's data without its remarks."""
    return remarks.loads(path_of(p).read_text())


def text(p) -> str:
    """The file as JSON text (a TOML file is shown as JSON)."""
    return remarks.shown(path_of(p).read_text())


def write(p, data: dict) -> Path:
    """The data as the file's text, in the writer's layout (a ``.toml`` that was there is replaced by the ``.json``)."""
    p = Path(p)
    try:
        old = path_of(p)
    except FileNotFoundError:
        old = None
    target = (old if old is not None else p).with_suffix(".json") if (old or p).suffix in ("", ".toml", ".json") else \
        (old or p)
    if old is not None and old != target:
        old.unlink()
    target.write_text(remarks.dumps(data))
    return target


def edit(p, fn) -> Path:
    """Change a definition file: ``fn(data)`` changes the data in place (or returns new data)."""
    data = load(p)
    got = fn(data)
    return write(p, data if got is None else got)


def each(d, sub: str = ""):
    """The definition files in a directory of a unit (``types``, ``workflows``...), as paths."""
    return definitions.files(Path(d) / sub if sub else Path(d))

"""``nova overlay convert``: an overlay's or module's definitions from TOML (and its comments) to JSON (and its remarks).

A definition is JSON now (``nova/remarks.py``): one layout, one writer, a ``remark`` for what a ``#`` comment said. This
changes a directory of the older kind in one go, and says what it did:

* a TOML file's comments become remarks first (:func:`comments_to_remarks`), by these rules:

  - a comment (or a block of them) directly above a table's header, or set apart from the table before it by a blank line
    and followed by the header (a banner), is that table's ``remark``;
  - a comment inside a table (between its keys, or after them) is that table's ``remark``;
  - a comment at the top of a file, before any header (and not directly above the first), is a top-level ``remark``;
  - a comment at the end of a ``key = value`` line is a line ``key: the comment`` of its table's ``remark``; one at the end
    of a header line is a plain line of that table's remark.

  A table's remark is its comments in the order they stood, one to a line; a ``#`` alone is an empty line. Decoration made
  only of dashes, equals signs or the like is dropped. Commented-out keys and tables stay as remark text, and are listed in
  the report. Each text is checked: it reads as TOML, carries no comment, and its data without remarks is exactly the data it
  was made from.
* each ``.toml`` definition then becomes the ``.json`` file of the same name, in the layout of ``remarks.dumps``, and the data
  is checked again, read back from the file written: the same meaning (``remarks.loads``) as the TOML had.
* only when every file of the directory is written and checked is the TOML deleted. Nothing is done to a file that fails; the
  report says which, and why.

Which files: the unit's own (``pack``, ``module``, ``connector``, ``base``) and those in its ``types``, ``workflows``,
``skills``, ``blocks``, ``views`` and ``extends/*`` directories; with ``flat``, every ``.toml`` directly in the directory named
too (the core's ``nova/base``). Anything else (code, other data) is left as it is.
"""
from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import definitions, remarks

ORNAMENT = re.compile(r"^[\s\-=~*_#+.]{3,}$")
FRAMED = re.compile(r"^[\-=~*_#+.]{3,}\s*(.*?)\s*[\-=~*_#+.]*$")
HEADER = re.compile(r"^\s*\[\[?\s*[^\[\]=,{}]+?\s*\]\]?\s*$")
KEYLINE = re.compile(r"""^\s*("[^"]+"|'[^']+'|[A-Za-z0-9_\-.]+)\s*=""")
CODE = re.compile(r"^\s*(\[\[?[A-Za-z0-9_.\-\"' ]+\]\]?\s*$|[A-Za-z0-9_\-]+\s*=\s*\S)")


def _layout(text: str) -> tuple[list[bool], tuple[int, ...]]:
    """For each line: does it start inside a multi-line string, and how deep inside brackets (``[``, ``{``) it starts."""
    _, inside, depth = remarks._walk(text)
    return [k + 1 in inside for k in range(len(depth))], depth


def _is_header(ln: str, inside: bool, depth: int, comment_at: int | None) -> bool:
    """Whether the line is a table header: not in a string or a bracketed value, and (without a trailing comment) only
    ``[name]`` or ``[[name]]``."""
    if inside or depth:
        return False
    return bool(HEADER.match(ln if comment_at is None else ln[:comment_at]))


def _clean(comment: str) -> str:
    """The words of a comment: its ``#`` and the one space after it taken off."""
    t = comment[1:] if comment.startswith("#") else comment
    t = t[1:] if t.startswith(" ") else t
    return t.rstrip()


def _words(text: str) -> str | None:
    """The comment's words, or None when it is only decoration."""
    if ORNAMENT.match(text):
        return None
    m = FRAMED.match(text.strip())
    if m and text.strip()[:3] in ("---", "===", "~~~", "***", "___", "###"):
        return m.group(1) or None
    return text


def _literal(text: str) -> str:
    """The TOML for a remark's text: a basic string on one line, a literal multi-line string otherwise."""
    if "\n" not in text:
        return json.dumps(text, ensure_ascii=False)
    if "'''" not in text and not text.endswith("'") and not any(ord(c) < 32 and c not in "\n\t" for c in text):
        return "'''\n" + text + "'''"
    body = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"""\n' + body + '"""'


def comments_to_remarks(text: str, name: str = "") -> tuple[str, dict]:
    """The text with its comments turned into remarks, and what was done (counts, commented-out code, anything that could
    not be placed)."""
    stats = {"comments": 0, "dropped": 0, "code": [], "unplaced": []}
    found = remarks.comments(text)
    if not found:
        return text, stats
    lines = text.split("\n")
    inside, depth = _layout(text)
    n = len(lines)
    at = {ln - 1: (col - 1, c) for ln, col, c in found}  # line index -> (column, comment)
    header = [_is_header(lines[k], inside[k], depth[k], at[k][0] if k in at else None) for k in range(n)]
    table_of, t = [], 0
    for k in range(n):
        if header[k]:
            t += 1
        table_of.append(t)
    full = {k for k, (col, _) in at.items() if not lines[k][:col].strip()}
    notes: dict[int, list[tuple[int, str]]] = {}   # table -> [(line, text)]

    def put(owner: int, k: int, words: str | None, kind: str) -> None:
        stats["comments"] += 1
        if words is None:
            stats["dropped"] += 1
            return
        notes.setdefault(owner, []).append((k, words))
        if CODE.match(words) and kind != "key":
            try:
                if tomllib.loads(words):
                    stats["code"].append(f"{name}:{k + 1}: {words.strip()}")
            except tomllib.TOMLDecodeError:
                pass

    k = 0
    key_now = ""
    while k < n:
        if k in full:
            a = k
            while k + 1 in full:
                k += 1
            b = k
            prev_blank = a == 0 or not lines[a - 1].strip()
            nxt = b + 1
            direct = nxt < n and header[nxt]
            j = nxt
            while j < n and not lines[j].strip():
                j += 1
            enclosing = table_of[a]
            if direct:
                owner = table_of[nxt]
            elif j < n and header[j] and prev_blank and enclosing != 0:
                owner = table_of[j]      # a banner: the table it announces
            else:
                owner = enclosing
            for x in range(a, b + 1):
                put(owner, x, _words(_clean(at[x][1])), "full")
        elif k in at:
            col, c = at[k]
            body = lines[k][:col]
            words = _clean(c)
            if header[k]:
                put(table_of[k], k, _words(words), "header")
            else:
                m = KEYLINE.match(body) if not inside[k] and not depth[k] else None
                key = m.group(1).strip("\"'") if m else key_now
                if m:
                    key_now = key
                if key:
                    stats["comments"] += 1
                    notes.setdefault(table_of[k], []).append((k, f"{key}: {words}" if words.strip() else key))
                else:
                    stats["unplaced"].append(f"{name}:{k + 1}: {c}")
                    put(table_of[k], k, _words(words), "full")
        else:
            m = KEYLINE.match(lines[k]) if not inside[k] and not depth[k] else None
            if m:
                key_now = m.group(1).strip("\"'")
        k += 1

    out: list[str] = []
    skipped = False
    def remark_for(owner: int) -> list[str]:
        txt = "\n".join(w for _, w in sorted(notes.get(owner, [])))
        return [f"remark = {_literal(txt)}"] if txt.strip() else []

    out += remark_for(0)
    for k, ln in enumerate(lines):
        if k in full:
            skipped = True
            continue
        if k in at and k not in full:
            ln = ln[:at[k][0]].rstrip()
        if not ln.strip() and skipped and (not out or not out[-1].strip()):
            continue
        skipped = False if ln.strip() else skipped
        out.append(ln)
        if header[k]:
            out += remark_for(table_of[k])
    while out and not out[0].strip():
        out.pop(0)
    new = "\n".join(out)
    if text.endswith("\n") and not new.endswith("\n"):
        new += "\n"
    stats["remarks"] = len(notes)
    return new, stats


def check_remarked(old: str, new: str, name: str) -> None:
    """The converted text reads as TOML, has no comment, and says exactly what the old one said."""
    if remarks.comments(new):
        raise AssertionError(f"{name}: comments are left")
    was = tomllib.loads(old)
    now = remarks.loads(new)
    if was != now:
        raise AssertionError(f"{name}: the converted file says something else than the original")


# ------------------------------------------------------------------------------------------------------- the files
@dataclass
class Report:
    files: int = 0               # definition files read
    converted: int = 0           # written as JSON
    comments: int = 0
    dropped: int = 0             # comments that were only decoration
    code: list = field(default_factory=list)       # commented-out keys and tables, kept as remark text
    unplaced: list = field(default_factory=list)
    failed: list = field(default_factory=list)     # (file, why): left as they were
    before: dict = field(default_factory=dict)     # unit directory -> its digest by bytes, before
    after: dict = field(default_factory=dict)      # unit directory -> its digest by meaning, after

    def lines(self, verbose: bool = False) -> list[str]:
        out = [f"{self.files} definition files read, {self.converted} converted to JSON, {self.comments} comments became "
               f"remarks ({self.dropped} only decoration, dropped), {len(self.code)} commented-out keys or tables kept as "
               f"remark text, {len(self.unplaced)} not placed"]
        out += [f"  FAILED {f}: {why}" for f, why in self.failed]
        out += [f"  {u}: digest was {b[:12]}, is {self.after.get(u, '?')[:12]}: what it was is kept in "
                f"{definitions.SIDECAR}, so a review or install recorded under the old digest still counts" for u, b in
                self.before.items()]
        if verbose:
            out += [f"  commented out: {x}" for x in self.code] + [f"  not placed: {x}" for x in self.unplaced]
        return out


def _units(path: Path) -> list[Path]:
    """The directories under (and including) ``path`` that are a unit: an overlay, a module, a connector or the base
    organization (one with its own file)."""
    found = []
    for d in [path, *sorted(x for x in path.rglob("*") if x.is_dir() and ".venv" not in x.parts and "__pycache__" not in x.parts)]:
        if any((d / f"{stem}.toml").is_file() or (d / f"{stem}.json").is_file() for stem in definitions.UNIT_STEMS):
            found.append(d)
    return found


def _definition_files(path: Path, flat: bool) -> list[Path]:
    """The ``.toml`` definition files of a directory tree (see the module's docstring for which); ``flat``: every ``.toml``
    directly in ``path`` too."""
    out: list[Path] = []
    for d in _units(path):
        out += [d / f"{stem}.toml" for stem in definitions.UNIT_STEMS if (d / f"{stem}.toml").is_file()]
        for sub in definitions.DEFINITION_DIRS:
            out += sorted((d / sub).glob("*.toml")) if (d / sub).is_dir() else []
    if flat:
        out += [p for p in sorted(path.glob("*.toml")) if p not in out]
    return out


def convert(path: Path, *, dry_run: bool = False, flat: bool = False) -> Report:
    """Convert every definition under ``path`` from TOML to JSON (see the module's docstring). Nothing is changed when
    ``dry_run``. Raises nothing for a file that cannot be converted: it is left as it was and named in ``Report.failed``."""
    path = Path(path)
    rep = Report()
    plan: list[tuple[Path, Path, str]] = []   # (the toml, the json it becomes, its text)
    kept: dict[Path, str] = {}                # the toml's text as it was, byte for byte
    for p in _definition_files(path, flat):
        rep.files += 1
        raw_bytes = p.read_bytes()
        old = raw_bytes.decode()
        name = f"{p.parent.name}/{p.name}"
        try:
            new, st = comments_to_remarks(old, name)
            if new != old:
                check_remarked(old, new, name)
            for k in ("comments", "dropped"):
                setattr(rep, k, getattr(rep, k) + st[k])
            rep.code += st["code"]
            rep.unplaced += st["unplaced"]
            data = tomllib.loads(new)
            text = remarks.dumps(data)
            if remarks.loads(text) != remarks.loads(new) or remarks.raw(text) != data:
                raise AssertionError(f"{name}: the JSON says something else than the TOML it was made from")
        except Exception as exc:  # noqa: BLE001 - one file that cannot be converted is named, and left as it was
            rep.failed.append((str(p), f"{type(exc).__name__}: {exc}"))
            continue
        target = p.with_suffix(".json")
        if target.exists():
            rep.failed.append((str(p), f"{target.name} is there already: a definition is one file (remove one)"))
            continue
        plan.append((p, target, text))
        kept[p] = old
    if rep.failed or dry_run:
        rep.converted = 0 if rep.failed else len(plan)
        return rep
    units = _units(path)
    sides: dict[Path, dict] = {}   # unit -> {"before": its digest by bytes, "files": the TOML kept}
    for u in units:
        mine = {t.relative_to(u).as_posix(): kept[t] for t, _j, _x in plan if u in t.parents}
        if mine:
            sides[u] = {"before": definitions.byte_digest(u), "files": mine}
    written: list[tuple[Path, Path]] = []
    side_files: list[Path] = []
    try:
        for toml, target, text in plan:
            target.write_text(text)
            written.append((toml, target))
            if remarks.loads(target.read_text()) != remarks.loads(toml.read_text()):
                raise AssertionError(f"{target}: what was written does not read as the TOML did")
        for u, side in sides.items():
            # what the TOML said is kept beside the unit, so a review recorded under its old digest still counts: the hub
            # rebuilds that digest from these bytes and checks the JSON says what they said (definitions.digest_before_convert)
            f = u / definitions.SIDECAR
            f.write_text(json.dumps({"note": "Made by nova overlay convert: the TOML these definitions were, so the digest a "
                                             "review recorded before can be rebuilt and matched. Safe to delete once the "
                                             "hub has noted it.", **side}, indent=2, ensure_ascii=False) + "\n")
            side_files.append(f)
            rep.before[str(u)] = side["before"]
            if definitions.digest_before_convert(u) != side["before"]:
                raise AssertionError(f"{u}: the digest from before cannot be rebuilt from what was kept")
    except Exception as exc:  # noqa: BLE001 - undo what was written: the TOML is all there is
        for _toml, target in written:
            target.unlink(missing_ok=True)
        for f in side_files:
            f.unlink(missing_ok=True)
        rep.failed.append((str(path), f"{type(exc).__name__}: {exc}"))
        return rep
    for toml, _target in written:
        toml.unlink()
    for u in sides:
        rep.after[str(u)] = definitions.meaning_digest(u)
    rep.converted = len(written)
    return rep

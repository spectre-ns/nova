#!/usr/bin/env python3
"""Turn the ``#`` comments of Nova's definition files into ``remark`` keys (a one-off, kept so it can be run again over a
client's overlay).

    python3 scripts/comments_to_remarks.py [--dry-run] [--report] [paths...]

With no path it takes the repository's own definitions: ``modules``, ``base``, ``overlays``, ``connectors``,
``nova/base`` and ``tests/packs``. A path is a ``.toml`` file or a directory searched for them.

What becomes of a comment (``nova/remarks.py`` says why a comment is refused and a remark is not):

* a comment (or a block of them) directly above a table's header, or set apart from the table before it by a blank line
  and followed by the header (a banner), is that table's ``remark``;
* a comment inside a table (between its keys, or after them) is that table's ``remark``;
* a comment at the top of a file, before any header (and not directly above the first), is a top-level ``remark``;
* a comment at the end of a ``key = value`` line is a line ``key: the comment`` of its table's ``remark``; one at the end
  of a header line is a plain line of that table's remark.

A table's remark is its comments in the order they stood, one to a line; a ``#`` alone is an empty line. The
``remark = ...`` key is written on the line after the table's header (the first line of the file for the top level).
Decoration made only of dashes, equals signs or the like is dropped. Commented-out keys and tables stay as remark text, and
are listed in the report (``--report``). Each converted file is checked: it reads as TOML, carries no comment, and
its data without remarks is exactly the data of the file it was made from; the script stops at the first that is not.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nova import remarks  # noqa: E402

DEFAULTS = ("modules", "base", "overlays", "connectors", "nova/base", "tests/packs")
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


def convert(text: str, name: str = "") -> tuple[str, dict]:
    """The text with its comments turned into remarks, and what was done (counts, commented-out code, anything that could
    not be placed)."""
    stats = {"comments": 0, "dropped": 0, "code": [], "unplaced": []}
    found = remarks.comments(text, markers=False)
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


def check(old: str, new: str, name: str) -> None:
    """The converted text reads as TOML, has no comment, and says exactly what the old one said."""
    if remarks.comments(new, markers=False):
        raise AssertionError(f"{name}: comments are left")
    was = tomllib.loads(old)
    now = remarks.loads(new)
    if was != now:
        raise AssertionError(f"{name}: the converted file says something else than the original")


def files(paths: list[str]):
    for p in paths:
        p = Path(p)
        p = p if p.is_absolute() else ROOT / p
        if p.is_dir():
            yield from sorted(x for x in p.rglob("*.toml") if ".venv" not in x.parts)
        elif p.suffix == ".toml" and p.exists():
            yield p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--dry-run", action="store_true", help="check and report; write nothing")
    ap.add_argument("--report", action="store_true", help="list the commented-out keys and what could not be placed")
    args = ap.parse_args(argv)
    total = {"files": 0, "changed": 0, "comments": 0, "dropped": 0, "code": [], "unplaced": []}
    for p in files(args.paths or list(DEFAULTS)):
        total["files"] += 1
        old = p.read_text()
        name = str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)
        new, st = convert(old, name)
        if new == old:
            continue
        check(old, new, name)
        total["changed"] += 1
        for k in ("comments", "dropped"):
            total[k] += st[k]
        total["code"] += st["code"]
        total["unplaced"] += st["unplaced"]
        if not args.dry_run:
            p.write_text(new)
    print(f"{total['files']} files read, {total['changed']} converted, {total['comments']} comments "
          f"({total['dropped']} only decoration, dropped), {len(total['code'])} commented-out keys or tables kept as "
          f"remark text, {len(total['unplaced'])} not placed")
    if args.report:
        for what in ("code", "unplaced"):
            for x in total[what]:
                print(f"  {what}: {x}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

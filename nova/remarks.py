"""Remarks, and no comments, in the text of a definition.

A definition is data. Its text carries no comment (``# ...``) that anything could act on: a ``#`` comment is refused,
and an explanation goes in a ``remark = "..."`` key of the table it explains. A remark is a plain string on any table
(a type, a field, a workflow, a state, an edge, a view, a skill, a block, a pack's or module's manifest...), read and
dropped here, at the one place the text of a definition is parsed (:func:`loads`): the checks, the compiled
definitions, the pages and the agents never see it. So a remark changes nothing that runs, and a change to remarks
alone is no change of meaning (:func:`same_meaning`): it needs no approval.

The keys ``note``, ``comment`` and ``description`` mean something to the definitions that use them; ``remark`` never
does.

Three things are kept apart on purpose:

* :func:`loads` reads a definition's text as data, without its remarks (and does not mind a comment in an older text
  already stored: reading is never refused).
* :func:`comment_problems` and :func:`refuse_comments` say where a text carries a comment, for the places a definition
  comes in (a file of a module or overlay, a proposal, the editor, a draft of the configuration assistant).
* :func:`without_remarks` is the text itself with its remark lines left out, line for line otherwise: the text an
  agent is shown.

The hub marks what a module added to another's definition with two machine lines (``# >>> added by the <id> module`` and
``# <<< <id>``, ``nova/schema.py``). They are the one thing that looks like a comment and is not read as one: the hub
writes them, and nothing an author writes is allowed to look like them (a text is refused when it carries them that
the version in force does not).
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from functools import lru_cache
from pathlib import Path

REMARK = "remark"

_MARKER = re.compile(r"#[ \t]*(?:>>> added by the [a-z][a-z0-9-]* module|<<< [a-z][a-z0-9-]*)")


class RemarkError(tomllib.TOMLDecodeError):
    """A remark that is not text. A kind of ``TOMLDecodeError``, so what reads a text that is not TOML reads this too."""

    def __init__(self, message: str):
        ValueError.__init__(self, message)   # TOMLDecodeError would add a place in the text: this says where by the table
        self.msg, self.doc, self.pos, self.lineno, self.colno = message, "", 0, 1, 1


# ------------------------------------------------------------------------------------------------------ comments
@lru_cache(maxsize=256)
def _walk(text: str) -> tuple[tuple[tuple[int, int, str], ...], frozenset[int], tuple[int, ...]]:
    """Read a TOML text for its comments, its multi-line strings and its brackets: ``(comments, inside, depths)``.
    ``comments``: ``(line, column, the comment)``, lines and columns from 1, for every ``#`` outside a string (a ``#`` in
    a basic, literal, multi-line basic or multi-line literal string is not one). ``inside``: the lines that start inside
    a multi-line string. ``depths``: for each line (from the first), how many ``[`` and ``{`` are open where it starts."""
    found, inside, depths = [], set(), [0]
    i, n, line, line_start, depth = 0, len(text), 1, 0, 0

    def newline(at: int, in_string: bool) -> None:
        nonlocal line, line_start
        line, line_start = line + 1, at + 1
        depths.append(depth)
        if in_string:
            inside.add(line)

    while i < n:
        c = text[i]
        if c == "\n":
            newline(i, False)
            i += 1
        elif c == "#":
            j = text.find("\n", i)
            j = n if j < 0 else j
            found.append((line, i - line_start + 1, text[i:j].rstrip("\r")))
            i = j
        elif c in "\"'":
            q = c * 3
            if text.startswith(q, i):
                i += 3
                while i < n:
                    if c == '"' and text[i] == "\\":  # an escape; at the end of a line it joins the next
                        if text.startswith("\n", i + 1):
                            newline(i + 1, True)
                        i += 2
                        continue
                    if text.startswith(q, i):  # up to two more quotes of the text itself may close it
                        k = i + 3
                        while k < n and text[k] == c and k - i < 5:
                            k += 1
                        i = k
                        break
                    if text[i] == "\n":
                        newline(i, True)
                    i += 1
            else:
                i += 1
                while i < n and text[i] != c and text[i] != "\n":
                    i += 2 if c == '"' and text[i] == "\\" else 1
                i += 1 if i < n and text[i] == c else 0
        else:
            if c in "[{":
                depth += 1
            elif c in "]}":
                depth = max(0, depth - 1)
            i += 1
    return tuple(found), frozenset(inside), tuple(depths)


def comments(text: str, markers: bool = True) -> list[tuple[int, int, str]]:
    """``[(line, column, comment)]`` of every ``#`` comment in a TOML text, outside every kind of string. With
    ``markers`` (the default), the hub's two machine lines that mark a module's additions are not counted."""
    if "#" not in text:
        return []
    found = list(_walk(text)[0])
    if markers and found:
        lines = text.split("\n")
        found = [(ln, col, c) for ln, col, c in found
                 if not (_MARKER.fullmatch(c.strip()) and not lines[ln - 1][:col - 1].strip())]
    return found


def comment_problems(text: str, where: str = "", markers: bool = True, limit: int = 3) -> list[str]:
    """What to say of each comment in the text (at most ``limit``, then how many more), in words that tell the author to
    write a ``remark`` instead. ``where``: the file or definition, put before each ("types/Note.toml")."""
    found = comments(text, markers)
    out = []
    for ln, _col, c in found[:limit]:
        shown = c if len(c) <= 50 else c[:47] + "..."
        out.append(f"{where + ': ' if where else ''}line {ln}: a # comment is not allowed in a definition ({shown!r}); "
                   f'say it in the table it explains, as remark = "..."')
    if len(found) > limit:
        out.append(f"{where + ': ' if where else ''}{len(found) - limit} more # comments: write each as a remark = \"...\"")
    return out


def refuse_comments(text: str, where: str = "", markers: bool = True) -> None:
    """Raise ``ValueError`` (its message the problems, one to a line) when the text carries a comment."""
    problems = comment_problems(text, where, markers)
    if problems:
        raise ValueError("\n".join(problems))


def read(path: Path, markers: bool = False) -> str:
    """The text of a definition file of a module, an overlay or the base organization, refused (``ValueError`` naming the
    file and the line) when it carries a comment."""
    text = path.read_text()
    problems = comment_problems(text, f"{path.parent.name}/{path.name}" if path.parent.name else path.name, markers)
    if problems:
        raise ValueError("\n".join(problems))
    return text


# -------------------------------------------------------------------------------------------------------- remarks
def strip(node, path: str = ""):
    """The data with every ``remark`` key taken out of every table, in place. A remark that is not text is a
    ``RemarkError`` naming where it is."""
    if isinstance(node, dict):
        if REMARK in node:
            if not isinstance(node[REMARK], str):
                raise RemarkError(f"{path or 'the top'}: remark is text (remark = \"...\"), not "
                                  f"{type(node[REMARK]).__name__}")
            del node[REMARK]
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                strip(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            if isinstance(v, (dict, list)):
                strip(v, f"{path}[{i}]")
    return node


def loads(text: str) -> dict:
    """A definition's text as data, with its remarks left out. The one place a definition is parsed."""
    doc = tomllib.loads(text)
    if REMARK in text:
        strip(doc)
    return doc


def meaning(text: str):
    """What a text says, apart from how: its data without remarks (``None`` for a text that is not TOML)."""
    try:
        return loads(text)
    except tomllib.TOMLDecodeError:
        return None


def same_meaning(a: str, b: str) -> bool:
    """The two texts say the same: equal data once remarks, comments, spacing and the order of keys are set aside. Texts
    that are not TOML are the same only when they are the same text."""
    if a == b:
        return True
    ma, mb = meaning(a), meaning(b)
    return ma is not None and ma == mb


def meaning_sha256(text: str) -> str:
    """A hash of what a text says (not how), so the same meaning is the same hash."""
    m = meaning(text)
    body = json.dumps(m, sort_keys=True, default=str, ensure_ascii=False) if m is not None else (text or "").strip()
    return hashlib.sha256(body.encode()).hexdigest()


def string_lines(text: str) -> set[int]:
    """The lines of a text (counted from 0) that start inside a multi-line string: what they say is text, never a key or a
    table header."""
    return {k - 1 for k in _walk(text)[1]}


# the line a remark starts on: ``remark = "..."`` at the left of a line, not inside a string
_REMARK_LINE = re.compile(r"[ \t]*remark[ \t]*=")


def remark_spans(text: str) -> list[tuple[int, int]]:
    """Where the remark keys of a text are, as ``(first line, last line)`` counted from 0: a ``remark = ...`` at the left of
    a line outside a string, with the lines its multi-line value runs over."""
    if REMARK not in text:
        return []
    inside = _walk(text)[1]
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        if i + 1 not in inside and _REMARK_LINE.match(lines[i]):
            j = i
            while j + 2 in inside:  # the next line starts inside the value's string
                j += 1
            out.append((i, j))
            i = j + 1
        else:
            i += 1
    return out


def without_remarks(text: str) -> str:
    """The text with the lines of its remarks left out and every other line as it was: what an agent is shown."""
    spans = remark_spans(text)
    if not spans:
        return text
    drop = {k for a, b in spans for k in range(a, b + 1)}
    return "\n".join(ln for k, ln in enumerate(text.split("\n")) if k not in drop)


def without_head_remark(text: str) -> str:
    """The text without a ``remark`` written before its first table. For a fragment that is put after other text (a
    module's additions to a definition), where such a key would fall into the table that comes before it."""
    spans = remark_spans(text)
    if not spans:
        return text
    inside = _walk(text)[1]
    lines = text.split("\n")
    first = next((k for k, ln in enumerate(lines) if k + 1 not in inside and ln.lstrip().startswith("[")), len(lines))
    drop = {k for a, b in spans if a < first for k in range(a, b + 1)}
    return "\n".join(ln for k, ln in enumerate(lines) if k not in drop) if drop else text

#!/usr/bin/env python3
"""Rewrite test files from the clinic's words to the workshop's (tests/packs/workshop), mechanically, through the map
in tests/packs/workshop/idmap.json.

    scripts/clinic-to-workshop.py tests/test_states.py tests/test_bpmn.py     # rewrite in place
    scripts/clinic-to-workshop.py -n tests/test_states.py                      # say what would change, write nothing
    scripts/clinic-to-workshop.py --text docs/something.md                     # any other file: whole-token text rewrite

What it does:

* In a ``.py`` file it reads the Python tokens: it rewrites inside comments and quoted strings (f-strings too: the
  text between the braces, not the expressions), and in identifiers only the parts of a snake_case name that are one of a
  few plain words (``patient_name`` -> ``customer_name``). Keywords, builtins, ``import`` and ``from`` lines and the
  module path of an import are never touched, so a module name such as ``test_clinic_records`` stays what it is (the
  names a ``from`` line brings in are renamed like any identifier).
  ``LAB`` and ``_pat`` keep their names (tests/workshop_shapes.py).
* A pair matches whole tokens only: letters and digits do not border it (``-``, ``.`` and ``_`` do, so the id
  ``clinic-patient-portal`` is one pair, and the word ``patient`` inside another id or in ``patient_name`` still
  changes; ``clinicalStatus`` does not). The longest pair
  wins at one place. The pairs are ordered longest first, old -> new; ``Patient`` and ``patient`` are separate pairs.
* It prints what it changed per file, and the medical words it left (a word the map does not know), so what is left
  to do by hand is listed. Run it again after adding a pair to ``idmap.json``: it is idempotent for the pairs it knows.

A rewrite is a starting point: a sentence may need its article ("a nurse" -> "a assistant" is fixed here for the common
cases only), and a test that is about something only a clinic has (a blood pressure, a drug allergy) needs a hand.
"""
from __future__ import annotations

import argparse
import builtins
import io
import json
import keyword
import re
import sys
import tokenize
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAP = HERE.parent / "tests" / "packs" / "workshop" / "idmap.json"

# plain words that may change inside a snake_case identifier (the parts split on "_")
IDENT_WORDS = {"lab", "labs", "patient", "patients", "physician", "physicians", "nurse", "nurses", "clinic", "clinical", "clinician",
               "clinicians", "prescription", "prescriptions", "renewal", "renewals", "medication", "medications",
               "pharmacy"}
KEEP_NAMES = {"LAB", "_pat"}   # names shared across files (tests/workshop_shapes.py)

# what is still medical after the map: reported, never changed
LEFT = re.compile(r"\b(patients?|physicians?|nurses?|clinics?|clinical(?:ly)?|clinicians?|doctors?|dr\.|medical|medicine|"
                  r"medications?|prescri\w+|pharmac\w+|diagnos\w+|symptoms?|allerg\w+|vaccin\w+|immuniz\w+|lab(?:s|oratory)?|"
                  r"blood|fever|pain|hospital|health|FHIR|Medplum|HbA1c|sodium|potassium|glucose|ramipril|metformin|"
                  r"sertraline|penicillin|hypertension|red[- ]flag|911|811)\b", re.I)


def load(path: Path = MAP):
    """The pairs (old, new), longest first, and the regex that finds an old one."""
    data = json.loads(Path(path).read_text())
    pairs = [(a, b) for a, b in data["pairs"]]
    pairs.sort(key=lambda p: -len(p[0]))   # stable: the file's order among equals
    table: dict[str, str] = {}
    for a, b in pairs:
        table.setdefault(a, b)
    alts = []
    for a in table:
        # (a "\n" or "\t" written in the source's text is not a letter of the word after it)
        lead = r"(?:(?<![A-Za-z0-9])|(?<=\\[nrt]))" if re.match(r"\w", a[0]) else ""
        tail = r"(?![A-Za-z0-9])" if re.match(r"\w", a[-1]) else ""
        alts.append(f"{lead}{re.escape(a)}{tail}")
    return table, re.compile("|".join(alts))


def _joiner(text: str, m) -> str | None:
    """How a replacement of two words is joined where the match is part of a name or a path: ``_`` in a name
    (``record.prescriptions``, ``prescriptions_due``, or the whole text is one name), ``-`` in a url
    (``/customers/1/parts-orders``); None in prose, where it stays two words."""
    s, e = m.span()
    before, after = text[s - 1:s], text[e:e + 1]
    if (before == "/" and (after in ("/", "?", "#", "") or after == '"')) or (after == "/" and before in ("/", "")):
        return "-"
    if ((s == 0 and e == len(text) and re.fullmatch(r"[a-z_][a-z0-9_]*", text))
            or (before == "." and text[s - 2:s - 1].isalnum()) or before == "_" or after == "_"
            or (after == "." and text[e + 1:e + 2].isalpha())):
        return "_"
    return None


def rewrite_text(text: str, table, rx, counts: Counter | None = None) -> str:
    def sub(m):
        new = table[m.group(0)]
        if " " in new:
            join = _joiner(text, m)
            if join:
                new = new.replace(" ", join)
        if counts is not None and new != m.group(0):
            counts[f"{m.group(0)} -> {new}"] += 1
        return new
    out = rx.sub(sub, text)
    # the article before a word that now starts with a vowel ("a nurse" -> "an assistant")
    out = re.sub(r"\b([Aa]) (assistant|order\b|installed)", lambda m: f"{m.group(1)}n {m.group(2)}", out)
    return out


def _ident(name: str, table, rx, counts) -> str:
    if name in KEEP_NAMES or keyword.iskeyword(name) or hasattr(builtins, name):
        return name
    parts = name.split("_")
    out = []
    for p in parts:
        low = p.lower()
        if low in IDENT_WORDS and low in table:
            new = table[low].replace(" ", "_")
            new = new.upper() if p.isupper() else new.capitalize() if p[:1].isupper() else new
            counts[f"{p} -> {new} (name)"] += 1
            out.append(new)
        else:
            out.append(p)
    return "_".join(out)


def rewrite_py(source: str, table, rx, counts: Counter) -> str:
    """The source with its comments, strings and some identifiers rewritten, by the position of each token."""
    lines = source.splitlines(keepends=True)
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln))

    def off(pos):
        return starts[pos[0] - 1] + pos[1]
    edits = []
    importing = names = False   # in an import statement; after its ``import`` word of a ``from`` (the names it brings)
    prev = None
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return rewrite_text(source, table, rx, counts)   # not valid Python: as plain text
    fstring_middle = getattr(tokenize, "FSTRING_MIDDLE", -1)
    first = (None, tokenize.NEWLINE, tokenize.NL, tokenize.INDENT, tokenize.DEDENT)
    for tok in toks:
        if tok.type == tokenize.NEWLINE:
            importing = names = False
        if tok.type == tokenize.NAME and tok.string in ("from", "import") and (prev is None or prev.type in first):
            importing, names = True, False
        elif importing and tok.type == tokenize.NAME and tok.string == "import" and not names:
            names = True
            prev = tok
            continue
        a, b = off(tok.start), off(tok.end)
        kind = tok.type
        if kind in (tokenize.STRING, tokenize.COMMENT, fstring_middle) and not importing:
            new = rewrite_text(source[a:b], table, rx, counts)   # the source's own text: an f-string's {{ stays
            if new != source[a:b]:
                edits.append((a, b, new))
        elif kind == tokenize.NAME and (not importing or names) and not (prev is not None and prev.string == "."):
            new = _ident(tok.string, table, rx, counts)
            if new != tok.string:
                edits.append((a, b, new))
        if tok.type not in (tokenize.COMMENT,):
            prev = tok
    for a, b, new in sorted(edits, reverse=True):
        source = source[:a] + new + source[b:]
    return source


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("-n", "--dry-run", action="store_true", help="say what would change; write nothing")
    ap.add_argument("--text", action="store_true", help="rewrite every file as plain text, not by Python tokens")
    ap.add_argument("--map", default=str(MAP), help="the map (default tests/packs/workshop/idmap.json)")
    args = ap.parse_args(argv)
    table, rx = load(Path(args.map))
    total = 0
    for name in args.files:
        path = Path(name)
        text = path.read_text()
        counts: Counter = Counter()
        new = rewrite_text(text, table, rx, counts) if args.text or path.suffix != ".py" else \
            rewrite_py(text, table, rx, counts)
        n = sum(counts.values())
        total += n
        left = Counter(m.group(0).lower() for m in LEFT.finditer(new))
        if new != text and not args.dry_run:
            path.write_text(new)
        top = ", ".join(f"{k} x{v}" for k, v in counts.most_common(6))
        print(f"{name}: {n} change{'s' if n != 1 else ''}{' (' + top + (', ...' if len(counts) > 6 else '') + ')' if n else ''}")
        if left:
            print("    left to do by hand: " + ", ".join(f"{k} x{v}" for k, v in left.most_common(12)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

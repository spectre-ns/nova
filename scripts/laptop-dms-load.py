#!/usr/bin/env python3
"""Load a folder of files into a demo Nova as approved, in-force controlled documents (the `dms` module).

It holds no data: the folder is an argument, and it refuses to run unless the hub was set up as a demo. Each file is
filed as a Document by its keeper (the first person), sent for review, and approved and signed by the other person,
through the `dms-document` workflow's own edges and signatures, never by writing a state. Run it through the laptop
CLI's environment (database, secret, state), which `scripts/laptop-nova.sh --run` sets:

    scripts/laptop-nova.sh --run scripts/laptop-dms-load.py FOLDER --keeper <person> --approver <other person>

* title: the file name without its extension; number: whatever dms assigns (the key, DOC-n); file: the file itself,
  kept as it is (never converted); body: a one-line note of the folder it came from and that it was loaded for a demo.
* The folder structure is kept as a page tree when the wiki module is installed: a Document may sit under any page of
  the core's Page tree, so each folder is a plain wiki page (in one space, ``--space``) and each Document sits under
  its folder's page. Without the wiki, or with ``--tree none``, the folder path is in the body only.
* Idempotent: a file whose SHA-256 is already on a Document is skipped and reported (one left part-way, in draft or in
  review, is walked on to approved).
* Nothing is converted: a file the Document refuses is reported, with the hub's reason, and the load goes on with the
  others (the exit status is 1).
* At the end the sources index is warmed for the Documents (`type:Document`), numbers only.
"""

from __future__ import annotations

import argparse
import hashlib
import mimetypes
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nova import sources  # noqa: E402
from nova.cli import build_hub  # noqa: E402
from nova.hub import Denied, Invalid  # noqa: E402

TYPES = {  # what the standard library may not know
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".potx": "application/vnd.openxmlformats-officedocument.presentationml.template",
    ".pdf": "application/pdf",
}


def content_type(path: Path) -> str:
    return TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def files_in(root: Path) -> list[Path]:
    return sorted((p for p in root.rglob("*") if p.is_file() and not p.is_symlink()
                   and not p.name.startswith((".", "~$"))), key=lambda p: [s.lower() for s in p.relative_to(root).parts])


class Walk:
    def __init__(self, hub, keeper: dict, approver: dict):
        self.hub, self.keeper, self.approver = hub, keeper, approver

    # ---------------------------------------------------------------- the page tree
    def tree_ready(self, space_name: str):
        """The space the folder pages live in (made once), or None when this hub has no plain page to put them under."""
        hub = self.hub
        if not (hub.record_type("WikiPage") and hub.record_type("WikiSpace")):
            return None
        for r in hub.records.search("WikiSpace", limit=None):
            if r.get("name") == space_name:
                return r
        return hub.create_record(self.keeper, "WikiSpace", {
            "name": space_name, "description": "Folders of documents loaded for the demo; each document sits under its folder."})

    def folder_page(self, space, parts: tuple[str, ...], made: dict) -> str | None:
        """The wiki page of a folder (made with its parents, once), as a ref; None for the folder the load started in."""
        if not parts:
            return None
        if parts in made:
            return made[parts]
        up = self.folder_page(space, parts[:-1], made)
        owner = up or f"WikiSpace/{space['id']}"
        found = next((r for r in self.hub.records.search("WikiPage", limit=None)
                      if r.get("title") == parts[-1] and (r.get("owned_by") or {}).get("reference", r.get("owned_by")) == owner), None)
        if found is None:
            data = {"title": parts[-1], "body": f"A folder of documents loaded for the demo: {'/'.join(parts)}.",
                    "keeper": self.keeper["id"], "owned_by": {"reference": owner}}
            if up:
                data["parent"] = {"reference": up}
            found = self.hub.create_record(self.keeper, "WikiPage", data)
        made[parts] = f"WikiPage/{found['id']}"
        return made[parts]

    # ---------------------------------------------------------------- one document
    def file_document(self, path: Path, rel: Path, data: bytes, parent: str | None) -> str:
        hub = self.hub
        att = hub.add_file(self.keeper, "Document", data, path.name, content_type(path))
        where = "/".join(rel.parent.parts) or "(the folder it was loaded from)"
        rec = {"title": path.stem, "keeper": self.keeper["id"], "file": att,
               "body": f"From the folder {where}. Loaded for the demo."}
        if parent:
            rec["parent"] = {"reference": parent}
        made = hub.create_record(self.keeper, "Document", rec)
        return f"Document/{made['id']}"

    def walk(self, ref: str) -> str:
        """From where the document is to released, by the workflow's edges: sent for review by the keeper, approved and
        signed by the approver. Returns its status."""
        hub = self.hub
        rtype, rid = ref.split("/", 1)
        status = hub.records.read(rtype, rid)["status"]
        if status == "draft":
            hub.update_record(self.keeper, ref, {"status": "review"})
            status = hub.records.read(rtype, rid)["status"]
        if status == "review":
            run = next(r for r in hub.db.runs.find({"workflow_id": "dms-document", "record": ref, "status": "running"}))
            item = hub.db.items.find_one({"run_id": run["id"], "step_id": "approve", "kind": {"$ne": "notice"},
                                          "status": {"$in": ["open", "claimed"]}}, sort="n")
            if item is None:
                raise Invalid(f"{ref} is in review but has nothing to approve")
            hub.engine.claim(self.approver, item["id"])
            hub.engine.decide(self.approver, item["id"], "approve", "Loaded for the demo.")
            status = hub.records.read(rtype, rid)["status"]
        return status


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder", help="the folder to load (read only); every file under it becomes a Document")
    ap.add_argument("--keeper", required=True, help="the person who keeps and sends each Document (holds document-author)")
    ap.add_argument("--approver", required=True,
                    help="the other person who approves and signs each (holds document-controller)")
    ap.add_argument("--tree", choices=("auto", "none"), default="auto",
                    help="auto: a wiki page per folder when the wiki is installed; none: the folder path in the body only")
    ap.add_argument("--space", default="Loaded documents", help="the wiki space for the folder pages (made once)")
    ap.add_argument("--limit", type=int, default=0, help="load at most this many files (0: all)")
    ap.add_argument("--dry-run", action="store_true", help="say what would be done and write nothing")
    ap.add_argument("--no-warm", action="store_true", help="do not warm the sources index at the end")
    ap.add_argument("--state", help="state directory (default $NOVA_STATE)")
    args = ap.parse_args(argv)

    root = Path(args.folder).resolve()
    if not root.is_dir():
        raise SystemExit(f"{args.folder} is not a folder")
    if args.keeper == args.approver:
        raise SystemExit("the keeper and the approver are two different people: nobody approves their own document")
    hub = build_hub(argparse.Namespace(state=args.state))
    if not hub.is_demo():
        raise SystemExit("this hub was not set up as a demo (nova init --demo): this script loads demo data only")
    if not hub.record_type("Document"):
        raise SystemExit("the dms module is not installed here: install it first (nova module review, then install)")
    people = {}
    for role, mid in (("keeper", args.keeper), ("approver", args.approver)):
        try:
            people[role] = hub.member(mid)
        except Exception:
            raise SystemExit(f"there is no member {mid}") from None
        if people[role]["kind"] != "person" or people[role]["status"] != "active":
            raise SystemExit(f"{mid} is not an active person")
    w = Walk(hub, people["keeper"], people["approver"])

    have = {}
    for r in hub.records.search("Document", limit=None):
        blob = (r.get("file") or {}).get("blob") if isinstance(r.get("file"), dict) else None
        if blob:
            have[blob] = r
    files = files_in(root)
    if args.limit:
        files = files[:args.limit]
    space = w.tree_ready(args.space) if args.tree == "auto" and not args.dry_run else None
    if args.tree == "auto" and not args.dry_run and space is None:
        print("no wiki here: the folder path goes in each body only")
    made_pages: dict = {}
    rows, refused = [], []
    for path in files:
        rel = path.relative_to(root)
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        prior = have.get(sha)
        if prior:
            ref = f"Document/{prior['id']}"
            if prior["status"] in ("draft", "review") and not args.dry_run:
                status = w.walk(ref)
                rows.append(("walked on", ref, status, path.stem))
            else:
                rows.append(("skipped (already filed)", ref, prior["status"], path.stem))
            continue
        if args.dry_run:
            rows.append(("would file", "-", "-", path.stem))
            continue
        try:
            parent = w.folder_page(space, rel.parent.parts, made_pages) if space else None
            ref = w.file_document(path, rel, data, parent)
            have[sha] = hub.records.read(*ref.split("/", 1))
            status = w.walk(ref)
            rows.append(("filed", ref, status, path.stem))
        except (Invalid, Denied) as exc:
            refused.append((str(rel), f"{type(exc).__name__}: {exc}"))
            print(f"refused: {rel}: {exc}", file=sys.stderr)

    # ---------------------------------------------------------------- summary
    counts: dict = {}
    for what, _, _, _ in rows:
        counts[what] = counts.get(what, 0) + 1
    print(f"{len(files)} file(s) in the folder: " + (", ".join(f"{n} {k}" for k, n in sorted(counts.items())) or "nothing done")
          + (f", {len(refused)} refused" if refused else ""))
    for what, ref, status, title in rows:
        rec = hub.records.read(*ref.split("/", 1)) if ref != "-" else {}
        key = (rec.get("meta") or {}).get("key") or "-"
        print(f"  {key:8} {rec.get('number') or '-':10} {status:10} {what:24} {title}")
    for rel, why in refused:
        print(f"  REFUSED {rel}: {why}")
    if not args.dry_run and not args.no_warm and rows:
        got = sources.warm(hub, [{"kind": "type", "type": "Document"}], budget=600.0)
        print(f"sources index warmed for type:Document: {got['documents']} documents, {got['passages']} passages, "
              f"{got['unreadable']} with no text to read yet")
    return 1 if refused else 0


if __name__ == "__main__":
    raise SystemExit(main())

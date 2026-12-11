"""What is decided under Settings, beyond record types: data classes, roles and their grants, the law the organization works
under, the settings its overlay declares, the models off the premises an agent may use (and read files on), and the
addresses agents with internet access may read.

Each is proposed by one policy owner and approved, signed, by another, as a record type is: nothing a person types here
changes access or sends data anywhere at once. A proposal is one document of ``policy_changes`` per version (``kind``,
``key``, ``payload``); a newer proposal for the same thing replaces one still waiting, and approving it checks it against
what is in force then. What an approval puts in force is kept where the rest of the organization keeps it: roles and data
classes in their own collections (marked ``made_by``), settings in ``organization_local`` (on top of the overlay's own),
listed models in ``hosted_listings``, addresses in ``internet_local``. A role or data class a module brought changes by a
reviewed upgrade of it. One the organization's own pack brought (the overlay's, or the base's) may be changed here too: the
approved change is the organization's version of it (``changed_by``, and ``pack_text``: what the pack said when it was
changed), and a later pack upgrade that changes the same role or class does not overwrite it but proposes the pack's new text
against the organization's, for a policy owner to approve or decline (``Hub._pack_policy_upgrade``).

Mixed into Hub."""
from __future__ import annotations

import hashlib
import json
import re
import types

from .db import utcnow
from .store import ASC, DESC

ID = re.compile(r"[a-z][a-z0-9-]{1,39}")
KINDS = {"data_class": "access class", "role": "role", "setting": "setting", "hosted": "model off the premises",
         "internet": "internet address"}
CORE_LABELS = {"jurisdiction": "Jurisdiction", "privacy_law": "Privacy law", "data_residency": "Where the data stays"}
MAX_WORDS = 300
ROLE_KEYS = ("name", "description", "people_only", "read", "write", "policy_owner", "member_admin", "break_glass")
FLAGS = ("policy_owner", "member_admin", "break_glass")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:40]


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _changeable(row: dict | None) -> bool:
    """A role or data class is changed under Settings when it was made there, or the organization's own pack brought it (a
    module's changes only by an upgrade of the module)."""
    return bool(row) and bool(row.get("made_by") or not row.get("module"))


class PolicyMixin:
    # ------------------------------------------------------------------ what was made under Settings
    def _made_rows(self) -> tuple[list[dict], list[dict]]:
        """The roles and the data classes made under Settings (``made_by`` names who proposed them). Asked on every read of the
        types (a record write asks for them a hundred times), so a request reads the two tables once (``_row_once``) and a
        write to either one ends the keeping (``_definition_written``)."""
        flt = {"made_by": {"$ne": None}}
        return self._row_once(("made",), lambda: (self.db.roles.find(flt, sort="name"), self.db.data_classes.find(flt, sort="name")))

    def policy_changes(self, kind: str | None = None, key: str | None = None, status: str | None = None) -> list[dict]:
        flt: dict = {}
        for k, v in (("kind", kind), ("key", key), ("status", status)):
            if v:
                flt[k] = v
        return self.db.policy_changes.find(flt, sort=[("created_at", DESC)])

    def policy_waiting(self, kind: str | None = None) -> list[dict]:
        """Changes proposed and not yet approved, oldest first."""
        return sorted(self.policy_changes(kind, status="proposed"), key=lambda r: r["created_at"])

    def policy_pending(self, kind: str, key: str) -> dict | None:
        return self.db.policy_changes.find_one({"kind": kind, "key": key, "status": "proposed"},
                                               sort=[("version", DESC)])

    def policy_history(self, kind: str, key: str) -> list[dict]:
        return self.db.policy_changes.find({"kind": kind, "key": key}, sort=[("version", DESC)])

    def setting_label(self, key: str) -> str:
        g = self.declared_groups().get(key)
        return g["label"] if g else CORE_LABELS.get(key, key)

    # ------------------------------------------------------------------ the one way a change is proposed, approved, withdrawn
    def _policy_propose(self, actor: dict, kind: str, key: str, payload: dict, note: str, title: str, summary: str,
                        href: str) -> dict:
        from .hub import Denied, Invalid
        if actor.get("kind") != "person" or actor.get("status") != "active":
            raise Denied("a change to the organization's settings is proposed by a person")
        self.require(actor, "policy_owner", "organization:main", f"propose a change to the {KINDS[kind]}s")
        with self.db:
            for old in self.db.policy_changes.find({"kind": kind, "key": key, "status": "proposed"}):
                self.db.policy_changes.set(old["_id"], {"status": "withdrawn"})
                self.track.append(actor, "policy.withdrawn", f"policy:{kind}:{key}",
                                  data={"kind": kind, "key": key, "version": old["version"],
                                        "reason": "a newer proposal replaces it"})
            version = (self.db.policy_changes.max("version", {"kind": kind, "key": key}) or 0) + 1
            row = {"_id": f"{kind}|{key}@{version}", "kind": kind, "key": key, "version": version, "status": "proposed",
                   "payload": payload, "author": actor["id"], "note": str(note or "")[:300], "created_at": utcnow(),
                   "approved_by": None, "approved_at": None}
            self.db.policy_changes.insert(row)
            seq = self.track.append(actor, "policy.proposed", f"policy:{kind}:{key}",
                                    data={"kind": kind, "key": key, "version": version, "note": row["note"],
                                          "payload": payload})
            self._tell_approvers(actor, seq, set(), title, summary, href, waits=f"policy:{kind}:{key}")
        return row

    def _second_person(self, actor: dict, author: str) -> None:
        """Whoever approves a change is a policy owner other than who proposed it, and not their sponsor, nor someone who
        issued them a credential still in use (the rule a record type's approval holds, ``_approvable``)."""
        from .hub import Denied
        if actor.get("kind") != "person":
            raise Denied("a change to the organization's settings is approved by a person, never an agent")
        self.require(actor, "policy_owner", "organization:main", "approve a change to the organization's settings")
        why = self.approval_refusal(actor, {"author": author})
        if why:
            raise Denied(why)

    def approve_policy(self, actor: dict, kind: str, key: str, version: int, meaning: str = "") -> dict:
        """A policy owner other than the proposer puts a proposed change in force, signing what it says."""
        from .hub import Invalid
        row = self.db.policy_changes.get(f"{kind}|{key}@{int(version)}")
        if not row or row["status"] != "proposed":
            raise Invalid("only a proposed change can be approved")
        self._second_person(actor, row["author"])
        words = self.policy_words(row)
        digest = hashlib.sha256(json.dumps(row["payload"], sort_keys=True).encode()).hexdigest()
        meaning = meaning or f"I approve this change to the {KINDS[kind]}: {words['title']}"
        with self.db:
            getattr(self, f"_apply_{kind}")(actor, row)
            self.db.policy_changes.update({"kind": kind, "key": key, "status": "active"}, {"$set": {"status": "retired"}},
                                          many=True)
            n = self.db.policy_changes.update({"_id": row["_id"], "status": "proposed"},
                                              {"$set": {"status": "active", "approved_by": actor["id"],
                                                        "approved_at": utcnow()}})
            if n != 1:
                raise Invalid("that change is no longer proposed")
            self._settle_approval(f"policy:{kind}:{key}")
            self.track.append(actor, "policy.approved", f"policy:{kind}:{key}",
                              data={"kind": kind, "key": key, "version": row["version"], "asked_by": row["author"],
                                    "payload_sha256": digest},
                              signed={"kind": kind, "key": key, "version": row["version"], "meaning": meaning,
                                      "payload_sha256": digest})
            self._defs_reset()
        return self.db.policy_changes.get(row["_id"])

    def withdraw_policy(self, actor: dict, kind: str, key: str, version: int, reason: str = "") -> None:
        """Its author withdraws a proposed change, or a policy owner declines it."""
        from .hub import Denied, Invalid
        with self.db:
            row = self.db.policy_changes.get(f"{kind}|{key}@{int(version)}")
            if not row or row["status"] != "proposed":
                raise Invalid("only a proposed change can be withdrawn or declined")
            if row["author"] != actor["id"] and not self.is_policy_owner(actor):
                raise Denied("only its author or a policy owner may withdraw a proposed change")
            self.db.policy_changes.set(row["_id"], {"status": "withdrawn"})
            self._kept_pack_text(row)
            self._settle_approval(f"policy:{kind}:{key}")
            self.track.append(actor, "policy.withdrawn", f"policy:{kind}:{key}",
                              data={"kind": kind, "key": key, "version": row["version"], "reason": str(reason or "")[:300]})

    # ------------------------------------------------------------------ what a proposal says, in words
    def policy_words(self, row: dict) -> dict:
        """``{"title", "lines"}``: what approving the change does, in plain words, for the page and the notice."""
        kind, key, p = row["kind"], row["key"], row["payload"]
        if p.get("from_pack") and kind in ("role", "data_class"):
            return self._pack_words(kind, key, p)
        if kind == "data_class":
            new = self.db.data_classes.get(key) is None
            lines = [f"Name: {p['name']}"] + ([f"What it holds: {p['description']}"] if p.get("description") else [])
            if new:
                lines.append("Nobody can read or write it until a role is given access to it.")
            return {"title": (f"A new access class, {p['name']}" if new else f"Change the access class {p['name']}"), "lines": lines}
        if kind == "role":
            new = self.db.roles.get(key) is None
            lines = [f"Name: {p['name']}"] + ([f"What it is for: {p['description']}"] if p.get("description") else [])
            for label, ids in (("Reads", p["read"]), ("Reads and changes", p["write"])):
                if ids:
                    lines.append(f"{label}: " + ", ".join(self._class_label(c) for c in ids))
            for flag, words in (("policy_owner", "Approves changes to how the organization works"),
                                ("member_admin", "Manages members: adds people, gives roles, issues passphrases"),
                                ("break_glass", "May open what a subject's restriction withholds, with a reason")):
                if p.get(flag):
                    lines.append(words)
            lines.append("Only people hold it, never an agent or a service." if p["people_only"]
                         else "An agent or a service may hold it too.")
            return {"title": (f"A new role, {p['name']}" if new else f"Change the role {p['name']}"), "lines": lines}
        if kind == "setting":
            now = self.organization.get(key)
            if key in self.declared_groups():
                g = self.declared_groups()[key]
                names = {f["name"]: f for f in g["fields"]}
                cur = now if isinstance(now, dict) else {}
                lines = [f"{names[n]['label']}: {self._setting_text(v) or 'nothing'} (was {self._setting_text(cur.get(n)) or 'nothing'})"
                         for n, v in p["values"].items() if n in names]
                return {"title": f"Change the {g['label']} settings", "lines": lines}
            label = CORE_LABELS.get(key, key)
            return {"title": f"Change {label[:1].lower() + label[1:]}",
                    "lines": [f"{label}: {p['value'] or 'nothing'} (was {str(now or '') or 'nothing'})"]}
        if kind == "hosted":
            who = self.member_name_of(p["agent"])
            if p.get("remove"):
                return {"title": f"Stop {who} using {p['spec']}",
                        "lines": [f"{who} may no longer use {p['spec']}, a model that sends what it reads off the premises."]}
            what = self._hostable(p["spec"]) or self.hosted_models(p["agent"]).get(p["spec"]) or {}
            lines = [f"{who} may use {p['spec']}"
                     + (f", run by {what['provider']} ({what.get('region') or 'outside'})" if what.get("provider") else "")
                     + ". What it is given goes there."]
            lines.append(f"{who} may be given files on it (their words, pictures and bytes go there too)." if p.get("files")
                         else f"{who} is given no files on it: it answers from what an agent here read.")
            return {"title": f"Let {who} use {p['spec']}" + (" and read files" if p.get("files") else ""), "lines": lines}
        add, drop = p.get("add") or [], p.get("drop") or []
        lines = ([f"Agents with internet access may read: {', '.join(add)}"] if add else []) + (
            [f"Agents with internet access may no longer read: {', '.join(drop)}"] if drop else [])
        return {"title": "Change the addresses agents may read", "lines": lines}

    def _pack_words(self, kind: str, key: str, p: dict) -> dict:
        """What approving the pack's new text of a role or access class does: each thing that differs, the organization's
        version first and the pack's after it."""
        have = (self.db.roles if kind == "role" else self.db.data_classes).get(key) or {}
        here = self._role_payload(have) if kind == "role" and have else {"name": have.get("name", ""),
                                                                           "description": have.get("description") or ""}
        what = "role" if kind == "role" else "access class"
        lines = []

        def classes(ids):
            return ", ".join(self._class_label(c) for c in ids) or "nothing"
        for k, label in (("name", "Name"), ("description", "What it is for" if kind == "role" else "What it holds"),
                         ("read", "Reads"), ("write", "Reads and changes"), ("people_only", "Who may hold it"),
                         ("policy_owner", "Approves changes to how the organization works"),
                         ("member_admin", "Manages members"), ("break_glass", "May open what a subject's restriction withholds")):
            if k not in p or _same(here.get(k), p[k]):
                continue
            a, b = here.get(k), p[k]
            if k in ("read", "write"):
                a, b = classes(a or []), classes(b or [])
            elif k == "people_only":
                a, b = ("only people" if a else "people, agents and services"), ("only people" if b else "people, agents and services")
            elif isinstance(b, bool):
                a, b = ("yes" if a else "no"), ("yes" if b else "no")
            lines.append(f"{label}: here, {a or 'nothing'}; the overlay's new text, {b or 'nothing'}")
        lines.append(f"Approving puts the overlay's text in force in place of what was changed here. Declining keeps "
                     f"what was changed here.")
        return {"title": f"The overlay has a new text for the {what} {p['name']}", "lines": lines}

    @staticmethod
    def _setting_text(v) -> str:
        if isinstance(v, bool):
            return "yes" if v else "no"
        if isinstance(v, list):
            return ", ".join(str(x) for x in v)
        return "" if v is None else str(v)

    def _class_label(self, cid: str) -> str:
        row = self.db.data_classes.get(cid)
        return (row or {}).get("name") or next((d.get("name") for d in self.pack.all_data_classes() if d["id"] == cid), cid)

    def member_name_of(self, mid: str) -> str:
        row = self.db.members.get(mid)
        return (row or {}).get("name") or mid

    # ------------------------------------------------------------------ the organization's version of what its pack brought
    @staticmethod
    def _pack_role_text(pack, rid: str) -> dict | None:
        """What the organization's own pack (not a module) says of a role, as ``propose_role`` takes it: its words and its
        grants. None when the pack has no such role."""
        r = next((x for x in (getattr(pack, "roles", None) or []) if x["id"] == rid), None)
        if r is None:
            return None
        g = (getattr(pack, "grants", None) or {}).get(rid) or {}
        write = sorted(dict.fromkeys(g.get("write", [])))
        flags = {k: bool(g.get(k)) for k in FLAGS}
        return {"name": r["name"], "description": " ".join(str(r.get("description") or "").split()),
                "people_only": bool(r.get("people_only")) or any(flags.values()),
                "read": sorted(c for c in dict.fromkeys(g.get("read", [])) if c not in write), "write": write, **flags}

    @staticmethod
    def _pack_class_text(pack, did: str) -> dict | None:
        d = next((x for x in (getattr(pack, "data_classes", None) or []) if x["id"] == did), None)
        if d is None:
            return None
        return {"name": d.get("name", did), "description": " ".join(str(d.get("description") or "").split())}

    @staticmethod
    def _changed_marks(row: dict, have: dict, pack_text: dict | None, mine: dict) -> dict:
        """What an approved change leaves on the row of a role or data class its pack brought: who changed it, and what the
        pack said then (kept from the first change, so a later upgrade is compared with what the organization started from).
        Taking the pack's own text (an upgrade's proposal) or putting it back as the pack has it ends the difference. A
        role or class made under Settings carries no mark."""
        if have.get("made_by"):
            return {}
        if row["payload"].get("from_pack") or (pack_text is not None and mine == pack_text):
            return {"changed_by": None, "pack_text": None}
        return {"changed_by": row["author"], "pack_text": have.get("pack_text") or pack_text}

    def changed_here(self, kind: str, rid: str) -> dict | None:
        """The row of a role (``kind`` ``"role"``) or data class that the organization changed from what its pack brought, or
        None: the page says so, and an upgrade of the pack does not overwrite it."""
        row = (self.db.roles if kind == "role" else self.db.data_classes).get(rid)
        return row if row and row.get("changed_by") else None

    def _pack_policy_upgrade(self, actor: dict, p, root: int) -> list[str]:
        """What an upgrade of the organization's pack ``p`` does to the words of its roles and data classes. One the
        organization did not change here takes the pack's new words. One it did change is left as the organization's:
        where the pack's text moved on from what it said when the organization changed it, the pack's new text is proposed
        against the organization's (a policy owner other than the one upgrading approves or declines it). Returns the
        proposals, as ``role <id>`` or ``access class <id>``."""
        proposed = []
        for kind, table, items in (("role", self.db.roles, p.roles), ("data_class", self.db.data_classes, p.data_classes)):
            for item in items:
                rid = item["id"]
                row = table.get(rid)
                if not row or row.get("made_by") or row.get("module"):
                    continue
                new = self._pack_role_text(p, rid) if kind == "role" else self._pack_class_text(p, rid)
                if not row.get("changed_by"):
                    words = {k: new[k] for k in ("name", "description") if row.get(k) != new[k]}
                    if words:
                        table.set(rid, words)
                        self.track.append(actor, "role.words_set" if kind == "role" else "data_class.words_set",
                                          f"{kind}:{rid}", cause=root,
                                          data={"words": words, "was": {k: row.get(k) for k in words}})
                    continue
                if _same(row.get("pack_text"), new):
                    continue  # the pack did not move on from what the organization changed
                here = self._role_payload(row) if kind == "role" else {"name": row["name"],
                                                                        "description": row.get("description") or ""}
                if _same(here, new):
                    table.set(rid, {"changed_by": None, "pack_text": None})  # the pack came to say what the organization says
                    continue
                label = "role" if kind == "role" else "access class"
                self._policy_propose(actor, kind, rid, {**new, "from_pack": True},
                                     f"The overlay {p.version} says this {label} differently from what was changed here",
                                     f"The overlay has a new text for the {label} {new['name']}",
                                     f"{actor.get('name') or actor['id']} put the overlay into force. Compare its text with what "
                                     f"was changed here, then approve or decline it, on Settings under "
                                     f"{'Roles' if kind == 'role' else 'Access classes'}.",
                                     "/settings/roles" if kind == "role" else "/settings/data-classes")
                proposed.append(f"{label} {rid}")
        return proposed

    def _kept_pack_text(self, row: dict) -> None:
        """A proposal of the pack's new text was declined or withdrawn: the organization keeps its version, and the pack's text
        it was compared with is what the next upgrade is compared against."""
        p = row["payload"]
        if not p.get("from_pack"):
            return
        table = self.db.roles if row["kind"] == "role" else self.db.data_classes
        if table.get(row["key"]):
            table.set(row["key"], {"pack_text": {k: v for k, v in p.items() if k != "from_pack"}})
            self._defs_reset()

    # ------------------------------------------------------------------ data classes
    def propose_data_class(self, actor: dict, did: str, name: str, description: str = "", note: str = "") -> dict:
        """Propose a new data class, or a new name or description for one made under Settings or one the organization's own
        pack brought. A module's changes by an upgrade of it."""
        from .hub import Invalid
        name = " ".join(str(name or "").split())
        description = " ".join(str(description or "").split())[:MAX_WORDS]
        did = (str(did or "").strip() or _slug(name))
        if not name or len(name) > 80:
            raise Invalid("an access class needs a name of at most 80 characters")
        row = self.db.data_classes.get(did)
        if row is None:
            if not ID.fullmatch(did):
                raise Invalid("the access class's id is lower-case letters, digits and dashes, starting with a letter "
                              "(2 to 40 characters)")
            if did in {d["id"] for d in self.pack.all_data_classes()}:
                raise Invalid(f"there is an access class {did} already")
        elif not _changeable(row):
            raise Invalid(f"{row['name']} comes with {self._owner_words(row)}: it changes only when that is upgraded")
        elif row["name"] == name and (row.get("description") or "") == description:
            raise Invalid("that is the access class as it is: there is nothing to propose")
        payload = {"name": name, "description": description}
        row = self._policy_propose(actor, "data_class", did, payload, note, f"A data class waits for your approval: {name}",
                                   f"{actor.get('name') or actor['id']} proposed an access class, {name}. A second policy "
                                   f"owner approves it, on Settings under Data classes.", "/settings/data-classes")
        return row

    def _apply_data_class(self, actor: dict, row: dict) -> None:
        from .hub import Invalid
        did, p = row["key"], row["payload"]
        have = self.db.data_classes.get(did)
        if have is None:
            if did in {d["id"] for d in self.pack.all_data_classes()}:
                raise Invalid(f"there is an access class {did} now: propose this again")
            self.db.data_classes.insert({"_id": did, "id": did, "name": p["name"], "description": p["description"],
                                         "module": "", "made_by": row["author"]})
        elif _changeable(have):
            self.db.data_classes.set(did, {"name": p["name"], "description": p["description"],
                                           **self._changed_marks(row, have, self._pack_class_text(self.pack, did),
                                                                 {"name": p["name"], "description": p["description"]})})
        else:
            raise Invalid(f"{have['name']} comes with {self._owner_words(have)}")

    def _owner_words(self, row: dict) -> str:
        return f"the {row['module']} module" if row.get("module") else "the organization's overlay"

    # ------------------------------------------------------------------ roles
    def propose_role(self, actor: dict, rid: str, name: str, description: str = "", *, people_only: bool = False,
                     read=(), write=(), policy_owner: bool = False, member_admin: bool = False,
                     break_glass: bool = False, note: str = "") -> dict:
        """Propose a new role with what it reads and writes, or new words and grants for one made under Settings or one the
        organization's own pack brought. A role that approves changes, manages members or opens withheld files is for people
        only. Another policy owner approves."""
        from .hub import Invalid
        name = " ".join(str(name or "").split())
        description = " ".join(str(description or "").split())[:MAX_WORDS]
        rid = (str(rid or "").strip() or _slug(name))
        if not name or len(name) > 80:
            raise Invalid("a role needs a name of at most 80 characters")
        have = self.db.roles.get(rid)
        if have is None:
            if not ID.fullmatch(rid) or rid == "everyone":
                raise Invalid("the role's id is lower-case letters, digits and dashes, starting with a letter "
                              "(2 to 40 characters)")
            if rid in self.pack.role_ids():
                raise Invalid(f"there is a role {rid} already")
        elif not _changeable(have):
            raise Invalid(f"{have['name']} comes with {self._owner_words(have)}: it changes only when that is upgraded")
        classes = self.data_class_ids()
        read, write = sorted(dict.fromkeys(read)), sorted(dict.fromkeys(write))
        bad = [c for c in (*read, *write) if c not in classes]
        if bad:
            raise Invalid(f"there is no access class {', '.join(bad)}")
        read = [c for c in read if c not in write]  # to change is to read as well
        flags = {"policy_owner": bool(policy_owner), "member_admin": bool(member_admin), "break_glass": bool(break_glass)}
        people_only = bool(people_only) or any(flags.values())
        payload = {"name": name, "description": description, "people_only": people_only, "read": read, "write": write,
                   **flags}
        if have is not None and self._role_payload(have) == payload:
            raise Invalid("that is the role as it is: there is nothing to propose")
        return self._policy_propose(actor, "role", rid, payload, note, f"A role waits for your approval: {name}",
                                    f"{actor.get('name') or actor['id']} proposed a role, {name}. A second policy owner "
                                    f"approves it, on Settings under Roles.", "/settings/roles")

    def role_grants(self, rid: str) -> dict:
        """What a role is given, as ``propose_role`` takes it: ``{read, write, policy_owner, member_admin, break_glass}``."""
        g = {"read": [], "write": [], "policy_owner": False, "member_admin": False, "break_glass": False}
        for (o, r, _) in self.authz.read(subject=f"role:{rid}#assignee"):
            if o.startswith("data_class:") and r in ("reader", "writer"):
                g["read" if r == "reader" else "write"].append(o[11:])
            elif o == "organization:main" and r in g:
                g[r] = True
        g["read"] = sorted(c for c in g["read"] if c not in g["write"])
        g["write"] = sorted(g["write"])
        return g

    def _role_payload(self, row: dict) -> dict:
        return {"name": row["name"], "description": row.get("description") or "", "people_only": bool(row.get("people_only")),
                **self.role_grants(row["id"])}

    def _apply_role(self, actor: dict, row: dict) -> None:
        from .hub import Invalid
        rid, p = row["key"], row["payload"]
        have = self.db.roles.get(rid)
        if have is None:
            if rid in self.pack.role_ids():
                raise Invalid(f"there is a role {rid} now: propose this again")
        elif not _changeable(have):
            raise Invalid(f"{have['name']} comes with {self._owner_words(have)}")
        classes = self.data_class_ids()
        missing = [c for c in (*p["read"], *p["write"]) if c not in classes]
        if missing:
            raise Invalid(f"there is no access class {', '.join(missing)} now: propose this again")
        owners = self.policy_owner_count()
        if have is None:
            self.db.roles.insert({"_id": rid, "id": rid, "name": p["name"], "description": p["description"], "module": "",
                                  "people_only": 1 if p["people_only"] else 0, "made_by": row["author"]})
        else:
            words = {"name": p["name"], "description": p["description"], "people_only": 1 if p["people_only"] else 0}
            mine = {k: p[k] for k in ROLE_KEYS}
            self.db.roles.set(rid, {**words, **self._changed_marks(row, have, self._pack_role_text(self.pack, rid), mine)})
        grants = {"read": p["read"], "write": p["write"], **{k: p[k] for k in ("policy_owner", "member_admin", "break_glass")}}
        want = {tuple(t) for t in self._grant_tuples(types.SimpleNamespace(grants={rid: grants}))}
        held = {tuple(t) for t in self.authz.read(subject=f"role:{rid}#assignee")
                if (t[0].startswith("data_class:") and t[1] in ("reader", "writer"))
                or (t[0] == "organization:main" and t[1] in ("policy_owner", "member_admin", "break_glass"))}
        if want - held:
            self.authz.write(sorted(want - held))
        if held - want:
            self.authz.delete(sorted(held - want))
        gone = self._drop_non_people(actor, rid, "the role is for people only") if p["people_only"] else []
        if held - want or gone:
            self._keep_a_policy_owner(owners)
            if (held - want) or gone:
                self.credentials_within_reach(actor, f"the role {p['name']} was changed")
        if want != held or have is None:
            self.track.append(actor, "role.changed" if have else "role.made", f"role:{rid}",
                              data={"name": p["name"], "people_only": p["people_only"], "granted": sorted(map(list, want - held)),
                                    "revoked": sorted(map(list, held - want)), "taken_from": gone, "asked_by": row["author"]})
        self._defs_reset()

    # ------------------------------------------------------------------ settings
    def setting_fields(self, key: str) -> list[dict]:
        """The fields a setting is proposed by: a declared group's, or the single text of one of the law's."""
        if key in self.declared_groups():
            return self.declared_groups()[key]["fields"]
        return [{"name": "value", "label": CORE_LABELS[key], "kind": "text", "help": "", "required": False}]

    def clean_setting(self, key: str, given: dict) -> dict:
        """The values of a setting's fields as they are kept, checked (``{field: value}``). A field the form did not
        carry is left as it is."""
        from .hub import Invalid
        out = {}
        for f in self.setting_fields(key):
            n = f["name"]
            if n not in given:
                continue
            v, label = given[n], f["label"]
            kind = f["kind"]
            if kind == "yes_no":
                v = v is True or str(v).lower() in ("1", "true", "yes", "on")
            elif kind == "number":
                if str(v).strip() == "":
                    if f.get("required"):
                        raise Invalid(f"{label}: give a number")
                    v = None
                else:
                    try:
                        num = float(str(v).strip())
                    except ValueError:
                        raise Invalid(f"{label}: give a number") from None
                    v = int(num) if num == int(num) else num
                    if f.get("min") is not None and v < f["min"] or f.get("max") is not None and v > f["max"]:
                        raise Invalid(f"{label}: a number from {f.get('min', 'any')} to {f.get('max', 'any')}")
            elif kind == "words":
                if isinstance(v, str):
                    v = re.split(r"[,\n]", v)
                v = [" ".join(str(x).split()) for x in (v or []) if str(x).strip()]
                if any(len(x) > 100 for x in v):
                    raise Invalid(f"{label}: each is at most 100 characters")
                if f.get("required") and not v:
                    raise Invalid(f"{label}: give at least one")
            elif kind == "person":
                v = str(v or "").strip()
                if v:
                    m = self.db.members.get(v)
                    if not m or m["kind"] != "person" or m["status"] != "active":
                        raise Invalid(f"{label}: {v} is not a person here who is switched on")
                elif f.get("required"):
                    raise Invalid(f"{label}: choose a person")
            elif kind == "choice":
                v = str(v or "").strip()
                if v not in f["choices"] and not (v == "" and not f.get("required")):
                    raise Invalid(f"{label}: choose one of {', '.join(f['choices'])}")
            else:
                v = " ".join(str(v or "").split())
                if len(v) > (200 if key in CORE_LABELS else 300):
                    raise Invalid(f"{label}: at most {200 if key in CORE_LABELS else 300} characters")
                if f.get("required") and not v:
                    raise Invalid(f"{label}: this cannot be empty")
            out[n] = v
        return out

    def propose_setting(self, actor: dict, key: str, given: dict, note: str = "") -> dict:
        """Propose new values for the law the organization works under (``jurisdiction``, ``privacy_law``,
        ``data_residency``) or for the fields of a settings group its overlay declares. Another policy owner approves."""
        from .hub import Invalid
        if key not in self.ORGANIZATION_PROPOSED and key not in self.declared_groups():
            raise Invalid(f"{key!r} is not a setting that is proposed here")
        values = self.clean_setting(key, given)
        now = self.organization.get(key)
        if key in self.declared_groups():
            cur = now if isinstance(now, dict) else {}
            values = {n: v for n, v in values.items() if not _same(cur.get(n), v) and not (v in ("", None, []) and n not in cur)}
            if not values:
                raise Invalid("those are the settings as they are: there is nothing to propose")
            payload = {"values": values}
        else:
            if values.get("value", "") == str(now or ""):
                raise Invalid("that is the setting as it is: there is nothing to propose")
            payload = {"value": values["value"]}
        label = self.setting_label(key)
        return self._policy_propose(actor, "setting", key, payload, note, f"A change to {label} waits for your approval",
                                    f"{actor.get('name') or actor['id']} proposed a change to {label}. A second policy "
                                    f"owner approves it, on its page under Settings.", self.setting_href(key))

    def policy_href(self, row: dict) -> str:
        """Where the change is read and approved."""
        return {"data_class": "/settings/data-classes", "role": "/settings/roles",
                "setting": self.setting_href(row["key"])}.get(row["kind"], "/settings/data-location")

    def setting_href(self, key: str) -> str:
        return f"/settings/declared/{key}" if key in self.declared_groups() else "/settings/data-location"

    def _apply_setting(self, actor: dict, row: dict) -> None:
        from .hub import Invalid
        key, p = row["key"], row["payload"]
        local = dict(self.db.get_setting("organization_local", {}) or {})
        before = self.organization.get(key)
        if key in self.declared_groups():
            values = self.clean_setting(key, p["values"])  # the group may have changed since it was proposed
            local[key] = {**(local.get(key) if isinstance(local.get(key), dict) else {}), **values}
            after = {**(before if isinstance(before, dict) else {}), **values}
            changed = {n: {"from": (before or {}).get(n) if isinstance(before, dict) else None, "to": v}
                       for n, v in values.items()}
        elif key in self.ORGANIZATION_PROPOSED:
            value = self.clean_setting(key, {"value": p["value"]})["value"]
            local[key], after = value, value
            changed = {key: {"from": before, "to": value}}
        else:
            raise Invalid(f"{key!r} is not a setting that is proposed here")
        self.db.set_setting("organization_local", local)
        self.track.append(actor, "organization.changed", f"organization:{self.organization.get('id', 'main')}",
                          data={"changed": changed, "asked_by": row["author"]})

    # ------------------------------------------------------------------ models off the premises, and reading files on them
    def propose_hosted(self, actor: dict, agent: str, spec: str, *, files: bool = False, remove: bool = False,
                       note: str = "") -> dict:
        """Propose that an agent may use a model off the premises (and be given files on it), or no longer may. What the
        organization's overlay lists changes only by a reviewed upgrade of it; the server must allow such models too."""
        from .hub import Invalid
        target = self.db.members.get(agent)
        spec = str(spec or "").strip()
        if not target or target["kind"] != "agent":
            raise Invalid("name an agent")
        if not spec or not self.off_premises(spec):
            raise Invalid(f"{spec or 'that'} runs on the premises: only a model that sends data off the premises is listed here")
        mine = self.db.hosted_listings.get(f"{agent}|{spec}")
        listed = self.hosted_models(agent).get(spec)
        who = target["name"]
        if remove:
            if mine is None:
                raise Invalid(f"{spec} is listed for {who} by the organization's overlay: only a reviewed upgrade of it "
                              f"takes it away" if listed else f"{spec} is not listed for {who}")
            if (target.get("profile") or {}).get("model") == spec:
                raise Invalid(f"{who} answers with {spec} now: move it to another model first")
            payload = {"agent": agent, "spec": spec, "remove": True}
        else:
            what = self._hostable(spec)
            if not listed and not what:
                why = getattr(self.models, "not_hosted", lambda n: None)(spec.partition("/")[0])
                raise Invalid(f"{spec} cannot be listed here" + (f": {why}" if why else ": only a reviewed upgrade of the "
                                                                  "organization's overlay lists a model of that kind"))
            if not listed:
                why = self.models.not_hosted(spec.partition("/")[0])
                if why:
                    raise Invalid(why)
            have_files = bool((listed or {}).get("files"))
            if listed and have_files == bool(files):
                raise Invalid(f"{who} may use {spec}" + (" and be given files on it" if files else " and is given no files "
                              "on it") + " already: there is nothing to propose")
            payload = {"agent": agent, "spec": spec, "files": bool(files)}
        words = self.policy_words({"kind": "hosted", "key": f"{agent}|{spec}", "payload": payload})
        return self._policy_propose(actor, "hosted", f"{agent}|{spec}", payload, note,
                                    f"A change to what {who} sends off the premises waits for your approval",
                                    f"{actor.get('name') or actor['id']} proposed: {words['title']}. A second policy owner "
                                    f"approves it, on Settings under Where data goes.", "/settings/data-location")

    def _apply_hosted(self, actor: dict, row: dict) -> None:
        from .hub import Invalid, member_ref
        p = row["payload"]
        agent, spec = p["agent"], p["spec"]
        target = self.db.members.get(agent)
        if not target or target["kind"] != "agent":
            raise Invalid(f"{agent} is not an agent now")
        lid = f"{agent}|{spec}"
        if p.get("remove"):
            if (target.get("profile") or {}).get("model") == spec:
                raise Invalid(f"{target['name']} answers with {spec} now: move it to another model first")
            if self.db.hosted_listings.get(lid) is None:
                raise Invalid(f"{spec} is not listed for {target['name']} by the organization now")
            self.db.hosted_listings.delete({"_id": lid})
            self.track.append(actor, "agent.hosted_unlisted", member_ref(agent),
                              data={"spec": spec, "asked_by": row["author"], "approved_by": actor["id"]})
            return
        listed = self.hosted_models(agent).get(spec)
        what = listed or self._hostable(spec)
        if not what:
            raise Invalid(f"{spec} cannot be listed here now: propose it again")
        why = self.models.not_hosted(spec.partition("/")[0])
        if why and not listed:
            raise Invalid(why)
        doc = {"_id": lid, "agent_id": agent, "spec": spec, "provider": what["provider"], "region": what["region"],
               "version": row["version"], "author": row["author"], "approved_by": actor["id"], "approved_at": utcnow(),
               "files": 1 if p.get("files") else 0}
        if self.db.hosted_listings.get(lid) is None:
            self.db.hosted_listings.insert(doc)
        else:
            self.db.hosted_listings.set(lid, {k: v for k, v in doc.items() if k != "_id"})
        self.track.append(actor, "agent.hosted_listed", member_ref(agent),
                          data={"spec": spec, "provider": what["provider"], "region": what["region"],
                                "files": bool(p.get("files")), "version": row["version"], "asked_by": row["author"],
                                "approved_by": actor["id"]})

    # ------------------------------------------------------------------ internet addresses
    INTERNET_LOCAL = "internet_local"

    def internet_allowed(self) -> dict:
        """The addresses agents with internet access may read: ``{"pack": [...], "added": [...], "dropped": [...], "now": [...]}``,
        the overlay's own list, what a second policy owner approved on top, and what they took away."""
        table = (self.db.get_setting("pack_config") or {}).get("internet")
        # the reviewed list, even an empty one: only a pack that pinned none falls back to what is in memory
        pinned = (table.get("allow_domains") or []) if isinstance(table, dict) and "allow_domains" in table \
            else ((getattr(self.pack, "internet", None) or {}).get("allow_domains") or [])
        local = self.db.get_setting(self.INTERNET_LOCAL, {}) or {}
        add, drop = list(local.get("add") or []), list(local.get("drop") or [])
        return {"pack": sorted(pinned), "added": sorted(add), "dropped": sorted(drop),
                "now": sorted((set(pinned) | set(add)) - set(drop))}

    def _internet_with_local(self, table: dict) -> dict:
        """The pinned ``[internet]`` table with the addresses a second policy owner added or took away."""
        if not table:
            return table
        local = self.db.get_setting(self.INTERNET_LOCAL, {}) or {}
        if not local:
            return table
        now = (set(table.get("allow_domains") or []) | set(local.get("add") or [])) - set(local.get("drop") or [])
        return {**table, "allow_domains": sorted(now)}

    INTERNET_FRESH = 5   # seconds a process goes on with the address list it has read before it reads the approved one again

    def refresh_internet(self, every: float | None = None) -> None:
        """Read the addresses approved on Settings from the database, at most every few seconds: a second policy owner's
        approval is made by one process (``_apply_internet``) and the others (other workers) read it here, when the list is
        consulted (``web_access.fetch``)."""
        import time
        every = self.INTERNET_FRESH if every is None else every
        if time.monotonic() - self.__dict__.get("_internet_read", -1e9) < every or not getattr(self.pack, "internet", None):
            return
        self._internet_read = time.monotonic()
        pinned = (self.db.get_setting("pack_config") or {}).get("internet")
        if pinned and self.db.get_setting(self.INTERNET_LOCAL):  # nothing approved here: the list in memory is the pinned one
            table = self._internet_with_local(pinned)
            if table != self.pack.internet:
                self.pack.internet = table

    def propose_internet(self, actor: dict, add=(), drop=(), note: str = "") -> dict:
        """Propose that agents with internet access may read more addresses, or fewer. Another policy owner approves."""
        from .hub import Invalid
        from . import web_access
        if not (getattr(self.pack, "internet", None) or {}).get("agents"):
            raise Invalid("no agent has internet access here: the addresses are for them, and which agents have it changes "
                          "only by a reviewed upgrade of the organization's overlay")
        add = sorted({str(a).strip().lower() for a in add if str(a).strip()})
        drop = sorted({str(a).strip().lower() for a in drop if str(a).strip()})
        bad = [a for a in add if not web_access.HOST.fullmatch(a)]
        if bad:
            raise Invalid(f"{', '.join(bad)}: give an address as its name alone (python.org), with no https:// and no path")
        now = set(self.internet_allowed()["now"])
        add, drop = [a for a in add if a not in now], [a for a in drop if a in now]
        if not add and not drop:
            raise Invalid("that is the list as it is: there is nothing to propose")
        return self._policy_propose(actor, "internet", "allow_domains", {"add": add, "drop": drop}, note,
                                    "A change to what agents may read on the internet waits for your approval",
                                    f"{actor.get('name') or actor['id']} proposed a change to the addresses agents with "
                                    f"internet access may read. A second policy owner approves it, on Settings under Where "
                                    f"data goes.", "/settings/data-location")

    def _apply_internet(self, actor: dict, row: dict) -> None:
        from .hub import Invalid
        if not (getattr(self.pack, "internet", None) or {}).get("agents"):
            raise Invalid("no agent has internet access now: the proposal no longer applies")
        p = row["payload"]
        have = self.internet_allowed()
        target = (set(have["now"]) | set(p.get("add") or [])) - set(p.get("drop") or [])
        pack = set(have["pack"])
        local = {"add": sorted(target - pack), "drop": sorted(pack - target)}
        self.db.set_setting(self.INTERNET_LOCAL, local)
        self.pack.internet = self._internet_with_local((self.db.get_setting("pack_config") or {}).get("internet")
                                                       or self.pack.internet)
        self.track.append(actor, "internet.addresses_changed", "organization:main",
                          data={"added": p.get("add") or [], "dropped": p.get("drop") or [], "asked_by": row["author"]})

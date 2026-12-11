"""Who may do what, as lists of groups, read and changed here (the web's Access tabs and the access page). Mixed into Hub.

The lists live in tuples (``nova/authz.py``): a scheme's view, create, edit, delete and move lists, a workflow's start list,
each exit's list, and the organization's own. A pack's ``access`` (and the older ``grants``) writes them when the
organization is installed; a change made afterwards is a proposal of the ``access`` kind (``nova/policy.py``): one policy
owner proposes it, another approves it, signed, and only then do the tuples change. What was changed here is kept
(``access_local``, a setting) and put back after anything that writes the pack's lists again (an upgrade of the
organization, a module), so an upgrade never undoes it: the lists changed here are the organization's own.

``everyone`` (every person, never an agent) may be named in a scheme's or a workflow's lists, not in the organization's.
"""
from __future__ import annotations

import copy

from .authz import SCHEME_RELATIONS

EVERYONE = "everyone"
ACTIONS = ("view", "create", "edit", "delete", "move")
POWERS = ("policy_owner", "member_admin", "break_glass")
VERBS = {"view": "view", "create": "create", "edit": "edit", "delete": "delete", "move": "move"}
POWER_WORDS = {"policy_owner": "approve changes to how the organization works",
               "member_admin": "manage members: add people, give groups, issue passphrases",
               "break_glass": "open what a subject's restriction withholds, with a reason"}
POWER_LABELS = {"policy_owner": "Policy owner", "member_admin": "Member admin", "break_glass": "Break glass"}
ACTION_LABELS = {"view": "View", "create": "Create", "edit": "Edit", "delete": "Delete", "move": "Move"}
HELP = {"view": "Read the records. Whoever may create, edit, delete or move them can read them too.",
        "create": "Make a new record by hand.",
        "edit": "Change the fields of a record.",
        "delete": "Discard a record: move it to the state where it is gone (no record is ever erased).",
        "move": "Move a record from one state to the next, where no exit of its own list says who."}


def _group_of(sub: str) -> str | None:
    return sub[6:-7] if sub.startswith("group:") and sub.endswith("#member") else None


def _set(gid: str) -> str:
    return f"group:{gid}#member"


class AccessEditMixin:
    # ------------------------------------------------------------------ the lists as they stand
    def _groups_on(self, obj: str, relation: str) -> list[str]:
        return sorted({g for (_, _, s) in self.authz.read(obj=obj, relation=relation) if (g := _group_of(s))})

    def group_names(self) -> dict[str, str]:
        """Every group by id, with its name (``everyone`` too)."""
        out = {r["id"]: r["name"] for r in self.roles()}
        out[EVERYONE] = "Everyone"
        return out

    def group_name(self, gid: str) -> str:
        return self.group_names().get(gid, gid)

    def scheme_lists(self, sid: str) -> dict[str, list[str]]:
        """The five lists of a scheme (an access class): the groups that may view, create, edit, delete and move the records
        of the types that name it. The view list is the groups named for viewing: whoever may do any of the others may view
        too (``viewers``)."""
        return {a: self._groups_on(f"scheme:{sid}", rel) for a, rel in SCHEME_RELATIONS.items()}

    def scheme_viewers(self, sid: str) -> list[str]:
        """Every group that may view a scheme's records: those named for viewing, and those that create, edit, delete or move."""
        lists = self.scheme_lists(sid)
        return sorted({g for a in ACTIONS for g in lists[a]})

    def workflow_lists(self, wid: str) -> dict:
        """A workflow's lists: ``start`` (the groups that may start it) and ``exits``: each exit (an edge out of a state)
        with the groups that take it (empty: the work of the state it leaves is taken by its own role, as before)."""
        wf, _ = self.workflow(wid)
        edges = [{"id": e_["id"], "label": e_.get("label") or e_["id"], "from": e_.get("from"), "to": e_.get("to")}
                 for e_ in (wf.shape or {}).get("edges", [])]
        return {"start": self._groups_on(f"workflow:{wid}", "starter"),
                "exits": [{**e_, "groups": self._groups_on(f"exit:{wid}/{e_['id']}", "taker")} for e_ in edges]}

    def organization_lists(self) -> dict[str, list[str]]:
        return {p: self._groups_on("organization:main", p) for p in POWERS}

    def types_of_scheme(self, sid: str) -> list[str]:
        """The record types whose records the scheme's lists decide (those that name it), by label."""
        return [t for t, rt in sorted(self.record_types().items(), key=lambda kv: kv[1].label) if rt.data_class == sid
                and not rt.abstract]

    def list_warning(self, subject: str, action: str, groups: list[str]) -> str | None:
        """A warning in plain words for a list of a scheme's: nobody may take the action, or everyone may edit or delete."""
        if not groups:
            return f"Nobody may {VERBS[action]} {subject} records: its {action} list names no group."
        if EVERYONE in groups and action in ("edit", "delete"):
            return (f"Everyone may {VERBS[action]} {subject} records: its {action} list names everyone, every person in the "
                    f"organization.")
        return None

    # ------------------------------------------------------------------ what was changed here
    def access_local(self) -> dict:
        return self.db.get_setting("access_local", {}) or {}

    def access_local_start(self, wid: str) -> list[str] | None:
        """The Start list of a workflow as it was changed here, or None when it never was."""
        got = ((self.access_local().get("workflows") or {}).get(wid) or {}).get("start")
        return None if got is None else list(got)

    def access_in_force(self, access: dict | None = None) -> dict:
        """The pack's ``access`` with the lists changed here put over it (a list changed here is the list)."""
        out = copy.deepcopy(access if access is not None else (getattr(self.pack, "access", None) or {}))
        local = self.access_local()
        for sid, lists in (local.get("schemes") or {}).items():
            out.setdefault("schemes", {}).setdefault(sid, {}).update(copy.deepcopy(lists))
        for wid, spec in (local.get("workflows") or {}).items():
            have = out.setdefault("workflows", {}).setdefault(wid, {})
            if "start" in spec:
                have["start"] = list(spec["start"])
            if spec.get("exits"):
                have.setdefault("exits", {}).update(copy.deepcopy(spec["exits"]))
        if local.get("organization"):
            out.setdefault("organization", {}).update(copy.deepcopy(local["organization"]))
        return out

    def _local_tuples(self) -> dict[tuple[str, str], set[str]]:
        """What each list changed here says, as ``(object, relation)`` to the groups: what the tuples must be."""
        local, want = self.access_local(), {}
        for sid, lists in (local.get("schemes") or {}).items():
            for action, groups in lists.items():
                want[(f"scheme:{sid}", SCHEME_RELATIONS[action])] = set(groups)
        for wid, spec in (local.get("workflows") or {}).items():
            if "start" in spec:
                want[(f"workflow:{wid}", "starter")] = set(spec["start"])
            for edge, groups in (spec.get("exits") or {}).items():
                want[(f"exit:{wid}/{edge}", "taker")] = set(groups)
        for power, groups in (local.get("organization") or {}).items():
            want[("organization:main", power)] = set(groups)
        return want

    def keep_access_lists(self) -> bool:
        """Put the tuples of every list changed here back as they were approved, after something that writes the pack's lists
        again (an upgrade of the organization or a module). Idempotent; True when it wrote anything."""
        wrote = False
        for (obj, rel), groups in self._local_tuples().items():
            have = {g for (_, _, s) in self.authz.read(obj=obj, relation=rel) if (g := _group_of(s))}
            if have != groups:
                self.authz.delete([(obj, rel, _set(g)) for g in have - groups])
                self.authz.write([(obj, rel, _set(g)) for g in groups - have])
                wrote = True
        if wrote:
            self._defs.pop(("exit takers",), None)
        if self.access_local() and self.pack is not None:
            self.pack.access = self.access_in_force(self.pack.access)
        return wrote

    def keep_groups(self, actor: dict | None = None) -> None:
        """What a hub keeps true about groups when it opens and after an install or an upgrade: the lists changed here as they
        were approved, and one record for each group."""
        self.keep_access_lists()
        self.sync_group_records(actor)

    # ------------------------------------------------------------------ proposing a change
    def _clean_groups(self, groups, *, org: bool = False) -> list[str]:
        from .hub import Invalid
        known = set(self.group_names()) - ({EVERYONE} if org else set())
        out = sorted(dict.fromkeys(str(g) for g in (groups or []) if str(g)))
        bad = [g for g in out if g not in known]
        if bad:
            raise Invalid(f"there is no group {', '.join(bad)}" if EVERYONE not in bad or len(bad) > 1 or not org else
                          "everyone is not named in the organization's lists: they would make every person a policy owner")
        return out

    def propose_access(self, actor: dict, target: tuple, lists: dict, note: str = "") -> dict:
        """Propose new lists. ``target``: ``("scheme", id)`` with ``lists`` of view, create, edit, delete and move;
        ``("workflow", id)`` with ``start`` and ``exits`` (an exit's id to its groups); ``("organization",)`` with
        policy_owner, member_admin and break_glass. Only what differs from now is proposed; another policy owner approves."""
        from .hub import Invalid, NotFound
        kind = target[0]
        payload: dict = {"target": kind}
        if kind == "scheme":
            sid = target[1]
            if sid not in self.data_class_ids():
                raise Invalid(f"there is no access scheme {sid}")
            now = self.scheme_lists(sid)
            changed = {a: self._clean_groups(lists[a]) for a in ACTIONS if a in lists and self._clean_groups(lists[a]) != now[a]}
            payload.update(id=sid, lists=changed)
            key, name = f"scheme:{sid}", self._class_label(sid)
            what = f"the access to {name} records"
        elif kind == "workflow":
            wid = target[1]
            try:
                wf, _ = self.workflow(wid)
            except NotFound:
                raise Invalid(f"there is no workflow {wid}") from None
            now = self.workflow_lists(wid)
            have = {x["id"]: x["groups"] for x in now["exits"]}
            exits = {}
            for edge, groups in (lists.get("exits") or {}).items():
                if edge not in have:
                    raise Invalid(f"{wf.title} has no exit {edge}")
                if self._clean_groups(groups) != have[edge]:
                    exits[edge] = self._clean_groups(groups)
            payload.update(id=wid, exits=exits)
            if "start" in lists and self._clean_groups(lists["start"]) != now["start"]:
                payload["start"] = self._clean_groups(lists["start"])
            changed = {**exits, **({"start": payload["start"]} if "start" in payload else {})}
            key, name = f"workflow:{wid}", wf.title
            what = f"who may start and take the exits of {name}"
        elif kind == "organization":
            now = self.organization_lists()
            changed = {p: self._clean_groups(lists[p], org=True) for p in POWERS
                       if p in lists and self._clean_groups(lists[p], org=True) != now[p]}
            payload.update(id="", lists=changed)
            key, name = "organization", "the organization"
            what = "who holds the organization's powers"
        else:
            raise Invalid(f"{kind!r} has no access lists")
        if not changed:
            raise Invalid("those are the lists as they are: there is nothing to propose")
        return self._policy_propose(actor, "access", key, payload, note, f"A change to {what} waits for your approval",
                                    f"{actor.get('name') or actor['id']} proposed a change to {what}. A second policy owner "
                                    f"approves it, on its Access tab.", self.access_href(key))

    def access_href(self, key: str) -> str:
        """The page a change to these lists is read and approved on."""
        if key.startswith("scheme:"):
            types = self.types_of_scheme(key[7:])
            return f"/define/types/{types[0]}/access" if types else "/settings/access"
        if key.startswith("workflow:"):
            return f"/workflows/{key[9:]}/access"
        return "/settings/access"

    def _access_words(self, row: dict) -> dict:
        """What approving the change does, in plain words: each list as it will be, and as it was; and what nobody (or
        everyone) may then do."""
        p, key = row["payload"], row["key"]
        names = self.group_names()

        def said(groups):
            return ", ".join(names.get(g, g) for g in groups) or "nobody"
        lines = []
        if p["target"] == "scheme":
            sid = p["id"]
            name, now = self._class_label(sid), self.scheme_lists(sid)
            for a in ACTIONS:
                if a in p["lists"]:
                    lines.append(f"Who may {VERBS[a]} {name} records: {said(p['lists'][a])} (now {said(now[a])})")
            for a in ACTIONS:
                w = self.list_warning(name, a, p["lists"][a]) if a in p["lists"] else None
                if w:
                    lines.append(f"Take care: {w}")
            title = f"Change who may do what with {name} records"
        elif p["target"] == "workflow":
            wid = p["id"]
            try:
                wf, _ = self.workflow(wid)
                lists = self.workflow_lists(wid)
            except Exception:  # noqa: BLE001 - a workflow retired since: said in its id
                wf, lists = None, {"start": [], "exits": []}
            title_of = wf.title if wf else wid
            if "start" in p:
                lines.append(f"Who may start {title_of}: {said(p['start'])} (now {said(lists['start'])})")
                manual = wf is not None and not (wf.event or wf.schedule or wf.for_each)
                if manual and not p["start"] and not wf.starters:
                    lines.append(f"Take care: Nobody may start {title_of}: its start list names no group, and no event or "
                                 f"schedule starts it.")
            exits = {x["id"]: x for x in lists["exits"]}
            for edge, groups in p.get("exits", {}).items():
                label = (exits.get(edge) or {}).get("label") or edge
                was = (exits.get(edge) or {}).get("groups") or []
                lines.append(f"Who may take the exit {label} of {title_of}: "
                             + (said(groups) if groups else "the work of the state it leaves, as before")
                             + f" (now {said(was) if was else 'the work of the state it leaves'})")
            title = f"Change who may start and move {title_of}"
        else:
            now = self.organization_lists()
            for pw, groups in p["lists"].items():
                lines.append(f"Who may {POWER_WORDS[pw]}: {said(groups)} (now {said(now[pw])})")
                if not groups and pw != "break_glass":
                    lines.append(f"Take care: Nobody would {POWER_WORDS[pw]}.")
            title = "Change who holds the organization's powers"
        return {"title": title, "lines": lines}

    # ------------------------------------------------------------------ putting it in force
    def _apply_access(self, actor: dict, row: dict) -> None:
        """Approving a change to the lists: the tuples are written as the proposal says (what was proposed is checked again
        against what is in force now), kept in ``access_local``, and everything that read the old lists reads the new."""
        from .hub import Invalid
        p = row["payload"]
        local = copy.deepcopy(self.access_local())
        want: dict[tuple[str, str], list[str]] = {}
        if p["target"] == "scheme":
            sid = p["id"]
            if sid not in self.data_class_ids():
                raise Invalid(f"there is no access scheme {sid} now: propose this again")
            for a, groups in p["lists"].items():
                want[(f"scheme:{sid}", SCHEME_RELATIONS[a])] = self._clean_groups(groups)
                local.setdefault("schemes", {}).setdefault(sid, {})[a] = want[(f"scheme:{sid}", SCHEME_RELATIONS[a])]
        elif p["target"] == "workflow":
            wid = p["id"]
            have = {x["id"] for x in self.workflow_lists(wid)["exits"]}
            spec = local.setdefault("workflows", {}).setdefault(wid, {})
            if "start" in p:
                want[(f"workflow:{wid}", "starter")] = spec["start"] = self._clean_groups(p["start"])
            for edge, groups in p.get("exits", {}).items():
                if edge not in have:
                    raise Invalid(f"the workflow has no exit {edge} now: propose this again")
                want[(f"exit:{wid}/{edge}", "taker")] = spec.setdefault("exits", {})[edge] = self._clean_groups(groups)
        else:
            for pw, groups in p["lists"].items():
                want[("organization:main", pw)] = local.setdefault("organization", {})[pw] = self._clean_groups(groups, org=True)
                if pw in ("policy_owner", "member_admin"):
                    far = [m["name"] for g in groups for m in self.group_members(g) if m["kind"] != "person"]
                    if far:
                        raise Invalid(f"only a person may be in a group that approves changes or manages members "
                                      f"({', '.join(sorted(set(far)))} is not one)")
        owners, admins = self.policy_owner_count(), len(self.member_admins())
        before, drop_any = {}, False
        for (obj, rel), groups in want.items():
            have = {g for (_, _, s) in self.authz.read(obj=obj, relation=rel) if (g := _group_of(s))}
            before[f"{obj}#{rel}"] = sorted(have)
            gone, new = have - set(groups), set(groups) - have
            drop_any = drop_any or bool(gone)
            if gone:
                self.authz.delete([(obj, rel, _set(g)) for g in sorted(gone)])
            if new:
                self.authz.write([(obj, rel, _set(g)) for g in sorted(new)])
        self.db.set_setting("access_local", local)
        self._defs.pop(("exit takers",), None)
        self._defs_reset()
        if self.pack is not None:
            self.pack.access = self.access_in_force(self.pack.access)
        if p["target"] == "organization":
            self._keep_a_policy_owner(owners)
            self._keep_a_member_admin(admins)
        if drop_any:
            self.credentials_within_reach(actor, "who may do what was changed")
        self.track.append(actor, "access.changed", f"policy:access:{row['key']}",
                          data={"target": p["target"], "id": p.get("id", ""), "before": before,
                                "after": {f"{o}#{r}": g for (o, r), g in want.items()}, "asked_by": row["author"]})

    # ------------------------------------------------------------------ the review: what each person and group may do
    def _types_for_review(self) -> list:
        return [(t, rt) for t, rt in sorted(self.record_types().items(), key=lambda kv: kv[1].label.casefold())
                if not rt.abstract]

    def _workflows_for_review(self) -> list:
        out = []
        for w in self.workflows():
            wf = w["workflow"]
            edges = [{"id": x["id"], "label": x.get("label") or x["id"], "from": x.get("from"), "to": x.get("to")}
                     for x in (wf.shape or {}).get("edges", [])]
            out.append((wf, edges))
        return sorted(out, key=lambda x: x[0].title.casefold())

    def access_of_member(self, member: dict) -> dict:
        """What one member may do: for each record type its five actions, for each workflow whether they may start it and
        which of its exits they may take, and the organization's powers. Each is what the checker (``allowed``) says."""
        types = [{"id": t, "label": rt.label, "scheme": rt.data_class, "scheme_name": self._class_label(rt.data_class),
                  "can": {a: self.allowed(member, a, ("type", t)) for a in ACTIONS}} for t, rt in self._types_for_review()]
        flows = []
        for wf, edges in self._workflows_for_review():
            flows.append({"id": wf.id, "title": wf.title, "start": self.allowed(member, "start", ("workflow", wf.id)),
                          "exits": [{**x, "can": self.allowed(member, "take", ("exit", wf.id, x["id"]))} for x in edges]})
        return {"types": types, "workflows": flows,
                "organization": {p: self.allowed(member, p, ("org",)) for p in POWERS}}

    def access_of_group(self, gid: str) -> dict:
        """What a group's members may do, read from the lists: the same shape as ``access_of_member``. An exit with no list of
        its own is taken by the work of the state it leaves (``via_work``), whose role is the group, or, with no such work, by
        whoever may move the records."""
        def has(groups):
            return gid in groups or (EVERYONE in groups and gid != EVERYONE) or (gid == EVERYONE and EVERYONE in groups)
        types = []
        for t, rt in self._types_for_review():
            lists = self.scheme_lists(rt.data_class)
            can = {a: has(lists[a]) for a in ACTIONS}
            can["view"] = can["view"] or any(can[a] for a in ACTIONS)
            types.append({"id": t, "label": rt.label, "scheme": rt.data_class, "scheme_name": self._class_label(rt.data_class),
                          "can": can})
        flows = []
        for wf, edges in self._workflows_for_review():
            exits = []
            for x in edges:
                named = self._groups_on(f"exit:{wf.id}/{x['id']}", "taker")
                via = False
                if named:
                    ok = has(named)
                else:
                    roles = {s.role for s in wf.steps if s.at_state == x["from"] and s.role}
                    via = True
                    ok = gid in roles if roles else bool(wf.record) and has(self.scheme_lists(self.class_of(wf.record))["move"])
                exits.append({**x, "can": ok, "via_work": via})
            flows.append({"id": wf.id, "title": wf.title, "start": has(self._groups_on(f"workflow:{wf.id}", "starter")),
                          "exits": exits})
        org = self.organization_lists()
        return {"types": types, "workflows": flows, "organization": {p: gid in org[p] for p in POWERS}}

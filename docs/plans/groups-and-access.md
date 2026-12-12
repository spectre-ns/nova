# Plan: groups, and access as lists of groups

Status: approved by the owner 2026-12-11 ("Sounds good. Implement this"). All five phases are built. Read `AGENTS.md` first.

Line numbers were read on main f949b18d. Find code by name if they have moved.

## Why

Each organization has its own groups of people, and its own idea of who may do what.

Today a module ships roles and grants (dms: `document-controller`, `document-author`). The overlay adds its own roles, and access is only read or write on an access class.

The owner's direction (2026-12-11):

> We should define roles in the overlay. Different orgs have different users groups with different permissions. We should define the basic actions on records (View, Edit, Delete, Move...) and workflows (Maybe different exits have different levels). These become lists of groups. Users are members of groups which is then checked.

This is role-based access control as in the NIST standard (ANSI/INCITS 359), checked against that and common practice before approval. Groups hold people. Each permission is an action on a kind of thing, and lists the groups that may take it.

The model also follows these:

- **Jira:** permission schemes, and workflow transitions that each name who may take them.
- **SharePoint and Salesforce:** reusable bundles of permissions (permission levels, permission sets).
- **NIST and quality systems:** separation of duties. Whoever wrote a revision can't approve it.
- **Zanzibar and OpenFGA:** relationship rules (keeper, authors, spaces) layered on top of the groups.

## Decided

| Question | Decision |
|---|---|
| Name on screen | **Groups** |
| Where groups are defined | In the overlay, which names the groups and their members. Groups can be changed in the web afterwards |
| Actions on a record type | **View, Create, Edit, Delete, Move**, each a list of groups |
| Actions on a workflow | **Start**, and **each exit** (an edge out of a state) may have its own list. An exit with no list of its own uses the type's Move list |
| Actions on the organization | **Policy owner, Member admin, Break glass**, each a list of groups |
| Reuse | Access classes become **access schemes**: a named set of the five type lists. A type names its scheme. A kind uses its parent's scheme unless it names its own |
| Who can be picked for a task | The members of the groups that may take the exits out of the task's state |
| Modules | Name no groups. A module may declare schemes (id, name, description) and leave their lists to the overlay, as it declares access classes today |
| Record-level rules | Stay as extra limits on top of the groups: keeper and authors (`edit_by`), `not_by`, `only_by`, signature lists, document-space privacy, restrictions and break glass, agents (web agents write drafts only, `people_only`) |
| Changing access | A change to a scheme's lists, a workflow's lists or the organization's lists is proposed, and signed by a second policy owner. Group membership is changed by a member admin. Raising someone into a privileged group still waits for a second policy owner, as roles do today |
| Review | A read-only access page, by person and by group: what each may do (ISO 27001, controls 5.15 and 5.18) |

## Settled while writing this plan

These are defaults chosen from the code inventory. Each is the closest fit to today's behaviour.

1. **Fields, step context and restrictions name schemes too.**
   - A field with its own `data_class` names a scheme instead (`scheme`), and only that scheme's View and Edit lists apply to the field.
   - A step's `context: ["record:<id>"]` and a restriction's classes name schemes the same way.
2. **Delete means moving a record into a `gone` state** (for example dms "Discard draft"). No record is ever erased, now or after this change.
3. **Escalation keeps its own group.** `escalate_to` and the organization's escalation group stay as they are, naming a group.
   - Escalating to the same people who already hold the task would reach no one new.
   - This corrects the recommendation "escalation goes to the same people", which the owner had accepted. The pick-list part of that recommendation stands.
4. **Membership is written on the member** (`members[].groups`), as `members[].roles` is today.
5. **`everyone`** (every person, never an agent) may appear in any type or workflow list, but not in the organization's lists. Nova warns when it appears in Edit or Delete.
6. **Workflow lists live in the overlay's `access` section**, keyed by workflow and edge id, not on the edge itself.
   - An overlay can't change a module's edges: extensions are additions only (`pack.py` ~590-622, `states.py` ~374-377).
   - Access is changed as a policy change, apart from the workflow's own text.
7. **A group keeps the id of the role it replaces.** Stored data that names role ids stays valid with no migration:
   - open items' `role`;
   - record fields with `people: true`;
   - `reach_roles` and `scope_roles`;
   - pending role requests, notices to `role:<id>`, and the history.
8. **The access page is `/settings/access`.** `/access` is already the privacy report of who looked at a file.

## Design

### JSON

In the overlay's `pack.json` (pinned in `pack_config` at install, then changed in the web):

```json
"groups": [
  {"id": "document-controller", "name": "Document controllers", "description": "…", "people_only": false}
],
"members": [{"id": "ethan", "groups": ["sbir-sme", "document-author"]}],
"access": {
  "schemes": {
    "documents": {"view": ["everyone"], "create": ["document-author"], "edit": ["document-author", "document-controller"],
                  "delete": ["document-controller"], "move": ["document-author", "document-controller"]}
  },
  "workflows": {
    "dms-document": {"start": ["document-author"],
                     "exits": {"approve": ["document-controller"], "return": ["document-controller"]}}
  },
  "organization": {"policy_owner": ["director"], "member_admin": ["director"], "break_glass": []}
}
```

In a module or an overlay, a scheme is declared like an access class today: `"schemes": [{"id", "name", "description", "restricted"?}]`.

A type names its scheme with `"scheme": "documents"`:
- it is inherited by kinds and may be changed by a kind;
- it is not in `FIXED_KEYS`;
- a field may also name one.

**Keys not reused.** `access` on a type is already the scope key, and `start` is the start edge in the states form. The overlay's `access` section is a pack key, so it doesn't clash.

### Tuples (nova/authz.py)

```
type group      relations: define member: [member]
type scheme     relations: define viewer, creator, editor, deleter, mover: [member, group#member]
                           viewer is also implied by creator, editor, deleter and mover
type workflow   relations: define starter: [member, group#member]
type exit       relations: define taker: [member, group#member]          (object: exit:<workflow>/<edge>)
type organization: policy_owner, member_admin, break_glass accept group#member (and keep `or owner`)
```

- Both authorizers change:
  - `LocalAuthorizer`;
  - `OpenFGAAuthorizer`, with `model_json`, and `nova openfga init` copies the new tuples.
- Every refusal stays ahead of the tuple writes, because OpenFGA doesn't roll back.

### Reading the old keys as the new ones (phase 1 to 4)

Nothing that ships today changes in phase 1. Every old key is read as the new one (phase 5 ended this: the old keys are refused at load, with a message naming the key to say instead; the tuple rename at hub start stays, so an older database opens):

- **A role** becomes a group with the same id. `role:<id>#assignee` tuples are written again as `group:<id>#member` at hub start, like the `practice` to `organization` rename (`rename_object_type`, hub.py ~383). The rename helper gains the relation.
- **`members[].roles`** is read as `members[].groups`.
- **A data class** becomes a scheme with the same id:
  - View = its readers plus its writers;
  - Create, Edit, Move and Delete = its writers.
  - A type's `data_class` is read as `scheme`. `data_class:<id>` tuples are written again as `scheme:<id>` with the relations above.
- **Grant flags** (`policy_owner`, `member_admin`, `break_glass`) become the organization's lists. `grants.everyone.read` becomes `everyone` in View.
- **`starters`** become the workflow's Start list.
- **An exit with no list** is taken by its state's work `role`, as today. Once a type has a scheme Move list, an exit with no list uses it.

### One checker

`Hub.allowed(member, action, target)`, with these targets:
- `("type", rtype)`: view, create, edit, delete, move;
- `("workflow", wid)`: start;
- `("exit", wid, edge)`;
- `("org",)`: policy_owner, member_admin, break_glass.

- `may_read`, `may_write`, `may_create` and `require_writer` stay as thin wrappers over it.
- The direct `data_class:` strings in 18 files go through the wrappers.
- The pick list (`assignable`, `_holders`) and the engine's refusals (`_refusals`, "it needs the …") read the exit takers.
- `check_workflow` and pack load warn about any action nobody may take.

## Phases

One PR per phase. Check in with the owner after each. CI on the PR is the test gate.

### Phase 1: the engine (core only, no behaviour change)
- Groups, schemes, exits and the organization's lists in tuples, read from both the old and the new keys.
- `Hub.allowed`, with the old functions as wrappers.
- The tuple rename at hub start.
- The new keys in `nova/schema.py`, `nova/pack.py`, `nova/schema_export.py` and `docs/schema`.
- The nobody-may warning.
- Contract 1.44.

**Tests:**
- every existing test passes unchanged, apart from those that read the tuple model itself;
- new tests for each new key, each list, the rename, `everyone`, and the warning;
- a test that every member's effective access on the test organization is the same before and after the rename.

### Phase 2: the web
- A core `Group` record type (in `nova/base/`), one record per group, with its history and comments. Membership stays in tuples and is shown on the record.
- An Access tab on each record type's page (its scheme's five lists), and on each workflow's page (Start and each exit). Changes are proposed and approved.
- Groups on the people page, replacing roles.
- The access page at `/settings/access`, by person and by group.

### Phase 3: dms names no groups
- dms ships its types with `scheme`, its workflows with no `role`, `starters`, `escalate_to` or `reassign_by` group ids, and no `roles` or `grants`.
- Its demo and tests get their groups from a test overlay.
- The `role` param of `dms.write-table` and `dms.read-table-choices` becomes `group`.

### Phase 4: the openteams overlay and the test organizations move
- `overlays/openteams` and `tests/packs/*` move to `groups`, `members[].groups` and `access`.
- A test checks that every person's and agent's effective access is unchanged.

### Phase 5: removals and docs
- Remove module `roles` and `grants`, `data_classes`, `data_class` and the step `role`.
- Remove the Settings role and access-class proposals (`nova/policy.py`), and `Hub._pack_policy_upgrade`'s role and access-class part.
- Docs: `docs/workflows.md`, `docs/customizing.md`, `docs/overlays.md`, README, the `AGENTS.md` "Where the rules live" table, and both skills (`add-overlay`, `add-module`).

## Risks

- **Many call sites:** about 110 `may_read` callers, 138 `role:` sites and 66 `.can(` sites. The wrappers keep phase 1 small; the memoising per request stays.
- **A kind may now change its scheme**, so a change of kind can change a record's audience. A kind change already needs `change_kind_by`. The check must use the new kind's scheme.
- **Privilege approval** (held-back roles) is computed from grants today. It must be computed from the lists, or adding someone to a group would skip the second policy owner.
- **Agents in groups:** `people_only` moves to the group. The internet-only and drafts-only agent rules stay where they are.
- **The reach audit** (`tests/test_reach_audit.py`) lists read paths. Moving them updates its allow-list.

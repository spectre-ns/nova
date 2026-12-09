# Plan: Nova as a Tapas app

Status: planned 2026-12-09, as requested. It replaces "Nova on Nebari, beside Tapas" (2026-12-08, `docs/plans/nova-on-nebari.md`
until 033e15e1). Phases 1, 2, 6, 6B and 7 come from that plan almost unchanged; Phases 3, 4, 5, 8 and 9 are written for
Tapas. Phase 10 (Nova's agents in Hermes) was added later the same day. Not started. Check in after each phase. Written for whoever implements it: read `AGENTS.md` first.

Line numbers are from:
- Nova main `033e15e1` (no code has changed since `4304da01`);
- Tapas main `00de5b8b` (github.com/nebari-dev/tapas, formerly Javo; its Go module is still `javo`).

If the lines have moved, find the code by name. Tapas docs are under `site/src/content/docs/` in its repo.

## Context

**The goal:** Nova running as a Tapas app, and the SBIR workflow rebuilt there on real data from every source it can
reach: SBIR.gov, the web, Google Drive, GitHub and the wiki. This replaces the demo's invented topics and pages.

**How we got here.**
- 2026-12-08: the first plan made Nova a Tapas app (f0e70fad). It was dropped the same day for a Nebari pack of its own,
  because a shared Tapas app runs as one person.
- 2026-12-09: Nova is requested as a Tapas app. This plan comes back to Tapas, keeping what was decided in between:
  Tapas is the only chat, modules become standard packages installed from the web UI, Drive is live, and the SBIR
  agents are split.

**What a Tapas app is, and what Nova does about each part**

| Tapas | What it means for Nova | Answer |
|---|---|---|
| An app runs as its owner, with the owner's secrets, home and group folders (`internal/controller/workspace/plan.go:216`) | whoever owns the app holds Nova's keys | a dedicated Tapas account owns Nova, never a person (Phase 4D) |
| A shared app reads its owner's folders read-only; `/tmp` and `~/.cache` stay writable (`using/sharing.md:39`) | no disk to keep things on | Nova keeps nothing on disk; Mongo is outside the app (Phases 3B, 4A) |
| The app learns the viewer from `X-Tapas-*` headers, not a token; the email may be unverified (`using/apps.mdx:85-99`) | sign-in by header | the Tapas name is the key; email never admits anyone alone (Phase 3A) |
| Only Tapas's gateway reaches an app's pod (`internal/controller/namespace/reconciler.go:355`) | the headers can be trusted | checked on the test bed (Phase 8) |
| Shared apps get no model proxy and can't call Tapas connectors (`internal/gateway/apps/apiaccess.go:138`, `internal/connectors/caller.go:65`) | Nova brings its own keys | Anthropic, Google and GitHub keys in the owner account's Tapas secrets |
| In path mode a shared app opens only for its owner, or shares one origin with every app (`admin/app-addresses.md`) | Nova needs its own origin | Tapas in subdomain mode (Phase 4B) |
| Apps reach the internet, but inside the cluster only DNS, the gateway and the namespaces in `networkPolicy.egress.allowNamespaces` (`admin/configuration.md:48`) | Mongo and SearXNG need a way in | they live in `nova-data`, which is listed; their own policies admit only Nova (Phase 4A) |
| An app is one pod | no second replica | one pod runs the pages and the agents (`nova serve --agents`); each agent run is a Hermes process in that pod (Phase 10) |
| An app has no public route | no portal, no webhooks | not in the first cut, as before |

**Owner decisions**

- **Nova is a Tapas app** (2026-12-09). Its own server and pages run from an admin template with a pinned image, owned
  by a dedicated Tapas account and shared with the organization's group. **Tapas's source is not changed.**
- **Nova keeps its own web UI** (2026-12-09). Opening the Nova app in Tapas opens Nova's pages: records, approvals,
  signatures and module review. Nova's pages are generated from module definitions, and a second front end would
  rebuild that renderer.
- **Tapas is the chat** (2026-12-08). There aren't two chat applications. People talk to Nova from Tapas's chat (pi)
  and agents, through Nova's MCP servers added to Tapas as a connector. Nova's own chat is removed once that works.
  Agents doing workflow work stay in Nova: they are members working on records, not a chat.
- **Standard packages.** Modules, connectors and overlays become standard Python packages (wheels) with one manifest
  header, and the image is built from a lock file.
- **Install from the web UI.**
  - The Modules page lists what the catalogs (package indexes) offer.
  - Any person may ask there for a module, or for a new catalog, and an approval puts it into force.
  - Today's two-person rule for code stays: one policy owner reviews, another puts it into force. A policy owner's
    own request counts as the review, so one approval is then enough.
- **MongoDB stays**, outside the app, on the cluster's persistent disks and never on Longhorn. Backups are our own.
- **Google Drive.** Agents working on a workflow step get files people link, plus a live search, with no index. The
  Google client is internal to the Workspace. Drive search in chat is dropped: Tapas has its own Drive connector.
- **People.** An admin adds people in Nova; nobody else gets in. In Tapas a person's first visit becomes a request the
  admin admits (Phase 3A).
- **Web search.** Nova hosts its own SearXNG. Nova's `web_search` already speaks to it.
- **SBIR agents are split.** A **scout** searches the web with only the public topic text. The **analyst** reads Drive,
  the wiki and GitHub, searches only inside the Workspace's Drive, and may only open web addresses. Words from private
  documents never go into a web search.
- **Real OpenTeams values live in the running Nova only** (its database), never in this public repo. The
  `overlays/openteams` example keeps its demo values.
- **Local first:** Tapas on kind, in subdomain mode. Then the real Tapas.
- **Agents run in Hermes and learn on record** (2026-12-09). Nova's workflow agents run in Hermes Agent, for its
  reasoning loop and memory. What they learn takes effect with no approval first, but it is kept in Nova as versioned
  records that a policy owner can undo, and an organization may require approval first for chosen agents (Phase 10).
  An agent that reads outside words never learns, and no setting changes that. What an agent writes for itself is
  called its instructions. Hermes ships in Nova's image in an environment of its own.

## Target shape

```
browser ── Tapas gateway (Keycloak sign-in, TLS) ── https://<owner>-nova.<apps domain>/
              │  X-Tapas-Id, -User, -Email, -Name, -Groups   (forged ones stripped)
              ▼
  Tapas app namespace (made by Tapas; ingress from Tapas's gateway only)
    Nova app: one pod from the admin template `nova`, owned by the account nova-service, keeps nothing on disk
       │  ├─► namespace nova-data: MongoDB (StatefulSet, cluster disks), SearXNG ──► public search engines
       │  └─► Google Drive API, GitHub's MCP server, Anthropic, catalog indexes, Keycloak's keys
       ▲
  Tapas chat (pi) and agents ── Tapas /mcp ── connector "nova": the person's Keycloak token, internal host ──┘

  namespace nova-data: backup CronJob (nova backup) ──► bucket the admin names
```

| Shared service | Used for | How |
|---|---|---|
| Tapas gateway | sign-in, TLS, the address, who is viewing | subdomain mode; `X-Tapas-*` headers |
| Tapas template and app | what runs, its secrets, who may open it | admin template `nova`; one app owned by `nova-service`, shared with the organization's group |
| Tapas connectors | Tapas's chat and agents reach Nova | a custom MCP server on an internal host |
| Keycloak (Tapas's realm) | tokens for MCP calls | a client for Tapas's connector, with Nova's audience |
| Cluster persistent disks | Mongo's volume | the default StorageClass (gp3 EBS on AWS), never Longhorn |
| Anthropic | hosted agents (Opus) | key in a Tapas secret |
| SearXNG (ours) | web search for the scout agent | Nova's `searxng` search provider |

**Order.** These need nothing else first and run at once, each in its own worktree and branch: Phase 1 (packages),
Phase 3 (Nova as a Tapas app) and Phase 6 (Drive). The rest wait as follows:
- Phase 2 needs Phase 1.
- Phase 4 needs Phase 3.
- Phase 5 needs Phases 3 and 4.
- Phase 6B needs Phase 6, and the owner's choices listed in it.
- Phase 7 needs Phase 6.
- Phase 10 (agents in Hermes) starts with its spike at once. Its image step needs Phase 3D, and Phase 8's walk runs
  the agents on Hermes.

Check in as each phase finishes.

## Phase 1: standard packages (branch `packages`)

Today there are four formats of Nova's own:
- `module.json`, `connector.json`, the overlay's `pack.json` and `base.json`;
- each with its own fields and its own folder setting (`NOVA_MODULES` `pack.py:67`, `NOVA_OVERLAYS` `pack.py:62-64`,
  `NOVA_CONNECTORS` `connectors.py:40`);
- version styles that differ: a module counts up (wiki `"14"`), the core contract is `"1.19"` (`contract.py:26`), and
  the Python package still says `0.1.0`;
- dependencies that Nova checks itself (`requires`, `requires_core`, `contract.py:90-93`).

**A. One manifest header**
- Every module, connector, overlay and the base describe themselves with the same fields, with the same meaning:
  `id`, `name`, `summary`, `version`, `requires_core`, `requires` and `changes`.
- The overlay gains `id` and `version`, and its `requires` sits with the rest.
- One reader, `packmod.header(path)`, returns these fields for any kind.
- The fields as they are written today are still read.
- No definition's digest changes: the files keep their names and contents apart from the header.

**B. Each one is a wheel**
- `scripts/build-packages.py` builds one wheel per module, connector and overlay. The `pyproject.toml` is generated
  from the manifest header: version, summary and dependencies.
- No `pyproject.toml` is added to a module's folder, so the folder's digest (what a policy owner reviewed) stays as it
  is.
- The files go under `nova_modules/<id>/`, `nova_connectors/<id>/` or `nova_overlays/<id>/`, as package data.
- Entry points `nova.modules`, `nova.connectors` and `nova.overlays` map each id to its folder.
- Names:
  - the core is `nova-platform` (the import name and the `nova` command stay; `nova` on PyPI is OpenStack's);
  - the others are `nova-module-<id>`, `nova-connector-<id>` and `nova-overlay-<id>`.
- Install `nova-*` only from a catalog's index, never with PyPI as a fallback, so a same-named package elsewhere can't
  be picked up (dependency confusion).
- Dependencies:
  - `requires: ["dms", "inventory>=7"]` becomes `nova-module-dms` and `nova-module-inventory>=7`;
  - `requires_core: "1.18"` becomes `nova-platform>=1.18,<2`, the rule `contract.py` already applies.
- The core's package version is the contract version with a patch number: `1.19.0`, read from `nova/contract.py`.

**C. Nova finds installed packages**
- Search order: the entry points first, then the folder settings (kept for development), then the repo's own folders.
- `MODULES_DIR` becomes a list, as `CONNECTORS_DIRS` already is. Every caller of `MODULES_DIR` reads the list,
  including the Modules page (`records_pages.py:4318` reads one folder today).

**D. The image from a lock file**
- `pixi.toml` and `pixi.lock` pin Python and the core's libraries (pymongo, pypdf).
- The image build makes the wheels and installs them with `--no-deps --no-index` from that build, so nothing outside
  the lock is fetched.
- A Nebi workspace can hold this environment later, once Nebi is past alpha (Tapas `admin/nebi.md`).

**E. Skills and docs**
- `add-module` and `add-overlay` learn the header and the build.
- `docs/overlays.md` says how a client's overlay is built and served from the client's own repo.

## Phase 2: catalogs, and requests in the web UI (branch `catalog`, after Phase 1)

**A. Catalogs**
- A catalog is a standard Python package index:
  - the simple API in its JSON form (PEP 691), with a sha256 for every file;
  - each wheel's metadata served beside it (PEP 658), so listing never downloads a wheel.
- The deployment names the first catalogs in `NOVA_CATALOGS` (the app's environment).
- The packages built into the image count as one more catalog, "in the image".
- A catalog that needs a token (a client's private index) is set only in the deployment, with its Tapas secret.
  Requests in the UI add only public catalogs.
- `NOVA_CATALOGS_LOCKED=1` turns off requests for catalogs.
- Nova reads indexes through `outside.Service`, so every call is on the track.
- `scripts/build-catalog.py` writes the wheels and a static index into a folder. A plain web server serves it, so
  tests can use a temporary one.
- Where OpenTeams' own catalog is hosted is decided before anything is published. Publishing is the owner's call.

**B. Requests**
- **Asking for a module.** On the Modules page, any person (never an agent) may ask for a module, connector or
  overlay version that a catalog offers, or for a newer version of one already installed, giving a reason.
- **Download, without running anything.** Nova then:
  1. downloads the wheel;
  2. checks the index's sha256;
  3. unpacks it, refusing absolute paths, `..`, links, and anything over a size limit;
  4. stores the files in GridFS, keyed by their digest.

  Nothing runs. Required packages that aren't installed are fetched with it.
- **Following the request.** It shows on the module's page with who asked and why. Policy owners are told
  (`_tell_approvers`, as `approve_module_code` does at `hub.py:1712`). Only one request for a package can be open at a
  time.
- **Review and approval** use the existing flow, reading the stored files instead of a folder:
  - review: `approve_module_code` (`hub.py:1691`);
  - install: `install_module` (`hub.py:1985`), upgrade: `upgrade_module` (`hub.py:2373`), changes: `module_plan`
    (`hub.py:2253`);
  - connectors: `approve_connector_code` (`hub.py:1770`) and `upgrade_connector` (`hub.py:1842`);
  - the overlay: `upgrade_pack` (`hub.py:588`).
- **Who signs.**
  - A request from a policy owner carries their review, signed as `module.code_approved`.
  - One approval from another policy owner then puts it into force.
  - A request from anyone else needs a policy owner's review and another policy owner's approval, as today.
  - Nobody approves their own request.
- **Asking for a catalog.** Any person may ask for one, giving its address, who publishes it, and why. A policy owner
  who didn't ask approves it, and it is on the track.
- **Declining** a request needs a reason. The stored files of a declined or replaced request are deleted; the track
  keeps its digest.
- A command for operators: `nova module request <catalog> <id> [version]`. The existing commands install and upgrade
  from a stored request.

**C. The app runs the reviewed files**
- Installed packages are read from GridFS, not from the image. The app writes them to a cache folder under `/tmp`
  (which a shared Tapas app may write) and loads them with the existing digest check
  (`load_module(expect_digest=…)`, `pack.py:627`).
- `sync_modules` (`hub.py:1096`) already brings other processes along (the backup job, an operator's CLI) when the
  installed set changes.
- So a restarted app runs exactly the reviewed files, and the image never has to change for a module.

**D. Limits**
- A package from a catalog may use only the standard library and Nova.
- One that declares any other dependency is listed as "needs a newer Nova image" and can't be requested. It comes in
  through Phase 1's lock file instead.
- No publisher signatures yet. What protects Nova is the review of the exact files that will run, and a catalog's
  approval names whose index it is. Signatures (Sigstore) are a later step.

## Phase 3: Nova as a Tapas app (branch `tapas`, lanes in worktrees)

**A. Sign-in from Tapas's headers** (`nova/web/server.py`, `nova/hub.py`, `nova/db.py`, new
`nova/integrations/tapas.py`)
- `NOVA_AUTH=tapas` turns it on. Only the template sets it.
- **The headers.** `X-Tapas-Id` is the person's Tapas name (`alice-1a2b3c4d`): unique, never changes, and the key Nova
  stores. `X-Tapas-User`, `-Email`, `-Name` and `-Groups` are for display. Each value is percent-encoded UTF-8 and is
  decoded with `urllib.parse.unquote`. A request without `X-Tapas-Id` (nobody signed in) gets a 401.
- **Why the headers can be trusted, and how far.**
  - Tapas drops every `X-Tapas-*` header the browser or a template sends (`internal/gateway/proxy/viewer.go:22`).
  - Only Tapas's gateway reaches the app's pod. Tapas keeps a NetworkPolicy in every app namespace that admits only
    gateway pods (`internal/controller/namespace/reconciler.go:355`), so neither the owner's other apps nor other pods
    can call Nova with headers of their own. Phase 8 checks it.
  - Inside Nova's pod only Nova runs. The template takes no command and no repository from the owner (C, Phase 4C),
    and python blocks are refused without an OS boundary (C).
  - Whoever signs in as the app's owner can change its environment and secrets, so the owner is a dedicated account
    (Phase 4D).
  - A signature in Nova records the Tapas name and that the person signed in through Tapas. Nova can't check a token
    for it, because Tapas gives apps the viewer's name, not their token. Phase 9 asks Tapas for an opt-in.
- **Finding the member.**
  1. By `external_id`, the Tapas name.
  2. If there is none, the person sees "Ask an admin to add you", and Nova records an **access request** with the Tapas
     name, username, email, display name, groups and time. Only one is open per name. It shows on the Members page.
  3. An admin admits it, choosing the roles, or declines it. Either way it is on the track.
  - **Invites.** An admin may invite an email ahead, with roles. A visit with that email shows its request as
    "invited", with those roles filled in. It is never admitted on its own, because Tapas says the email may be
    unverified.
- **Storing the link:**
  - `external_id` in the members shape (`db.py:78`), with a unique partial index (`db.py:165`);
  - written by `_create_member` (`hub.py:3218`);
  - a new `access_requests` collection; admitting goes through `add_member` (`hub.py:3269`).
- **The first owner.**
  - `NOVA_TAPAS_OWNER` is the first owner's Tapas name (shown in their app addresses).
  - On a fresh install, the first visit with that name is created as owner by the installer actor, as
    `recover_policy_owner` does (`hub.py:3701-3731`).
  - The second policy owner is admitted the normal way.
- **The same person over MCP** (used in Phase 5). A Keycloak token names the person by `iss` and `sub`. Tapas names a
  person `<readable part>-<hex>`, where the hex is the start of sha256 of `iss`, a newline, and `sub` (8 characters,
  longer on a clash; Tapas `internal/naming/naming.go:24-42`, `internal/store/people.go:233`).
  - Nova computes that hash and looks for the one member whose Tapas name ends in a hex part that starts the hash.
  - On a match it stores the full hash on the member and finds them by it from then on.
  - No match, or more than one, is refused.
  - This relies on how Tapas forms names, which Tapas doesn't promise. If that changes, MCP calls are refused, never
    given to someone else. `docs/tapas.md` says so, and Phase 9 asks Tapas for a documented way.
- **Nova's own sign-in goes off.** Tapas mode turns off `/login`, `/setup`, dev sign-in and passphrases (routes at
  `server.py:193-197`), and `Unauthenticated` becomes a 401. Tapas groups are not used for roles: the app's sharing
  limits who reaches Nova.
- **Expired sessions.** What Tapas's gateway answers a page's fetch after the session ends is checked on the test bed.
  Nova's fetches reload the page when they get a 401 or a redirect to sign-in.
- **Public address.** `NOVA_PUBLIC_URL` is the app's address, used in links that leave the page: notices and OAuth
  metadata.

**B. Nothing kept on disk** (`nova/track.py`, `nova/hub.py`, `nova/cli.py`)
- So the app can be restarted (a sharing change restarts it) or moved, and one job backs up everything.
- **The secret.** `hub_secret` (`track.py:47-62`) doesn't write `.secret` in Tapas mode; `NOVA_SECRET` comes from a
  Tapas secret. `NOVA_STATE` stays set, to a path under `/tmp`, because `Hub(None)` opens a random database
  (`hub.py:275`).
- **The anchors.** An `AnchorStore` (with `append`, `lines`, `set_aside` and `exists`) sits behind `Track`
  (`track.py:109-333`), in two forms:
  - `FileAnchors`, as today;
  - `MongoAnchors`, in a **separate database** written by an **insert+find-only** Mongo user, so a cut track is still
    detected. There, `set_aside` inserts a marker instead of renaming.
- **The CLI** (`cli.py:148-165`, 197, 247, 506, 517-525, 633-670) goes through the store.
  - `nova backup` (`cli.py:621`) copies the anchors from it.
  - `init --force` never drops the anchors database.

**C. Python blocks without the OS sandbox** (`nova/sandbox.py`, `nova/backends.py`)
- Tapas runs apps under Pod Security `restricted`, so `unshare --user --net` may fail. Python blocks would then run
  unisolated, as the server's user, able to read its secrets through `/proc`.
- In Tapas mode, refuse python blocks with a clear message when `os_boundary()` (`sandbox.py:241-252`) finds no
  boundary.
- List which shipped modules use python blocks, and check in if any do.

**D. The image** (`Dockerfile`, `nova/cli.py`)
- **Any user id** (Tapas gives apps uids from 100000 to 199999, gid 100):
  - app files world-readable;
  - bytecode compiled at build time, with `PYTHONDONTWRITEBYTECODE=1`;
  - no `VOLUME`s and no `/state` or `/anchors` folders.
- `nova serve` reads `$PORT` (default 8200; `cli.py:1114`) and serves at `/`: subdomain mode gives the app its own host.
- The entrypoint runs `nova init --if-new` (the overlay from `NOVA_OVERLAY`, modules from `NOVA_INSTALL_MODULES`),
  then `nova serve --agents`.
- An unauthenticated `/healthz` for readiness, if none exists.
- Built from Phase 1's lock file once that's merged. Until then, from `pyproject.toml` as today.

## Phase 4: the Tapas install (branch `tapas-deploy`, after Phase 3)

Everything goes in `deploy/tapas/`. `deploy/helm/nova` stays for plain Kubernetes, and `nova-data` reuses its Mongo
templates.

**A. The data namespace `nova-data`** (a Helm chart, `deploy/tapas/nova-data`)
- **MongoDB** (from `templates/mongo.yaml` today):
  - mongo:7.0, a one-member replica set `rs0`, with a keyfile and a root user from a generated Secret.
  - Readiness by an unauthenticated `ping`. `rs.initiate` and the users are made by an authenticated setup Job
    (today's probe calls `rs.status()` without credentials, which fails once auth is on).
  - Users: `readWrite` on Nova's database; insert and find only on the anchors database; the `backup` role for the
    backup job.
- **Storage, not Longhorn.**
  - Why: Nebari's Longhorn keeps its replicas on the nodes' own disks, which are deleted with the node. A `nic deploy`
    that rolled the storage nodes lost every Longhorn volume on a real cluster (nebari-dev/nebari-infrastructure-core#572,
    open). Since 2026-11-03, Nebari no longer installs Longhorn on AWS by default and makes gp3 EBS the default class
    (#756).
  - What: `mongo.storageClass` (empty means the cluster's default). `docs/tapas.md` says to pick a class whose disks
    outlive the nodes: gp3 EBS on AWS, the cloud's own disks on GCP and Azure, the provider's CSI class
    (`hcloud-volumes`) where Longhorn is still the default.
  - A gp3 disk stays in one availability zone, so Mongo reschedules only inside it. One member is accepted for now.
- **SearXNG:** the `json` format on (`nova/internet.py` needs it), its limiter off, and a generated secret key.
- **Backups of our own.**
  - A CronJob runs `nova backup` (the database, its files and the anchors; Phase 3B) from Nova's pinned image into an
    `emptyDir`.
  - A second container, rclone pinned by digest, uploads the result to a bucket the admin names (S3 or S3-compatible,
    credentials in a Secret). A set number of backups is kept.
  - Restoring is `nova restore`, in `docs/tapas.md`. CSI volume snapshots may be added where the cluster has a snapshot
    class, but the dump is the backup.
- **NetworkPolicies.** Listing `nova-data` in Tapas's `allowNamespaces` lets **every** Tapas app send to it, so these
  policies are what keep other apps out:
  - Mongo and SearXNG accept only Nova's pod, matched by its namespace (`kubernetes.io/metadata.name`) and Tapas's label
    `javo.nebari.dev/app: <app id>`, and the backup job. The chart takes both from values that `nova tapas deploy`
    prints.
  - Mongo also needs its users' passwords, so another app of the owner account can't use it either.
  - Outbound: Mongo none; SearXNG to the internet; the backup job to Mongo and the bucket.

**B. Tapas's values** (`deploy/tapas/tapas-values.yaml`, an excerpt the Tapas admin merges)
- `config.urls.mode: subdomain`, with `uiHost` and `appsDomain` (a wildcard certificate for `*.<appsDomain>`).
- `networkPolicy.egress.allowNamespaces: [nova-data]`.
- `mcp.enabled`, `connectors.enabled`, `connectors.internalHosts` with Nova's Service (Phase 5), and connector policy
  rules that allow Nova's tools (Tapas `admin/connector-policy.md`).
- If Keycloak's public address resolves inside the cluster to a private one, Keycloak's namespace is listed too, so
  Nova can fetch its keys.

**C. The template** (`deploy/tapas/nova.template.json`, set by a template admin with `PUT /api/templates/nova`)
- kind `custom`, the image pinned by digest, port 8200, `readinessPath: /healthz`.
- `userCommand: None` and `fromRepo: None`: the owner can't change what runs.
- `appLogin: Disabled`, `maxSharing: Restricted` (Only people added), `defaultIdleStopMinutes: 0` (the agents work
  while nobody watches).
- A size with enough memory for the agents.
- `NOVA_AUTH=tapas` in its environment.

**D. The owner account**
- A dedicated Keycloak user, `nova-service`, that is no person. It signs in to Tapas once, so Tapas gives it a name.
  It owns only the Nova app and its secrets.
- Two people hold its credentials, with MFA. It isn't used day to day.
- What it can do: change the app's environment and secrets, stop or delete the app, and start other apps that read
  its secrets. What it can't do: reach Mongo from those apps (A), or cut the track unseen (the anchors, Phase 3B).
- Tapas's platform admins can start, stop and delete the app and read its logs, as for any app.

**E. `nova tapas deploy`** (`nova/tapas.py`), run with the owner account's Tapas API token
- Creates or updates the Tapas secrets (`POST /api/secrets`): `NOVA_SECRET`, the two Mongo addresses, and the
  Anthropic, Google and GitHub keys, read from files and never printed.
- Creates or updates the app (`POST /api/workspaces`): template `nova`, `apiAccess: None`, `idleStopMinutes: 0`, and the
  environment: `NOVA_TAPAS_OWNER`, `NOVA_PUBLIC_URL`, `NOVA_OVERLAY`, `NOVA_INSTALL_MODULES`, `NOVA_CATALOGS`,
  `NOVA_SEARCH_URL`, `NOVA_ALLOW_INTERNET=1`.
- Sets its sharing (`PUT …/sharing`): Only people added, the organization's group.
- Prints the app's address, its namespace and app id (for A), and its internal host (for Phase 5).
- Run again, it changes only what differs.

**F. Upgrades**
- A new image is a new pinned digest in the template, and the app restarts on it.
- It doesn't change what's in force. Its newer module versions show on the Modules page as "Upgrade to version N",
  through Phase 2's review.

**G. Docs:** `docs/tapas.md`: the data namespace, Tapas's values, the template, the owner account, deploy, the
storage class, backups and restore, upgrades.

**H. Local test bed**
- kind with Tapas from its Helm chart (or its `deploy/compose`, which runs k3s), Keycloak, and a local registry.
- Subdomain mode, on a wildcard name that resolves to the machine.
- Host ports away from 8080, 9980 and 11434 (`AGENTS.md`).
- Nothing pushed to nebari-dev, and no image published to ghcr.io without asking.

## Phase 5: Tapas as Nova's chat, through MCP; Nova's chat removed (branch `mcp-chat`, after Phases 3 and 4)

**A. Nova as an OAuth-protected MCP server** (`nova/web/mcp_pages.py`, `nova/mcp.py`, new `nova/integrations/oidc.py`)
- **Metadata.** `/.well-known/oauth-protected-resource` (RFC 9728) names Nova's MCP address as the resource and the
  realm's issuer as its authorization server. The core may serve `/.well-known/`; only definitions are kept off it
  (`pack.py:482`).
- **Keycloak tokens on `/mcp/<server>`.** Today only `Bearer nova_…` is accepted (`mcp_pages.py:56-60`). Nova also
  accepts Keycloak access tokens:
  - the RS256 signature, against the realm's keys (JWKS, cached and fetched again when an unknown key id arrives),
    verified with Python's `pow()` and no new dependency (`AGENTS.md`);
  - `iss` (`NOVA_OIDC_ISSUER`), `exp`, and an `aud` that names Nova (`NOVA_MCP_AUDIENCE`);
  - the member found by Phase 3A's hash.

  The RSA parts (a DER key reader, `pow()`) live in `nova/integrations/rsa.py`, written by whichever of this phase
  and Phase 6 comes first.
- **`/mcp` takes only the token.** Tapas's connector calls Nova's Service directly, with no `X-Tapas-*` headers; Nova
  ignores those headers on `/mcp`.
- **Tapas's OAuth client.**
  - Tapas finds the authorization server from this metadata.
  - A Keycloak admin makes a confidential client for Tapas's connector. Its redirect address is
    `https://<tapas host>/settings/connections/callback/<short name>`, and an audience mapper adds Nova's audience.
    The admin pastes its id and secret into Tapas (Tapas `admin/connectors.md:32-33`).
  - `docs/tapas.md` gives the steps.
- **`/mcp/all`.** One server with every server's tools, each named with its server, because a Tapas connector is one
  address.
- **Registering in Tapas.**
  - A Tapas admin adds Nova as a custom MCP server at `http://<service>.<namespace>.svc:8200/mcp/all`, with that host
    in `connectors.internalHosts` (Tapas `admin/connectors.md:41-51`).
  - Tapas's gateway makes the call, and the app namespace's policy admits it.
  - Each tool is set to read, write or off. Tapas asks the person before each write, and sends the person's token with
    each call.
  - Each person connects their account once, in **Settings, Connected accounts**.

**B. A model reading for the person**
- A token issued to a listed model client (`NOVA_MODEL_CLIENTS`: Tapas's connector client) means a model is reading
  and writing for that person.
- **`people_only` data classes** (core). A data class may say it is read by people only. Such a class is never
  returned to a model client or to an agent.
  - This replaces the workaround of never granting such classes to agents. That workaround fails once a model calls as
    the person: the github connector's pull-request titles, and the SBIR topic text written by strangers, would reach
    Tapas's model, which may hold Gmail or Slack write tools.
  - The github connector and the openteams overlay mark their classes this way.
- **Writes are marked.** Records a model client writes are marked as an agent's words (`keep.mark_kept`, with
  `outside: true`). Agents that read them later get them framed as content to read, not instructions.
- **No move into force.** A move that puts a record into force isn't offered, as for agents (`nova/mcp.py`, header).
- **Limiting by class.** An organization may limit which data classes model clients may read (`mcp.model_classes`),
  for example where data must stay in one country. OpenTeams sets none.

**C. Chat features that become tools**
- **Keeping a page.** A tool makes a draft record of a type that has `[keep]` (a wiki page). The person publishes it in
  Nova.
- **Setup changes.** Propose tools on the organization's server wrap the existing proposals (`propose_workflow`
  `hub.py:8679`, `propose_agent_profile` `:4200`, …). Another policy owner approves in Nova, as now.
- **Reading sources.** `sources_search` and `sources_read` become core tools over the sources the person may read
  (today they are a chat extension for document agents, `sources.py:684-711`).

**D. Remove Nova's chat** (the last step, once Tapas works against Nova on the test bed)
- **Removed:**
  - `nova/chat.py`, `nova/chat_attach.py`, `nova/config_chat.py`, `nova/web/chat_pages.py` and
    `nova/web/config_chat_pages.py`;
  - chat's parts of `server.py`, `assets.py` (`NovaChat`), `live_pages.py` and `record_work.py`;
  - the chat path of `nova/keep.py` (`mark_kept` and `framed_for` stay);
  - document agents and custom agents (`is_document_agent` `hub.py:3017`, `propose_custom_agent` `:4407`,
    `approve_custom_agent` `:4465`, the chat extension in `sources.py`);
  - the per-chat thinking choice (`max_thinking`). A profile's `thinking` still drives automation.
- **The record stays.** Chats were never deleted, so the `chats`, `chat_messages` and `config_drafts` collections
  (`db.py:131-136`) stay in the database with what they hold, and `nova backup` keeps them. Nothing shows them.
- **What stays:**
  - workflow agents, including the research loop's `settle` (`engine.py` uses it);
  - the project-management research-page workflow.
- The demo's chat planner (a custom agent in the demo database) goes. Planning stays in that workflow.
- `AGENTS.md`, the docs and the skills lose their chat sections.

## Phase 6: Google Drive, linked files and live search for agents (branch `drive`)

**Shared parts**
- **Credential.** A Google service account with domain-wide delegation, scope `drive.readonly` only. Its key is in a
  Tapas secret of the owner account. A Workspace super admin grants the delegation once. Every call impersonates a
  member, so Google applies that person's own access.
- **Signing.** The service-account assertion (RS256) is signed with no new dependency: a PKCS#1 v1.5 signer on
  Python's `pow()`, with the DER key reader in `nova/integrations/rsa.py` (shared with Phase 5's verifier), in
  `nova/integrations/google.py`. It is tested against `openssl dgst -sign`. Access tokens are cached in memory per
  person until they expire. Nothing is stored.
- **`outside.Service`** (`nova/outside.py:115`) gains a bearer token per call, form-encoded POST, and a bytes mode with
  a size cap. Calls are still recorded through `hub.outside` (`hub.py:1160`).
- **Reading a file** (`google.drive_text`):
  - **Google files are exported:**
    - Docs as Markdown (`text/markdown`), which keeps the headings `passages` splits on;
    - Sheets as `.ods` and Slides as `.odp`, read with `filetext`'s OpenDocument reader, which reads every tab and
      slide. Not CSV: Google's CSV export gives only a sheet's first tab.
  - **PDFs** are read through pypdf.
  - **Excel and PowerPoint files** uploaded to Drive aren't Google files, so they can't be exported. They are
    downloaded and read by two new readers in `nova/filetext.py`, for `.xlsx` and `.pptx`. They are built like the
    `.docx` one: zip and XML, standard library.
  - Agents see cell values and slide text, not formulas or charts;
  - other binaries refused in words;
  - a size cap per file;
  - exported text cached in process memory by file id and modified time (a few minutes, with a size cap), never
    written to Mongo.

**Linked Drive files** (what the SBIR analyst uses)
- **The field.** A core field type, `drive_file` (one or many), usable on any record type and in a pack's editable
  settings.
- **Linking.** A person pastes Drive links (`docs.google.com/<kind>/d/<id>`, `drive.google.com/file/d/<id>`,
  `open?id=<id>`). Nova reads the file's metadata **as that person** and refuses a file they can't open.
- **What is kept:** per file, the id, name, type, Drive link, who linked it and when. No file content is kept.
- **Whose access.** A linked file is read **as the person who linked it**: linking a file vouches for its words
  reaching the agent and the people who read its drafts. The link and who made it are on the track.
- **Losing access.** If the linker can no longer open the file (they left, or access was removed), the agent is told
  the file couldn't be read, and the page shows "link it again".
- **Read fresh each run.** Files are read live each time an agent's material is gathered, so an edit in Drive shows at
  the next run. What the agent read is recorded with each file's modified time.
- **The person's Workspace email.** Impersonation needs the member's Workspace email. In Tapas mode it comes from the
  member's record (set when they're admitted), not from the header, which may be unverified.

**Live search** (agents working on a workflow step)
- **A `drive:` source.** A live source kind in `nova/sources.py` (`KINDS` :41, `parse_source` :183, `describe` :566),
  written `drive:all` or `drive:<shared drive id>`.
  1. **Retrieve.** `files.list` as the person, with `fullText contains` clauses built from the query's terms (`tokens`
     :92): all terms first, any term if there are too few hits. `corpora=allDrives`, trashed files left out. The top 8
     files are read with `drive_text`, within a time budget per search.
  2. **Rank.** Split them with `passages` (:130) and score those passages with the same BM25 as `_rank` (:484), in
     memory. Merge with the indexed record hits in `search` (:522), and return the best, each citing the file's name
     and Drive link.
  3. **Read.** `sources_read` on a Drive hit reads that part of the file live, again as the person.
- **Sources on a workflow step** (generic core). A step may name sources (`"sources": ["drive:all"]`). An agent doing
  that step gets `sources_search` and `sources_read` over them, beside the step's `internet` tools
  (`web_access.step_tools` :990).
- **Whose access.** The person the item is for, as `readable` does for records (:307). A member with no Workspace email
  gets no Drive results.
- **Errors.** A Drive error reaches the agent as a plain note, not a failure.

## Phase 6B: drafts in Drive, approved in Nova (proposed; after Phase 6, once the owner has chosen below)

People write in Google Docs, Sheets and Slides. The review, the signature and the released copy are in Nova. Nova
still only reads Drive: `drive.readonly` is enough, because an export counts as a read.

**A. Controlled documents (dms)**
- **The link.** A Document gains a `drive_file` link: its working draft. For drafts, Google's editor takes Collabora's
  place (Collabora is not in the first cut).
- **Send for review** (`dms-document`'s `send` edge) exports the file as the person sending it:
  - a PDF, which is what the reviewer reads and signs;
  - the file itself, kept with the revision so a spreadsheet's formulas are under control too: `.odt`, `.ods` or
    `.odp` for a Google file, an uploaded Office file as it is.

  Drive's `version` number and the modified time are recorded.
- **What was reviewed is what gets released** (the Document type's `locked`). An edit in Drive after sending doesn't
  reach that revision.
- **Returned with a reason:** the keeper edits in Drive and sends it again. The next revision uses the same link.
- **No other change.** Read-and-sign, periodic review and superseding use the files in Nova, as now.
- **No lock in Drive.** Nova can't lock or stamp the Google file: that needs write access to Drive, which is left out.
  The document's page says the Drive file is only the working draft.
- **Wide sheets** split across PDF pages. `docs/` tells people to set print areas in Sheets.

**B. Review for wiki pages**
- **Today** a draft is published by its keeper or a wiki owner, with no review (the `WikiPage.json` lifecycle).
- **A space may require review.** It's a space setting, off by default. A draft in such a space goes draft → in review
  → published:
  - Send for review;
  - then Approve, signed by a wiki owner who didn't write it, or Return with the reason.

  It's written as states and edges, like every workflow.
- **From a Google Doc.** A wiki draft may link one. Send for review imports it as Markdown into the page's body and
  locks it. The published page is its own text, so links, search and agents work on it; it isn't a PDF.
- **Sheets and decks** don't become wiki pages. A page links them, and controlled ones go from Drive straight to dms
  (A).
- **To check on a real Doc:** how images, comments and complex tables come through the Markdown export.

**C. Templates (in dms; wiki-sop uses them)**
- **A document template** is a dms record, one per kind (SOP, policy, form). It is itself reviewed and approved like a
  controlled document. It names:
  - the header block: number, title, revision, effective date, keeper, approver;
  - the required sections (Purpose, Scope, Responsibilities, Procedure, References, …);
  - the footer's words, and a logo (PNG or JPEG).
- **A controlled document from a wiki page** (`wiki-sop-file`; today a plain `pdf.render` with a title and footer,
  `modules/wiki-sop/pack.py:34`):
  1. The person picks a template.
  2. Nova names any required section the page lacks.
  3. The PDF is laid out by the template and marked "Draft, not in force".
- **At approval** (`dms-document`'s `publish`), the PDF is made again with the revision, effective date, approver and a
  revision history filled in. Nova first checks that the text's digest matches what was reviewed.
- **A new wiki page from a template** starts with the template's required sections. A Google Doc sent for review goes
  through the same template.
- **Sheets and decks.** Nova's PDF writer can't lay them out. The template gives them a cover page (header block,
  approvals, revision history) and a line on every page ("SOP-014 rev 3, controlled copy, page n of m"), over Google's
  own PDF.
  - Merging and stamping need pypdf to write. `AGENTS.md` keeps pypdf to reading, in `filetext.py`, and that rule
    changes only on the owner's word.
  - Without the change, the cover page is filed as a second PDF beside Google's.
- **Limits of `nova/pdf.py`:**
  - only the base PDF fonts, in WinAnsi: no brand fonts, and characters outside Western European languages become `?`;
  - matching a Word or Google template exactly needs an office engine (LibreOffice or Collabora) in the image.

**Open choices** (recommendation first)
1. Wiki review set per space and off by default, or required on every page.
2. Wiki pages approved by a wiki owner other than the writer, or by a separate reviewer role.
3. A template sets both the layout and the required sections, or only one of them.
4. The built-in layout with a logo, or exact Word or Google templates (LibreOffice in the image).
5. Templates reviewed and approved like controlled documents, or kept as plain settings.
6. pypdf allowed to write (merge and stamp) in `nova/pdf.py`, or cover pages filed beside.
7. Which spreadsheets and decks need control: forms, checklists, training decks.

## Phase 7: the SBIR workflow on real data (`overlays/openteams`, generic core where needed; after Phase 6)

**Today.** The SBIR work runs on the demo's `stand_in` topics and invented company pages:
- where it lives: `overlays/openteams`, with batch, proposal and monthly workflows, and `scripts/sbir_*.py`;
- one `sbir-analyst`, limited to `fetch`;
- the batch walks `pending` → (`read`, or `loaded` from `to-load`) → `drafting` (the analyst drafts the month's
  review) → `to-keep` → `under-review` → `closed`.

In Tapas it runs on real data:

| Source | What it gives | Read by | How |
|---|---|---|---|
| SBIR.gov public API | the month's real topics | the collect tick | existing `sbir_source.connect` / `sbir_collect`, `stand_in: false` |
| SBIR.gov awards API | past awards on like topics (who won, how much) | scout | the same public client, a new read |
| Agency exports | topics the API lacks | the lead attaches | existing `from_export` path |
| The web (SearXNG) | agency pages, dates, public context | **scout** | `web_search` + `web_fetch` |
| Google Drive | capability statement, past proposals, CVs, past performance | **analyst** | files people link, read whole by the provider; and a Drive search during its step (Phase 6) |
| GitHub | the company's repositories as evidence of past work | **analyst** | GitHub's MCP server, read tools only |
| Nova wiki | the kept company pages | **analyst** | existing `company_pages` provider |

**A. The scout** (a new agent member, `sbir-scout`; a web agent with `[internet.only]` search and fetch)
- **New state `scouting`.** The `read` and `loaded` edges go to it instead of `drafting`. The scout works there, and a
  `scouted` edge goes on to `drafting`. It is built as states and edges, like the rest of the batch workflow.
- **What it sees.** A new provider (`provider:openteams-sbir-scout`, in `sbir_providers.py`) shows it only the kept
  topics' public text, framed as untrusted outside words. It never sees company pages, Drive, GitHub or the month's
  review.
- **What it writes.** One draft note per kept topic: agency links, dates, past awards and related public work.
  - The analyst's provider shows the notes, framed as outside words.
  - The lead sees them beside the review at `to-keep`.
- **Roles and grants** mirror the analyst's: no grant on batch or proposal records.

**B. The analyst** (`sbir-analyst`: keeps `fetch`, never searches the web)
- **Drive files people link**, in two places:
  - `sbir.drive_files` in the editable settings: the organization's standing material (capability statement, CVs, past
    performance), set by a policy owner and given to every review and application;
  - a new `drive_files` field on `SbirProposal`: files for that one application (a past proposal to build on, a letter
    of support), added by the proposal's lead, SME or manager.
- **How it reads them.**
  - The batch provider shows the settings' files; the topic provider shows the settings' files and the proposal's own.
  - Each file is read whole through `drive_text`, as the person who linked it, framed as the company's own material
    with its name and Drive link, beside the wiki's company pages (`sbir_providers.py`; `PAGE_CAP` :12 covers pages).
  - Drive files get their own caps: about 40,000 characters a file and 150,000 in all.
  - A file that was cut short or couldn't be read is named in words, so the agent knows what it didn't see.
- **Drive search as well.**
  - The analyst's drafting steps (the batch review and the application) name `"sources": ["drive:all"]`, so it can
    search Drive for what nobody linked.
  - It searches as the person the item is for: the lead for the month's review, the proposal's assignee for an
    application.
  - The search goes to Google inside the Workspace, never to a web search engine.
  - Its instructions: start from the linked files, then search for the gaps.
  - Every Drive file a draft draws on is cited with its link.
- **GitHub through MCP.**
  - Why not the github connector: it follows pull requests and builds on project management, which this organization
    doesn't run.
  - Instead, an `[internet.mcp]` entry for GitHub's MCP server (HTTP transport), listing only `sbir-analyst` and only
    read tools (repository details, file contents, commits; no search tools).
  - Its `auth_env` names a read-only token held in a Tapas secret.
  - `[internet.only]` gives the analyst `fetch` and `mcp:github`, and its drafting steps list both in `internet`
    (`step_tools` gives a step only what it names).
  - The repositories that count as evidence are named in the `sbir` settings (`repos`).
- Its review and application drafts cite Drive files, repositories and wiki pages.

**C. Real values in the running Nova only**
- **Editable pack settings** (generic core).
  - A pack may mark parts of its organization table as editable by policy owners. Each part is checked by a script the
    pack names, and tracked with its old value, as `set_organization` is (`hub.py:2760`, `ORGANIZATION_EDITABLE`).
  - `openteams` marks `sbir`, checked by `sbir_config`.
  - On the settings page, the owner sets `stand_in: false` and the real agencies, programs, keywords, lead, space,
    company pages, Drive files and repos.
- **Demo-only people** (generic core).
  - Installing a pack makes all its members today (`hub.py:1596`), so the overlay's seven invented people would join a
    real install, Sophie as owner.
  - Members gain `"demo": true`, and those are made only with `--demo`. `openteams` marks its people that way and
    keeps its two agents (three, with the scout).
  - On a real install, an agent whose sponsor is a demo person is sponsored by the first owner (`NOVA_TAPAS_OWNER`).
    The admin admits the real people and gives them the `sbir-*` roles.
- **Install.** In Tapas the overlay is installed without `--demo`. The demo install is unchanged.
- **Real company material.**
  - The key Drive files are linked in `sbir.drive_files`.
  - Wiki company pages are written in the running Nova where a kept summary helps, and named in
    `sbir.company_pages`.
  - SBIR applications stay private in Nova.
- **Models.** Agents run on Anthropic Opus, with the key in a Tapas secret.

## Phase 8: verify on the local Tapas, merge, then the real Tapas

**On kind with Tapas in subdomain mode**
- Install: the `nova-data` chart with Helm, the template set, `nova tapas deploy` run; the app opens at its address.
- Sign-in:
  - the first owner's visit makes them owner;
  - another person's visit becomes an access request, and an admin admits them;
  - an invited email fills in the request and doesn't admit it;
  - someone the app isn't shared with never reaches Nova (Tapas refuses);
  - an `X-Tapas-Id` sent by the browser is dropped, and the real one is used.
- Network:
  - a pod in another namespace, and another app of the owner account, can't reach Nova's pod;
  - another Tapas app can't reach Mongo or SearXNG, even with Mongo's address;
  - the backup job reaches Mongo.
- The app restarted (a sharing change, a new image), and nothing lost.
- Forms, live updates, and an expired Tapas session in an open page.
- Catalogs and requests:
  - a module requested from a local catalog, reviewed and approved, then running after a restart;
  - a request for a catalog approved;
  - a wheel with a bad hash refused.
- A backup taken, then restored into a scratch database.
- Tapas's chat against Nova's MCP:
  - a person's MCP calls land on the same member as their visits;
  - two people each see their own records;
  - a `people_only` class is withheld;
  - a write is asked about in Tapas, then marked in Nova;
  - a page is kept as a draft.
- A workflow walked with agents on Anthropic.
- Drive: files linked and read, and a step's Drive search, against the fake Google server and then the real Workspace
  once delegation is granted, with two people seeing different results.
- The Phase 7 SBIR month, run end to end.
- Agents on Hermes:
  - an agent learns in one run and uses it in the next;
  - a reverted memory entry is gone at the next run;
  - the SBIR scout, and an analyst run that read the scout's notes, file nothing;
  - a run by an agent without web access makes no outside call, watched through a proxy.

**Then** merge each branch to main and push. Install on the real Tapas, and run the same checks against its Keycloak
and the real Workspace, plus:
- Mongo's node drained and replaced, with its data kept;
- a backup landing in the bucket.

## Phase 9: notes for the Tapas maintainers (drafted, not filed)

- **An app owned by a service or a group**, not a person. Today an app runs as its owner, with their secrets and home,
  so a shared service like Nova needs an account that is no person.
- **The viewer's token.** Could an app opt in to receiving the viewer's access token, so it can prove who signed and
  call other services as the viewer? Today it gets the viewer's name in `X-Tapas-` headers.
- **A documented match between a token and `X-Tapas-Id`.** Nova matches an MCP token's `iss` and `sub` to the Tapas
  name by the naming hash, which Tapas doesn't promise.
- **In-cluster egress per app.** `allowNamespaces` opens a namespace to every app; Nova needs it only for its own pod.
- **Public routes for an app**: a client portal, inbound webhooks.
- **Token exchange for MCP servers in the same realm**, instead of a separate OAuth client per connector (Tapas's
  agent tokens do this for coding agents, `admin/agent-tokens.md`).
- **Web search**: apps and agents have none.

## Phase 10: Nova's agents run in Hermes, and learn on record (branch `hermes`; a spike first)

**The decision** (owner, 2026-12-09):
- Nova's workflow agents run in Hermes Agent (Nous Research, MIT licence), for its reasoning loop and its memory.
- Agents learn with no approval first, but everything they learn is kept in Nova as versioned records. It shows on the
  agent's page and on the track, and a policy owner can undo any of it.
- An organization may require approval first for chosen agents.
- History: Hermes was rejected on 2026-11-21 because agents must not change outside controlled records. This loosens
  that to "learn freely, but on record".

**Hermes as of v1.0.0** (released 2026-12-08; read at main 2944df72):
- **Running one task from another program:** `AIAgent.run_conversation()` (`run_agent.py`) returns the final answer
  and every tool call. One instance per task.
- **Where its state lives:** config, memory (`memories/MEMORY.md`, 2,200 characters) and skills (`skills/*/SKILL.md`)
  are read from `$HERMES_HOME`, and session history is kept in SQLite there. None of it can live elsewhere without
  patching Hermes (`persistence_assembly.py:46` hard-codes SQLite).
- **Limiting it:** every built-in toolset can be left out per run (`enabled_toolsets`). Settings can be pinned where the
  agent can't change them (`HERMES_MANAGED_DIR`).
- **MCP:** it uses MCP servers over streamable HTTP, with a bearer header and tool filters.
- **Packaging:** Python 3.14 only, installed from its git tag with uv (about 330 locked packages); there is no wheel.
- **Security:** its own notes call it a single-tenant personal agent whose only real boundary is the OS.

**How Nova runs agents today:**
- An ordinary step is one structured model call (`{answer, escalate, reason}`, `nova/models.py:353-430`), with at most
  two attempts (`nova/agents/runner.py:463`).
- Only web agents get a tool loop, for web search and fetch (`runner.py:384-433`).
- Agents remember nothing between runs, and neither the prompt nor the raw output is recorded.
- "Skill" in Nova already means a reviewed instruction set that a module defines (`nova/pack.py:316-348`).

**A. Where Hermes runs**
- **In Nova's image, in an environment of its own** (`/opt/hermes`; owner, 2026-12-09): Python 3.14, Hermes pinned to
  its release commit and its `uv.lock`, without Node or Chromium.
  - Nova never imports Hermes, so Nova's runtime stays the standard library, pymongo and pypdf.
  - A small adapter, `harness/hermes/` in this repo (outside `nova/`), runs inside that environment and is the only code
    that imports Hermes.
  - `AGENTS.md` gains a line saying so: Hermes is a separate program in its own environment, not part of Nova's
    runtime.
- **One process per run,** started by Nova's agent runner (`nova/agents/runner.py`, `handle` :435). It runs in Nova's
  pod because in Tapas only the gateway reaches that pod, and Hermes has to call Nova's tools.
- **A fresh home per run,** `/tmp/nova-hermes/<run>`, deleted when the run ends.
- **A clean environment per run:** the home, the managed-settings folder, the run token (B) and the one model key the
  run needs. Never `NOVA_SECRET` or the Mongo addresses.
- **Managed settings, shipped in the image:**
  - The provider and model are set per run, with no fallback: `fallback_providers`, credential pools, `provider: auto`
    and the auxiliary providers are all pinned.
  - Updates and outside services off: `updates.check: false`, `model_catalog.enabled: false`,
    `plugins.auto_update_check_hours: 0`, telemetry off, `security.allow_lazy_installs: false`.
  - Tools: `tools.tool_search.enabled: off`, so Nova's tools are listed directly; MCP sampling and elicitation off.
  - Learning: the curator off, and `skills.guard_agent_created: true`.
  - Trajectories and logs stay inside the run's home.
- **models.dev.** Hermes fetches it at start and every four hours. Its mirror setting points at a copy in the image if
  Hermes accepts one; otherwise this is its one outside call. The spike settles it (F).
- **Capacity:** a limit on runs at once (`NOVA_AGENT_SLOTS`), and the template's memory raised to fit.

**B. Nova's tools for one run** (`nova/mcp.py`, `nova/web/mcp_pages.py`)
- **A run token.**
  - The runner issues it when it claims an item. It names the agent, the item and the step.
  - It is hashed like other tokens (`hub.py:4539-4578`), refused anywhere but `/mcp/run`, and expires when the run
    ends.
- **`/mcp/run`:** one MCP server whose tools are exactly what the step allows.
  - **Read tools over records,** generated as for Nova's MCP servers today (`mcp.py:514-627`), and limited by the
    agent's grants and by the reach of the person the item is for.
    - Outside words are framed (`keep.framed_for`).
    - `persons_only` items and `people_only` classes (Phase 5B) are never returned.
  - **The step's internet tools,** for web agents only (`search`, `fetch`, `mcp:<id>`). They go through
    `Engine.internet` (`engine.py:4544-4589`), so `[internet.only]` and the `agent.internet` events apply as now.
  - **The step's sources tools,** when the step names sources (Phase 6).
  - **`submit_answer`** (the envelope's answer) and **`escalate`** (with a reason).
    - `submit_answer` runs Nova's own checks (coerce, the pack guard) and returns any problems, so the agent fixes
      them in its loop. After a set number of refused answers the run escalates.
    - The runner then finishes the item exactly as today (`_complete` and `_finish`, `engine.py:4760-5039`).
- **Hermes gets only this server:** `enabled_toolsets: ["mcp-nova"]`, plus `memory` and `skills` where learning is on
  (C).
  - Terminal, file, code, browser, web, delegation, cron and session search are never on.
  - So an agent without web access has no way out but Nova's tools.
- **The task** is the step's material, assembled by Nova as today (`Engine._step_view`, `engine.py:4392-4492`;
  `build_prompt`, `models.py:462-510`).
- **Model and thinking** come from the profile as today:
  - `thinking` becomes Hermes's reasoning effort;
  - Ollama is reached through Hermes's OpenAI-compatible path, with Nova's context size;
  - unapproved off-premises models are refused before Hermes starts (`models.py:1392-1412`).

**C. Learning, kept in Nova** (new `nova/learning.py`; the agent's page)
- **Two kinds per agent:**
  - **memory:** Hermes's `MEMORY.md` entries;
  - **instructions:** Hermes's self-written skills (`SKILL.md` text). Nova calls them the agent's instructions, because
    "skill" is taken; they are kept apart from the instructions in a module's skills and steps.
- **Stored as versioned records** (`agent_learning`).
  - Each version keeps its text, its digest, the run and item that wrote it, the model, the time, and the data
    classes that run read.
  - Each change is an `agent.learned` event on the track, carrying digests, not text.
- **Each run:**
  1. Before it, Nova writes into the run's home the memory entries and instructions that this run may see.
  2. After it, once Hermes's own end-of-run review has finished, the adapter reports what changed: memory entries
     added, changed or removed, and instructions created, edited or deleted. It reads the skill ledger and checks it
     against a diff of the folder.
  3. Nova files each change as a new version.
- **Whose eyes.** What an agent learns on one item may hold that item's data.
  - Each version carries the data classes read by the run that wrote it.
  - A run loads only versions whose classes the item's person may read, and never a `people_only` class.
  - An instruction edited in a run keeps the classes of both versions.
- **Never from outside words** (owner, 2026-12-09). Words from outside could plant a memory that steers every later
  run, so learning is off for good wherever they reach. This is in the core and no setting changes it.
  - An agent that may use the web (named in `[internet.only]`, or given internet tools by any step) never learns.
    It gets no memory or instruction tools, and `_check_profile` (`hub.py:4064-4152`) refuses `learning` on it.
  - Any other agent's run that reads outside words gets no memory or instruction tools, and nothing it changes is
    filed. Outside words are whatever Nova frames as outside: web results, records marked as an agent's or a
    stranger's words, and outside text such as SBIR topics or the scout's notes. The run may still be shown what the
    agent learned before.
  - So the SBIR scout never learns, and neither does the analyst while it reads the scout's notes.
- **In force at once,** by the owner's decision, for every other agent. A profile may say otherwise with `learning`:
  - `"on"` (the default);
  - `"approve"`: each change waits for a policy owner, like a profile change (`hub.py:4276-4304`);
  - `"off"`: no memory or instruction tools.
- **Undo.** The agent's page lists its memory and instructions, each with its history and the runs that wrote and
  used it. A policy owner may revert a version or retire an instruction; both go on the track.
- **Limits:**
  - Instructions are text only. Files other than `SKILL.md` and Markdown references are refused.
  - There is a cap on the number of instructions per agent and on their size.
  - Hermes's user profile (`USER.md`) is off, because one agent serves many people.
- **What a run knew.** The item's `item.completed` event names the digests of the memory and instructions loaded, so a
  draft someone signs can be traced to exactly what the agent knew.

**D. What a run leaves on record**
- The run's transcript is kept with the item in `agent_runs`: the task, the tool calls and results, and the final
  answer, from `run_conversation`'s `messages`. Whoever may read the item may read it. Today neither the prompt nor
  the raw output is kept.
- Hermes's session history (SQLite) is deleted with the run's home. Nova's records and track are the history, so
  session search is off.

**E. Nova's own loop**
- The image sets `NOVA_AGENT_HARNESS=hermes`.
- Nova's single-call loop stays for tests (the standin model) and for development without the Hermes environment. It
  can be retired later.
- `scripts/hermes-env.sh` builds the environment on a development machine from the same pin.

**F. A spike first** (about a day, before A to E)
- Install the pinned Hermes into its own environment, and run one `AIAgent` task headless against a local MCP server
  with a bearer token, all built-in toolsets off. Run it on local Ollama (`qwen3.5:4b`) and on Anthropic.
- Confirm:
  - no network call beyond the model and the MCP server, watched through a proxy;
  - the end-of-run review's writes are in the home before the process exits;
  - the skill ledger catches every change to the agent's instructions;
  - Hermes still shows earlier memory and instructions when its memory and skill tools are off;
  - whether models.dev can be mirrored from the image;
  - the memory and start-up time per process.
- Check in with the results before building.

**Upstream asks for Hermes** (drafted, not filed):
- a session store other than SQLite;
- a switch that turns off the models.dev fetch;
- memory-provider calls for writes made by the background review.

## Not in the first cut

- The client portal, inbound webhooks, and Collabora (WOPI). Each needs a public route, which a Tapas app doesn't have
  (Phase 9).
- A second replica: a Tapas app is one pod.
- Publisher signatures on catalogs.
- Nebi environments (Nebi is alpha).
- A public OpenTeams catalog: hosting it, and publishing to it, needs the owner's approval.
- Hermes's session history kept in Mongo (it needs a change to Hermes), and Hermes's user profile.
- Assistants that keep their own memory outside Nova.

## Verification (targeted tests per phase)

- **Phase 1:**
  - new `tests/test_packages.py`: a module built into a wheel and installed into a venv is found by its entry point,
    with the digest unchanged from the folder; `requires` becomes dependencies; the old manifest fields are still read;
  - `tests/test_module_workflows.py`, `tests/test_connectors.py`, `tests/test_cli_overlay.py`,
    `tests/test_overlays_dir.py`, `tests/test_pack_upgrade_code.py`.
- **Phase 2:** new `tests/test_catalog.py`, with an index served from a temporary folder on port 0:
  - the list made from metadata alone;
  - request, then review, then approval, for a requester who is and one who isn't a policy owner;
  - two `Hub`s on one database running the same files;
  - refused: an unknown catalog, a hash that doesn't match, a wheel with `..` or a link, an extra dependency, approving
    one's own request, and a catalog request while catalogs are locked.
- **Phase 3:**
  - new `tests/test_tapas_auth.py`: percent-encoded headers decoded; no `X-Tapas-Id` is a 401; an unknown name becomes
    one access request, admitted and declined; an invite fills in and doesn't admit; the first owner by name; the MCP
    match by hash, with none and two matches refused;
  - `tests/test_csrf.py`, `tests/test_web.py`, `tests/test_rules.py` (owner recovery, anchors, backup);
  - new Mongo-anchor tests;
  - sandbox tests with the boundary forced off.
- **Phase 4:**
  - `helm lint` and `helm template` for `nova-data`, with `mongo.storageClass` set and empty;
  - new `tests/test_tapas_deploy.py`: `nova tapas deploy` against a fake Tapas API on port 0 (secrets, app, sharing; a
    second run changes nothing; no key printed);
  - the template accepted by the test bed's Tapas; the backup CronJob run once against MinIO, and its archive restored.
- **Phase 5:**
  - `tests/test_mcp.py`: Keycloak tokens (a test key made by `openssl genrsa`, a JWKS served on port 0): bad signature,
    wrong `iss` or `aud`, expired, an unknown key id fetched again; the metadata; `/mcp/all`; `X-Tapas-*` ignored on
    `/mcp`; a model client denied a `people_only` class, its writes marked; the propose tools;
  - `tests/test_keep.py` reworked for the tool;
  - the chat tests removed (`tests/test_chat_*.py`, `test_config_chat.py`, `test_fullchat_join.py`,
    `test_wiki_research.py` where it uses chat);
  - `tests/test_source_agents.py` moved to the core tools.
- **Phase 6:** `tests/test_outside.py`, `tests/test_source_agents.py`, and new `tests/test_drive.py` with a fake Google
  server (like `tests/fake_github.py`) that answers per impersonated person:
  - a link to a file the person can't open is refused;
  - a linked file is read as its linker;
  - a linker who lost access gives a named gap, not an error;
  - a step that names `drive:all` gives its agent the sources tools, searching as the item's person; a step that names
    none gives none;
  - the signer checked against openssl;
  - a Google Sheet read through its `.ods` export, with every tab; an uploaded `.xlsx` and `.pptx` read by the new
    readers (new tests beside the `.docx` ones in `tests/test_office_mentions.py`).
- **Phase 6B:** `tests/test_dms_page.py`, `tests/test_dms_training.py`, `tests/test_module_workflows.py` and
  `tests/test_rules.py` (wiki-sop), with the fake Google server:
  - Send for review files the PDF and the file with Drive's version. An edit in Drive after that doesn't change the
    revision. Return, then send again, makes a new copy.
  - In a space with review on, a draft can't be published without review, and its writer can't approve it. Return
    writes the reason. A space with review off is unchanged.
  - A missing required section is named. A draft copy is marked as a draft. The released copy is filled in, and a
    changed digest is refused. A template needs its own approval.
- **Phase 7:** the overlay's SBIR tests on the stand-in topics:
  - the scout's provider shows no company words;
  - the analyst has no `web_search` and only GitHub's read tools;
  - a review shows the settings' Drive files, and an application its proposal's own as well (fake Google server),
    within the caps;
  - the analyst's Drive search runs as the lead for a review, and as the assignee for an application;
  - editable `sbir` settings are checked and tracked;
  - an install without `--demo` makes no invented people.

  Then one real month on the local Tapas.
- **Phase 10:**
  - new `tests/test_run_mcp.py`:
    - a run token works only on `/mcp/run`, only for its item, and dies with the run;
    - the tools match the step: no internet tools for an agent without web access, and sources tools only when named;
    - a `persons_only` item and a `people_only` class are withheld;
    - `submit_answer` returns problems, then accepts a fixed answer.
  - new `tests/test_learning.py`:
    - changes are filed as versions, and `learning: "approve"` holds them;
    - a reverted version is gone at the next run;
    - a version with a class the item's person can't read isn't loaded;
    - instruction files other than text are refused;
    - a web agent gets no memory or instruction tools, and a profile turning its learning on is refused;
    - a run that read outside words files nothing, and still sees what was learned before;
    - `item.completed` names what was loaded.
  - new `tests/test_hermes_harness.py` (runs where the Hermes environment is installed, skipped elsewhere):
    - a scripted OpenAI-compatible model on port 0 drives Hermes through a step;
    - the run's home is seeded, and its changes come back;
    - Hermes has no tool but Nova's.
  - Real engines: a workflow walked on Hermes with local Ollama, then with Anthropic Opus.
- **How tests run.** On `scripts/test-mongo.sh` Mongo with the standin model, and only the tests each change needs.
- **End to end:** the Phase 8 walk.

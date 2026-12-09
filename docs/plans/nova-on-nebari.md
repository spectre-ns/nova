# Plan: Nova on Nebari, beside Tapas

Status: planned 2026-12-08; replaces "Nova inside Tapas", planned and dropped the same day. Updated 2026-12-09: Nova
keeps its own web UI, the Drive reading is corrected for sheets and decks, and Phase 6B (drafts in Drive, approved in
Nova) is proposed. Not started. Check in after each phase. Written for whoever implements it: read `AGENTS.md` first.

Line numbers are from:
- Nova main `f0e70fad` (no code has changed since `4304da01`);
- Tapas main `00de5b8b` (nebari-dev/tapas);
- nebari-operator main on 2026-12-08 (`api/v1/nebariapp_types.go`, `docs/pack-specification.md`).

If the lines have moved, find the code by name.

## Context

**The goal:** Nova running on Nebari, and the SBIR workflow rebuilt there on real data from every source it can
reach: SBIR.gov, the web, Google Drive, GitHub and the wiki. This replaces the demo's invented topics and pages.

**Why not a Tapas app.** The first plan made Nova a packaged Tapas app (github.com/nebari-dev/tapas, formerly
Javo). That was dropped because:
- a shared Tapas app runs as its owner, with the owner's home and group folders read-only and the owner's secrets
  (`workspace/plan.go:216`);
- so one person would hold the organization's database and keys;
- shared apps also get no writable disk, no model proxy and no way in for outsiders.

Nova becomes its own Nebari service beside Tapas, as Nebari's Frames is. Tapas reaches it through MCP.

Owner decisions (2026-12-08):

- **One Nebari pack.** Nova is deployed as one pack: one `NebariApp` gives it Keycloak sign-in at the gateway, TLS,
  a route and a landing-page card. A cluster admin installs it with an ArgoCD Application. **Tapas's source is not
  changed.**
- **Tapas is the chat.** There aren't two chat applications. People talk to Nova from Tapas's chat and agents,
  through Nova's MCP servers. Nova's own chat is removed once that works. Agents doing workflow work stay in Nova:
  they are members working on records, not a chat.
- **Standard packages.** Modules, connectors and overlays become standard Python packages (wheels) with one
  manifest header, and the image is built from a lock file.
- **Install from the web UI.**
  - The Modules page lists what the catalogs (package indexes) offer.
  - Any person may ask there for a module, or for a new catalog, and an approval puts it into force.
  - Today's two-person rule for code stays: one policy owner reviews, another puts it into force. A policy
    owner's own request counts as the review, so one approval is then enough.
- **MongoDB stays**, on the cluster's persistent disks and never on Longhorn. Backups are our own.
- **Google Drive.** Agents working on a workflow step get files people link, plus a live search, with no index.
  The Google client is internal to the Workspace. Drive search in chat is dropped: Tapas has its own Drive
  connector.
- **People.** An admin adds people in Nova (bound on first sign-in); nobody else gets in.
- **Web search.** Nova hosts its own SearXNG. Nova's `web_search` already speaks to it.
- **SBIR agents are split.** A **scout** searches the web with only the public topic text. The **analyst** reads
  Drive, the wiki and GitHub, searches only inside the Workspace's Drive, and may only open web addresses. Words
  from private documents never go into a web search.
- **Real OpenTeams values live in the running Nova only** (its database), never in this public repo. The
  `overlays/openteams` example keeps its demo values.
- **Local first:** kind with the Nebari stack, and Tapas beside it. Then the real cluster.
- **Nova keeps its own web UI** (2026-12-09). Records, approvals, signatures and module review stay on Nova's pages.
  Tapas is the chat and people's own analysis, not Nova's front end:
  - A Tapas app gets the viewer's name and email in headers, not their token, and the email may be unverified
    (Tapas `site/src/content/docs/using/apps.mdx:85-99`). Its calls to Nova would go out under its owner's
    credential, so Nova couldn't prove who signs or approves.
  - Nova's pages are generated from module definitions. A second front end would rebuild that renderer and follow
    every core change.
  - A personal Tapas app may read Nova with its owner's own access. A shared one shows the owner's view of Nova to
    everyone it's shared with.

## Target shape

```
browser ── Nebari gateway (Envoy: Keycloak OIDC, TLS) ── nova.<domain>
              │  Authorization: Bearer <access token>   (NebariApp forwardAccessToken)
              ▼
  namespace nova (nebari.dev/managed=true)
    Nova (Deployment, keeps nothing on disk) ──► MongoDB (StatefulSet, cluster default StorageClass)
       │            │                        └─► SearXNG ──► public search engines
       │            └─► Google Drive API, GitHub's MCP server, Anthropic, catalog indexes
       ▲            backup CronJob: nova backup ──► bucket the admin names
       │
  Tapas (its chat and people's agents) ── MCP, the person's Keycloak token ──┘
```

| Shared service | Used for | How |
|---|---|---|
| Keycloak, through the NebariApp | who the person is | OIDC at the gateway; the access token forwarded; Nova verifies it |
| NebariApp (nebari-operator) | route, TLS, landing card, Keycloak client | one `NebariApp` in the chart |
| ArgoCD (Nebari's GitOps) | install and upgrade | an Application with Helm values |
| Cluster persistent disks | Mongo's volume | the default StorageClass (gp3 EBS on AWS), never Longhorn |
| Tapas | chat, and people's own agents | Nova as a custom MCP connector |
| Nebari llm-serving-pack | in-cluster models (optional) | Nova's `litellm/<model>` provider |
| Anthropic | hosted agents (Opus) | key in a Secret |
| SearXNG (ours) | web search for the scout agent | Nova's `searxng` search provider |

Nebari has no shared MongoDB or S3 service, and its Longhorn is not a safe home for the database (Phase 4), so the
backups are our own.

**Pack rules** (`docs/pack-specification.md` v0.1.0), which Phases 3 and 4 meet:
- exactly one `NebariApp`, in a namespace labelled `nebari.dev/managed=true`;
- no login flow and no HTTPRoute of its own;
- minimal `publicRoutes`;
- non-root, with pinned images;
- no secrets written into the chart;
- a NetworkPolicy.

**Order.** These need nothing else first and run at once, each in its own worktree and branch: Phase 1 (packages),
Phase 3 (Nova on Nebari) and Phase 6 (Drive). The rest wait as follows:
- Phase 2 needs Phase 1.
- Phase 4 needs Phase 3.
- Phase 5 needs Phases 3 and 4.
- Phase 6B needs Phase 6, and the owner's choices listed in it.
- Phase 7 needs Phase 6.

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
- `scripts/build-packages.py` builds one wheel per module, connector and overlay. The `pyproject.toml` is
  generated from the manifest header: version, summary and dependencies.
- No `pyproject.toml` is added to a module's folder, so the folder's digest (what a policy owner reviewed) stays
  as it is.
- The files go under `nova_modules/<id>/`, `nova_connectors/<id>/` or `nova_overlays/<id>/`, as package data.
- Entry points `nova.modules`, `nova.connectors` and `nova.overlays` map each id to its folder.
- Names:
  - the core is `nova-platform` (the import name and the `nova` command stay; `nova` on PyPI is OpenStack's);
  - the others are `nova-module-<id>`, `nova-connector-<id>` and `nova-overlay-<id>`.
- Install `nova-*` only from a catalog's index, never with PyPI as a fallback, so a same-named package elsewhere
  can't be picked up (dependency confusion).
- Dependencies:
  - `requires: ["dms", "inventory>=7"]` becomes `nova-module-dms` and `nova-module-inventory>=7`;
  - `requires_core: "1.18"` becomes `nova-platform>=1.18,<2`, the rule `contract.py` already applies.
- The core's package version is the contract version with a patch number: `1.19.0`, read from `nova/contract.py`.

**C. Nova finds installed packages**
- Search order: the entry points first, then the folder settings (kept for development), then the repo's own
  folders.
- `MODULES_DIR` becomes a list, as `CONNECTORS_DIRS` already is. Every caller of `MODULES_DIR` reads the list,
  including the Modules page (`records_pages.py:4318` reads one folder today).

**D. The image from a lock file**
- `pixi.toml` and `pixi.lock` pin Python and the core's libraries (pymongo, pypdf).
- The image build makes the wheels and installs them with `--no-deps --no-index` from that build, so nothing
  outside the lock is fetched.
- A Nebi workspace can hold this environment later, once Nebi is past alpha.

**E. Skills and docs**
- `add-module` and `add-overlay` learn the header and the build.
- `docs/overlays.md` says how a client's overlay is built and served from the client's own repo.

## Phase 2: catalogs, and requests in the web UI (branch `catalog`, after Phase 1)

**A. Catalogs**
- A catalog is a standard Python package index:
  - the simple API in its JSON form (PEP 691), with a sha256 for every file;
  - each wheel's metadata served beside it (PEP 658), so listing never downloads a wheel.
- The deployment names the first catalogs in `NOVA_CATALOGS` (Helm values).
- The packages built into the image count as one more catalog, "in the image".
- A catalog that needs a token (a client's private index) is set only in the deployment, with its Secret. Requests
  in the UI add only public catalogs.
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
  (`_tell_approvers`, as `approve_module_code` does at `hub.py:1712`). Only one request for a package can be open at
  a time.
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
- **Asking for a catalog.** Any person may ask for one, giving its address, who publishes it, and why. A policy
  owner who didn't ask approves it, and it is on the track.
- **Declining** a request needs a reason. The stored files of a declined or replaced request are deleted; the
  track keeps its digest.
- A command for operators: `nova module request <catalog> <id> [version]`. The existing commands install and
  upgrade from a stored request.

**C. Every pod runs the reviewed files**
- Installed packages are read from GridFS, not from the image. Each pod writes them to a cache folder (an
  `emptyDir`) and loads them with the existing digest check (`load_module(expect_digest=…)`, `pack.py:627`).
- `sync_modules` (`hub.py:1096`) already brings other processes along when the installed set changes.
- So a new or replaced pod runs exactly the reviewed files, and the image never has to change for a module.

**D. Limits**
- A package from a catalog may use only the standard library and Nova.
- One that declares any other dependency is listed as "needs a newer Nova image" and can't be requested. It comes
  in through Phase 1's lock file instead.
- No publisher signatures yet. What protects Nova is the review of the exact files that will run, and a catalog's
  approval names whose index it is. Signatures (Sigstore) are a later step.

## Phase 3: Nova on Nebari (branch `nebari`, lanes in worktrees)

**A. Sign-in from the gateway's token** (`nova/web/server.py`, `nova/hub.py`, `nova/db.py`, new
`nova/integrations/oidc.py`)
- `NOVA_AUTH=gateway` turns it on.
- **The token.** The NebariApp forwards the access token as `Authorization: Bearer <token>`. Nova checks:
  - the RS256 signature, against the realm's keys (JWKS, cached and fetched again when an unknown key id arrives);
  - `iss` (`NOVA_OIDC_ISSUER`);
  - `azp`: the pack's client id, from the Secret the operator writes;
  - `exp`.

  RS256 is verified with Python's `pow()`, with no new dependency (`AGENTS.md`). Phase 6's signer shares the key
  reader.
- **Finding the member.** A new branch in `App.authenticate` (`server.py:428`) runs before the cookie:
  1. Find the member by `external_id`: a hash of `iss` and `sub`.
  2. If none, an **invited** member with the token's verified email (`email_verified`) and no `external_id` is
     bound. The binding is recorded on the track.
  3. Otherwise, a 403 page saying "ask an admin to add you".
- **Storing the link:**
  - `external_id` in the members shape (`db.py:78`), with a unique partial index (`db.py:165`);
  - written by `_create_member` (`hub.py:3218`);
  - "invite by email" on the members page, through `add_member` (`hub.py:3269`).
- **The first owner.**
  - `NOVA_OWNER_EMAIL` comes from the values.
  - On a fresh install, the first visitor with that verified email is created as owner by the installer actor, as
    `recover_policy_owner` does (`hub.py:3701-3731`).
  - The second policy owner is invited the normal way.
- **Nova's own sign-in goes off.** Gateway mode turns off `/login`, `/setup`, dev sign-in and passphrases (routes
  at `server.py:193-197`), and `Unauthenticated` becomes a 401. Keycloak groups are not used for roles: the
  NebariApp's `groups` only limits who reaches Nova.
- **Expired sessions.** Nova's own fetches send `X-Nova-Fetch: 1`, and the NebariApp's `denyRedirect` lists that
  header. So an expired session answers a fetch with a 401, and the page reloads to sign in again, instead of the
  fetch being sent to Keycloak.
- **Public address.** `NOVA_PUBLIC_URL` gives the address used in links that leave the page: notices and OAuth
  metadata.

**B. Nothing kept on disk** (`nova/track.py`, `nova/hub.py`, `nova/cli.py`)
- Pods can then be replaced or run twice, and one job backs up everything.
- **The secret.** `hub_secret` (`track.py:47-62`) doesn't write `.secret` in gateway mode; `NOVA_SECRET` comes from
  a Secret. `NOVA_STATE` stays set, to a path under `/tmp`, because `Hub(None)` opens a random database
  (`hub.py:275`).
- **The anchors.** An `AnchorStore` (with `append`, `lines`, `set_aside` and `exists`) sits behind `Track`
  (`track.py:109-333`), in two forms:
  - `FileAnchors`, as today;
  - `MongoAnchors`, in a **separate database** written by an **insert+find-only** Mongo user, so a cut track is
    still detected. There, `set_aside` inserts a marker instead of renaming.
- **The CLI** (`cli.py:148-165`, 197, 247, 506, 517-525, 633-670) goes through the store.
  - `nova backup` (`cli.py:621`) copies the anchors from it.
  - `init --force` never drops the anchors database.

**C. Python blocks without the OS sandbox** (`nova/sandbox.py`, `nova/backends.py`)
- Pods run non-root with seccomp RuntimeDefault, so `unshare --user --net` may fail. Python blocks would then run
  unisolated, as the server's user, able to read its secrets through `/proc`.
- In gateway mode, refuse python blocks with a clear message when `os_boundary()` (`sandbox.py:241-252`) finds no
  boundary.
- List which shipped modules use python blocks, and check in if any do.

**D. The image** (`Dockerfile`, `nova/cli.py`)
- **Any user id:**
  - app files world-readable;
  - bytecode compiled at build time, with `PYTHONDONTWRITEBYTECODE=1`;
  - no `VOLUME`s and no `/state` or `/anchors` folders.
- `nova serve` reads `$PORT` (default 8200; `cli.py:1114`).
- The entrypoint runs `nova init --if-new`, then `nova serve --agents`.
- An unauthenticated `/healthz` for readiness, if none exists.
- Built from Phase 1's lock file once that's merged. Until then, from `pyproject.toml` as today.

## Phase 4: the Nebari pack (branch `nebari-pack`, after Phase 3)

**The existing chart becomes the pack.** `deploy/helm/nova` is the starting point. `nebari.enabled: true` renders the
`NebariApp` and drops the chart's own Ingress, so there's one chart for Nebari and for plain Kubernetes.

**Nova**
- A Deployment that keeps nothing on disk: `emptyDir` volumes for `/tmp` and the package cache.
- Non-root, the image pinned by digest, resource requests set.
- A Service on 8200.

**MongoDB** (in `templates/mongo.yaml` today)
- mongo:7.0, a one-member replica set `rs0`, with a keyfile and a root user from a generated Secret.
- Readiness by an unauthenticated `ping`. `rs.initiate` and the users are made by an authenticated setup Job
  (today's probe calls `rs.status()` without credentials, which fails once auth is on).
- Users:
  - `readWrite` on Nova's database;
  - insert and find only on the anchors database;
  - the `backup` role for the backup job.
- **Storage, not Longhorn.**
  - Why: Nebari's Longhorn keeps its replicas on the nodes' own disks, which are deleted with the node. A
    `nic deploy` that rolled the storage nodes lost every Longhorn volume on a real cluster
    (nebari-dev/nebari-infrastructure-core#572, open). Since 2026-11-03, Nebari no longer installs Longhorn on AWS
    by default and makes gp3 EBS the default class (#756); a later release removes Longhorn there.
  - What: `mongo.storageClass` (empty means the cluster's default). `docs/nebari.md` says to pick a class whose
    disks outlive the nodes:
    - gp3 EBS on AWS;
    - the cloud's own disks on GCP and Azure;
    - the provider's CSI class (`hcloud-volumes`) where Longhorn is still the default (Hetzner, existing clusters).
  - A gp3 disk stays in one availability zone, so Mongo reschedules only inside it. One member is accepted for now.

**Backups of our own**
- A CronJob runs `nova backup` (the database, its files and the anchors; Phase 3B) into an `emptyDir`.
- A second container, rclone pinned by digest, uploads the result to a bucket the admin names: S3 or
  S3-compatible, with credentials in a Secret. A set number of backups is kept.
- Restoring is `nova restore`, in `docs/nebari.md`.
- CSI volume snapshots may be added where the cluster has a snapshot class, but the dump is the backup.

**SearXNG**
- Configuration: the `json` format on (`nova/internet.py` needs it), its limiter off, and a generated secret key.
- `NOVA_SEARCH_URL` (new, read by `web_access.config`) means the `searxng` provider at that address, so no pack
  file names the address. `web_search` is offered only when the provider is `searxng` (`web_access.py:1350`).
- Nova also needs `NOVA_ALLOW_INTERNET=1` (`web_access.py:118`), or no agent gets web tools.

**NetworkPolicies**
- Mongo and SearXNG accept only Nova's pods and the backup job.
- Nova accepts only the gateway's namespace (from values), plus Tapas's namespace for MCP calls inside the cluster.
- Outbound traffic: DNS, Mongo, SearXNG and Keycloak, plus HTTPS to the internet (Google, GitHub, Anthropic,
  catalogs). Nothing else inside the cluster.

**The NebariApp**
- `hostname` and `service: {name, port: 8200}`.
- `auth`:
  - `provider: keycloak`, `provisionClient: true`, `enforceAtGateway: true`, `forwardAccessToken: true`;
  - `groups` from values;
  - `denyRedirect: [{name: X-Nova-Fetch, value: "1"}]`.
- `routing.publicRoutes`:
  - `/healthz`, matched exactly;
  - `/.well-known/oauth-protected-resource`;
  - `/mcp`, where Nova checks the token itself (Phase 5).
- `landingPage`: name, description, icon, category.

**Values**
- image (by digest), hostname, groups, `ownerEmail`, `publicUrl`;
- the overlay (a catalog package and version) and the modules installed on first install;
- catalogs, and whether they're locked;
- `mongo.storageClass`, the backup bucket and its schedule;
- the names of the Secrets for the Anthropic key, Google and GitHub.

**First install and upgrades**
- A post-install Job runs `nova init --overlay <id> --if-new` and installs the listed modules, as the installer.
- A new image doesn't change what's in force. Its newer versions show on the Modules page as "Upgrade to version N",
  through Phase 2's review.

**Installing it**
- `deploy/nebari/argocd-application.yaml`: an example Application for the cluster's GitOps repo.
- `docs/nebari.md`: install, the storage class, the Secrets, backups and restore, and upgrades.

**Local test bed**
- kind with the full Nebari stack (nebari-operator, Envoy Gateway, Keycloak, cert-manager), from
  nebari-dev/software-pack-template's `dev/Makefile` or NIC's local provider.
- Tapas from its Helm chart on the same cluster, for Phase 5.
- Host ports away from 8080, 9980 and 11434 (`AGENTS.md`); NIC's `https_port` and `http_port` set them.
- A local registry for the image.
- Nothing pushed to nebari-dev, and no image published to ghcr.io without asking.

## Phase 5: Tapas as Nova's chat, through MCP; Nova's chat removed (branch `mcp-chat`, after Phases 3 and 4)

**A. Nova as an OAuth-protected MCP server** (`nova/web/mcp_pages.py`, `nova/mcp.py`)
- **Metadata.** `/.well-known/oauth-protected-resource` (RFC 9728) names Nova's MCP address as the resource and the
  realm's issuer as its authorization server. The core may serve `/.well-known/`; only definitions are kept off it
  (`pack.py:482`).
- **Keycloak tokens on `/mcp/<server>`.** Today only `Bearer nova_…` is accepted (`mcp_pages.py:56-60`). Nova also
  accepts Keycloak access tokens, through Phase 3A's verifier. Their `aud` must name Nova (`NOVA_MCP_AUDIENCE`), and
  the member is found and bound the same way as at sign-in.
- **Tapas's OAuth client.**
  - Tapas finds the authorization server from this metadata.
  - An admin makes a confidential Keycloak client for Tapas's connector. Its redirect address is
    `https://<tapas host>/settings/connections/callback/<short name>`, and an audience mapper adds Nova's audience.
    The admin pastes its id and secret into Tapas (Tapas `admin/connectors.md:31-33`).
  - `docs/nebari.md` gives the steps.
  - Keycloak token exchange (the NebariApp's `tokenExchange`) is the later way to do without that client.
- **`/mcp/all`.** One server with every server's tools, each named with its server, because a Tapas connector is
  one address.
- **Registering in Tapas.** An admin adds Nova as a custom MCP server: `internalHosts: [nova.<ns>.svc]` for plain
  HTTP inside the cluster, or Nova's public address. Each tool is set to read, write or off. Tapas asks the person
  before each write, and sends the person's token with each call (Tapas `admin/connectors.md:46-51`).

**B. A model reading for the person**
- A token issued to a listed model client (`NOVA_MODEL_CLIENTS`: Tapas's connector client) means a model is reading
  and writing for that person.
- **`people_only` data classes** (core). A data class may say it is read by people only. Such a class is never
  returned to a model client or to an agent.
  - This replaces the workaround of never granting such classes to agents. That workaround fails once a model
    calls as the person: the github connector's pull-request titles, and the SBIR topic text written by strangers,
    would reach Tapas's model, which may hold Gmail or Slack write tools.
  - The github connector and the openteams overlay mark their classes this way.
- **Writes are marked.** Records a model client writes are marked as an agent's words (`keep.mark_kept`, with
  `outside: true`). Agents that read them later get them framed as content to read, not instructions.
- **No move into force.** A move that puts a record into force isn't offered, as for agents (`nova/mcp.py`,
  header).
- **Limiting by class.** An organization may limit which data classes model clients may read (`mcp.model_classes`),
  for example where data must stay in one country. OpenTeams sets none.

**C. Chat features that become tools**
- **Keeping a page.** A tool makes a draft record of a type that has `[keep]` (a wiki page). The person publishes
  it in Nova.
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
- **Credential.** A Google service account with domain-wide delegation, scope `drive.readonly` only. Its key is in
  the Secret `nova-google`. A Workspace super admin grants the delegation once. Every call impersonates a member,
  so Google applies that person's own access.
- **Signing.** The service-account assertion (RS256) is signed with no new dependency: a PKCS#1 v1.5 signer on
  Python's `pow()`, with a DER key reader shared with Phase 3A's verifier, in `nova/integrations/google.py`. It is
  tested against `openssl dgst -sign`. Access tokens are cached in memory per person until they expire. Nothing is
  stored.
- **`outside.Service`** (`nova/outside.py:115`) gains a bearer token per call, form-encoded POST, and a bytes mode
  with a size cap. Calls are still recorded through `hub.outside` (`hub.py:1160`).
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
- **Losing access.** If the linker can no longer open the file (they left, or access was removed), the agent is
  told the file couldn't be read, and the page shows "link it again".
- **Read fresh each run.** Files are read live each time an agent's material is gathered, so an edit in Drive shows
  at the next run. What the agent read is recorded with each file's modified time.

**Live search** (agents working on a workflow step)
- **A `drive:` source.** A live source kind in `nova/sources.py` (`KINDS` :41, `parse_source` :183, `describe`
  :566), written `drive:all` or `drive:<shared drive id>`.
  1. **Retrieve.** `files.list` as the person, with `fullText contains` clauses built from the query's terms
     (`tokens` :92): all terms first, any term if there are too few hits. `corpora=allDrives`, trashed files left
     out. The top 8 files are read with `drive_text`, within a time budget per search.
  2. **Rank.** Split them with `passages` (:130) and score those passages with the same BM25 as `_rank` (:484), in
     memory. Merge with the indexed record hits in `search` (:522), and return the best, each citing the file's
     name and Drive link.
  3. **Read.** `sources_read` on a Drive hit reads that part of the file live, again as the person.
- **Sources on a workflow step** (generic core). A step may name sources (`"sources": ["drive:all"]`). An agent doing
  that step gets `sources_search` and `sources_read` over them, beside the step's `internet` tools
  (`web_access.step_tools` :990).
- **Whose access.** The person the item is for, as `readable` does for records (:307). A member with no Workspace
  email gets no Drive results.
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
- **No lock in Drive.** Nova can't lock or stamp the Google file: that needs write access to Drive, which is left
  out. The document's page says the Drive file is only the working draft.
- **Wide sheets** split across PDF pages. `docs/` tells people to set print areas in Sheets.

**B. Review for wiki pages**
- **Today** a draft is published by its keeper or a wiki owner, with no review (the `WikiPage.json` lifecycle).
- **A space may require review.** It's a space setting, off by default. A draft in such a space goes draft → in
  review → published:
  - Send for review;
  - then Approve, signed by a wiki owner who didn't write it, or Return with the reason.

  It's written as states and edges, like every workflow.
- **From a Google Doc.** A wiki draft may link one. Send for review imports it as Markdown into the page's body and
  locks it. The published page is its own text, so links, search and agents work on it; it isn't a PDF.
- **Sheets and decks** don't become wiki pages. A page links them, and controlled ones go from Drive straight to dms
  (A).
- **To check on a real Doc:** how images, comments and complex tables come through the Markdown export.

**C. Templates (in dms; wiki-sop uses them)**
- **A document template** is a dms record, one per kind (SOP, policy, form). It is itself reviewed and approved like
  a controlled document. It names:
  - the header block: number, title, revision, effective date, keeper, approver;
  - the required sections (Purpose, Scope, Responsibilities, Procedure, References, …);
  - the footer's words, and a logo (PNG or JPEG).
- **A controlled document from a wiki page** (`wiki-sop-file`; today a plain `pdf.render` with a title and footer,
  `modules/wiki-sop/pack.py:34`):
  1. The person picks a template.
  2. Nova names any required section the page lacks.
  3. The PDF is laid out by the template and marked "Draft, not in force".
- **At approval** (`dms-document`'s `publish`), the PDF is made again with the revision, effective date, approver and
  a revision history filled in. Nova first checks that the text's digest matches what was reviewed.
- **A new wiki page from a template** starts with the template's required sections. A Google Doc sent for review goes
  through the same template.
- **Sheets and decks.** Nova's PDF writer can't lay them out. The template gives them a cover page (header block,
  approvals, revision history) and a line on every page ("SOP-014 rev 3, controlled copy, page n of m"), over
  Google's own PDF.
  - Merging and stamping need pypdf to write. `AGENTS.md` keeps pypdf to reading, in `filetext.py`, and that rule
    changes only on the owner's word.
  - Without the change, the cover page is filed as a second PDF beside Google's.
- **Limits of `nova/pdf.py`:**
  - only the base PDF fonts, in WinAnsi: no brand fonts, and characters outside Western European languages become
    `?`;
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

On Nebari it runs on real data:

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
- **New state `scouting`.** The `read` and `loaded` edges go to it instead of `drafting`. The scout works there, and
  a `scouted` edge goes on to `drafting`. It is built as states and edges, like the rest of the batch workflow.
- **What it sees.** A new provider (`provider:openteams-sbir-scout`, in `sbir_providers.py`) shows it only the kept
  topics' public text, framed as untrusted outside words. It never sees company pages, Drive, GitHub or the month's
  review.
- **What it writes.** One draft note per kept topic: agency links, dates, past awards and related public work.
  - The analyst's provider shows the notes, framed as outside words.
  - The lead sees them beside the review at `to-keep`.
- **Roles and grants** mirror the analyst's: no grant on batch or proposal records.

**B. The analyst** (`sbir-analyst`: keeps `fetch`, never searches the web)
- **Drive files people link**, in two places:
  - `sbir.drive_files` in the editable settings: the organization's standing material (capability statement, CVs,
    past performance), set by a policy owner and given to every review and application;
  - a new `drive_files` field on `SbirProposal`: files for that one application (a past proposal to build on, a
    letter of support), added by the proposal's lead, SME or manager.
- **How it reads them.**
  - The batch provider shows the settings' files; the topic provider shows the settings' files and the proposal's
    own.
  - Each file is read whole through `drive_text`, as the person who linked it, framed as the company's own material
    with its name and Drive link, beside the wiki's company pages (`sbir_providers.py`; `PAGE_CAP` :12 covers
    pages).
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
  - Why not the github connector: it follows pull requests and builds on project management, which this
    organization doesn't run.
  - Instead, an `[internet.mcp]` entry for GitHub's MCP server (HTTP transport), listing only `sbir-analyst` and only
    read tools (repository details, file contents, commits; no search tools).
  - Its `auth_env` names a read-only token held in a Secret.
  - `[internet.only]` gives the analyst `fetch` and `mcp:github`, and its drafting steps list both in `internet`
    (`step_tools` gives a step only what it names).
  - The repositories that count as evidence are named in the `sbir` settings (`repos`).
- Its review and application drafts cite Drive files, repositories and wiki pages.

**C. Real values in the running Nova only**
- **Editable pack settings** (generic core).
  - A pack may mark parts of its organization table as editable by policy owners. Each part is checked by a script
    the pack names, and tracked with its old value, as `set_organization` is (`hub.py:2760`, `ORGANIZATION_EDITABLE`).
  - `openteams` marks `sbir`, checked by `sbir_config`.
  - On the settings page, the owner sets `stand_in: false` and the real agencies, programs, keywords, lead, space,
    company pages, Drive files and repos.
- **Demo-only people** (generic core).
  - Installing a pack makes all its members today (`hub.py:1596`), so the overlay's seven invented people would join
    a real install, Sophie as owner.
  - Members gain `"demo": true`, and those are made only with `--demo`. `openteams` marks its people that way and
    keeps its two agents (three, with the scout).
  - On a real install, an agent whose sponsor is a demo person is sponsored by the first owner (`NOVA_OWNER_EMAIL`).
    The admin adds the real people and gives them the `sbir-*` roles.
- **Install.** On Nebari the overlay is installed without `--demo`. The demo install is unchanged.
- **Real company material.**
  - The key Drive files are linked in `sbir.drive_files`.
  - Wiki company pages are written in the running Nova where a kept summary helps, and named in
    `sbir.company_pages`.
  - SBIR applications stay private in Nova.
- **Models.** Agents run on Anthropic Opus, with the key in a Secret.

## Phase 8: verify on the local stack, merge, then the cluster

**On kind with the Nebari stack and Tapas**
- The pack installs with Helm, and through ArgoCD if the dev stack runs it.
- Sign-in:
  - the owner's first visit makes them owner;
  - an invited second person binds by email;
  - someone not invited gets the 403 page;
  - someone outside the NebariApp's `groups` never reaches Nova.
- Through the gateway: forms, live updates, and an expired session in a page.
- A pod deleted, and nothing lost. Two replicas serving the same pages.
- Catalogs and requests:
  - a module requested from a local catalog, reviewed and approved, then running on both replicas;
  - a request for a catalog approved;
  - a wheel with a bad hash refused.
- Mongo refuses every pod but Nova's.
- A backup taken, then restored into a scratch database.
- Tapas's chat against Nova's MCP:
  - two people each see their own records;
  - a `people_only` class is withheld;
  - a write is asked about in Tapas, then marked in Nova;
  - a page is kept as a draft.
- A workflow walked with agents on Anthropic.
- Drive: files linked and read, and a step's Drive search, against the fake Google server and then the real
  Workspace once delegation is granted, with two people seeing different results.
- The Phase 7 SBIR month, run end to end.

**Then** merge each branch to main and push. Install on the real Nebari cluster through its GitOps repo, and run the
same checks against the real Keycloak and Workspace, plus:
- Mongo's node drained and replaced, with its data kept;
- a backup landing in the bucket.

## Phase 9: notes for the Nebari and Tapas maintainers (drafted, not filed)

- **Pack spec.** How should an app whose outsiders (a client portal) sign in without Keycloak meet "no own login
  flow"?
- **Tapas.** Can it call a Keycloak-protected MCP server in the same realm by token exchange, instead of a separate
  OAuth client per connector?
- **Tapas.** Apps and agents have no web search.
- **Tapas.** Could an app opt in to receiving the viewer's access token, so it can call other Nebari services as the
  viewer? Today it gets the viewer's name in `X-Tapas-` headers, and its own calls go out as its owner.
- **MongoDB's SSPL licence** in a pack.

## Not in the first cut

- The client portal (see the Phase 9 note), inbound webhooks, and Collabora (WOPI). Each needs a public route and its
  own check. They follow once the first cut is running.
- Publisher signatures on catalogs.
- Nebi environments (Nebi is alpha).
- A public OpenTeams catalog: hosting it, and publishing to it, needs the owner's approval.

## Verification (targeted tests per phase)

- **Phase 1:**
  - new `tests/test_packages.py`: a module built into a wheel and installed into a venv is found by its entry point,
    with the digest unchanged from the folder; `requires` becomes dependencies; the old manifest fields are still
    read;
  - `tests/test_module_workflows.py`, `tests/test_connectors.py`, `tests/test_cli_overlay.py`,
    `tests/test_overlays_dir.py`, `tests/test_pack_upgrade_code.py`.
- **Phase 2:** new `tests/test_catalog.py`, with an index served from a temporary folder on port 0:
  - the list made from metadata alone;
  - request, then review, then approval, for a requester who is and one who isn't a policy owner;
  - two `Hub`s on one database running the same files;
  - refused: an unknown catalog, a hash that doesn't match, a wheel with `..` or a link, an extra dependency,
    approving one's own request, and a catalog request while catalogs are locked.
- **Phase 3:**
  - new `tests/test_gateway_auth.py`, with a test key made by `openssl genrsa` and a JWKS served on port 0: bad
    signature, wrong `iss`/`azp`, expired, an unknown key id fetched again, binding by email, the 403, the first
    owner;
  - `tests/test_csrf.py`, `tests/test_web.py`, `tests/test_rules.py` (owner recovery, anchors, backup);
  - new Mongo-anchor tests;
  - sandbox tests with the boundary forced off.
- **Phase 4:** `helm lint` and `helm template`, with `nebari.enabled` on and off and `mongo.storageClass` set and
  empty; the backup CronJob run once against MinIO on the test bed, and its archive restored.
- **Phase 5:**
  - `tests/test_mcp.py`: Keycloak tokens, the `aud` check, the metadata, `/mcp/all`, a model client denied a
    `people_only` class, its writes marked, the propose tools;
  - `tests/test_keep.py` reworked for the tool;
  - the chat tests removed (`tests/test_chat_*.py`, `test_config_chat.py`, `test_fullchat_join.py`,
    `test_wiki_research.py` where it uses chat);
  - `tests/test_source_agents.py` moved to the core tools.
- **Phase 6:** `tests/test_outside.py`, `tests/test_source_agents.py`, and new `tests/test_drive.py` with a fake
  Google server (like `tests/fake_github.py`) that answers per impersonated person:
  - a link to a file the person can't open is refused;
  - a linked file is read as its linker;
  - a linker who lost access gives a named gap, not an error;
  - a step that names `drive:all` gives its agent the sources tools, searching as the item's person; a step that
    names none gives none;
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

  Then one real month on the local stack.
- **How tests run.** On `scripts/test-mongo.sh` Mongo with the standin model, and only the tests each change needs.
- **End to end:** the Phase 8 walk.

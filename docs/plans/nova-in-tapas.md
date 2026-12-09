# Plan: Nova inside Tapas, as an app on the shared services

Status: planned 2026-12-08, updated the same day; not started; check in after each phase. Written for whoever implements it; read
`AGENTS.md` first.

Line numbers are from Nova main `4304da01` and Tapas main `00de5b8b` (nebari-dev/tapas) on 2026-12-08; find code by
name if the lines have moved.

## Context

The owner was asked to port Nova into Tapas (github.com/nebari-dev/tapas, formerly Javo: binary, Go module and Helm
chart still say `javo`). Tapas runs people's apps behind Keycloak sign-in on Nebari. Nova should become one of those
apps and lean on what Tapas and Nebari already run, instead of carrying its own sign-in, routing and hosting.

**The goal: Nova running as a Tapas app, and the SBIR workflow rebuilt there on real data from every source it can
reach** (SBIR.gov, the web, Google Drive, GitHub, the wiki), in place of the demo's invented topics and pages.

Owner decisions (2026-12-08):

- Nova is a **packaged Tapas app**; **Tapas's source is not changed** (its API, admin-made templates and Helm values
  are fine).
- **MongoDB stays.**
- Use **Tapas's and Nebari's shared services where possible**.
- **Google Drive**: a **live RAG search**, no index and no batch job: when an agent or a chat asks, Nova searches
  Drive **as the person asking** with an **organization-level token held in Tapas**, reads the top files and hands
  the best passages to the model. Google decides what each person can see; nothing from Drive is kept in Nova.
  The Google client is **internal to the Workspace**. (This replaced an earlier batch-indexed design the same day.)
- **The SBIR analyst works from Drive files people link to it**: the key pieces (capability statement, past
  proposals, CVs) are chosen by a person and read whole. **It may also search Drive** during its work, as the person
  the work is for, to find what nobody linked.
- **People**: an **admin adds people** in Nova (matched by email on first visit); nobody else gets in.
- **Web search**: Tapas has none (its connectors are Slack, GitHub, Notion, HubSpot, Gmail, Calendar, Drive), so Nova
  **hosts its own SearXNG** beside MongoDB; Nova's `web_search` already speaks to SearXNG.
- **SBIR agents split**: a **scout** searches the web with only the public topic text; the **analyst** reads Drive,
  the wiki and GitHub, searches only inside the Workspace's Drive, and may only open web addresses. Words from
  private documents never go into a web search.
- **Real OpenTeams values live in the running Nova only** (its database), never in this public repo; the
  `overlays/openteams` example keeps its demo values.
- **Local Tapas first**, with real SBIR.gov, web, GitHub and Google data; then the real cluster.

## Target shape

```
browser ── Tapas gateway (Keycloak sign-in, sharing, X-Tapas-* headers)
              │  only gateway pods may reach app pods; Nova gets its own subdomain
              ▼
        Nova app (admin template `nova`: Nova image, port $PORT=8200, no files kept)
              │                          └──► Google Drive API: linked files as the person who linked them;
              │                                searches as the person asking or the work is for
              ▼
   namespace nova-data: MongoDB (our chart), SearXNG ──► public search engines
     db nova_<app>, db nova_<app>_anchors
              ▲
              └── Tapas Helm value allowNamespaces: [nova-data, <llm-serving ns>]
```

| Shared service | Used for | How (no Tapas source change) |
|---|---|---|
| Keycloak via Tapas sign-in | who the person is | `X-Tapas-Id/-Email/-Name` headers into Nova |
| Tapas sharing | who reaches Nova at all | `PUT /api/workspaces/{name}/sharing` to a group |
| Tapas templates | packaged Nova: pinned image, pull secrets, HTTP readiness | admin `PUT /api/templates/nova` |
| Tapas secrets | Mongo URLs, `NOVA_SECRET`, model keys, Google key, GitHub read token | bound by name to the app |
| Tapas app log view | Nova's stdout logs | built in |
| Cluster persistent disks | Mongo's volume | the cluster's default StorageClass (gp3 EBS on AWS), never Longhorn |
| Nebari llm-serving-pack | in-cluster models (optional) | Nova's `litellm/<model>` provider; its namespace in `allowNamespaces` |
| Anthropic | hosted agents (Opus) | key as a Tapas secret (public internet egress is allowed) |
| SearXNG (ours, in `nova-data`) | web search for the scout agent | Nova's existing `searxng` search provider |

Not usable without Tapas changes, so they become maintainer notes (Phase 7): the model proxy (private agent apps only,
`internal/gateway/apps/apiaccess.go:138`); connectors called from an app (`internal/connectors/caller.go:65`) or
with an organization token; Tapas's backup bucket; a writable home for shared apps (`workspace/plan.go:216`).
Nebari has no shared MongoDB or S3 service, and its Longhorn is not a safe home for the database (Phase 2), so backups
are our own.

**Install requirement (Tapas Helm values):** subdomain app addresses (`<owner>-nova.apps.<domain>`). With the
default path-on-UI-host mode a shared app opens only for its owner (`authz/open.go:47`); subdomain mode also gives
Nova its own origin and no path prefix, so no URL rewriting is needed. If an install can't do subdomains, the
fallback is lane 1E below.

## Phase 1: Nova runs behind Tapas (branch `tapas-app`, parallel lanes in worktrees)

**A. Sign-in from Tapas headers** (`nova/web/server.py`, `nova/hub.py`, `nova/db.py`)
- `NOVA_TRUSTED_HEADERS=tapas` turns it on. Safe because Tapas strips forged `X-Tapas-*` and starts
  `appLogin: Disabled` apps only while its NetworkPolicy is enforced (gateway-only ingress).
- New branch in `App.authenticate` (server.py:428-450) before the cookie: percent-decode the headers; find the member
  by `external_id` = `X-Tapas-Id` (Tapas's stable person name, `<user>-<hash of iss+sub>`). Not found → an
  **invited** member with that email and no `external_id` is bound (recorded on the track). Otherwise a 403
  "ask an admin to add you" page.
- First owner: the deploy command sets `NOVA_TAPAS_OWNER=<owner's Tapas id>`; on a fresh install that visitor is
  created as owner by the installer actor, as `recover_policy_owner` does (hub.py:3701-3731). The second policy owner
  is invited the normal way.
- `external_id` in the members shape (db.py:78), unique partial index (db.py:165), written by `_create_member`
  (hub.py:3251); "invite by email" on the members page uses `add_member` (hub.py:3269).
- Tapas mode turns off `/login`, `/setup`, dev sign-in and passphrases (routes server.py:193-197); `Unauthenticated`
  is a 401. Groups are not used for roles.

**B. No writable disk** (`nova/track.py`, `nova/hub.py`, `nova/cli.py`)
- `hub_secret` (track.py:47-62) must not write `.secret` in Tapas mode; `NOVA_SECRET` comes from a Tapas secret.
  `NOVA_STATE` stays set (to a `/tmp` path) because `Hub(None)` opens a random database (hub.py:275).
- `AnchorStore` (`append`, `lines`, `set_aside`, `exists`) behind `Track` (track.py:109-333): `FileAnchors` (today)
  and `MongoAnchors` in a **separate database** written by an **insert+find-only** Mongo user, so a cut track is still
  detected; `set_aside` becomes an inserted marker, not a rename. CLI paths (cli.py:148-165, 197, 247, 506,
  517-525, 633-670) go through it; `init --force` never drops the anchors database.

**C. Python blocks without the OS sandbox** (`nova/sandbox.py`, `nova/backends.py`)
- Tapas pods drop all capabilities with seccomp RuntimeDefault, so `unshare --user --net` fails and python blocks
  would run unisolated as the server's uid (able to read its secrets via `/proc`). In Tapas mode, refuse python
  blocks when `os_boundary()` (sandbox.py:241-252) has no boundary, with a clear message. List which shipped modules
  use python blocks; check in if any do.

**D. Image** (`Dockerfile`, `nova/cli.py`)
- Any uid (Tapas: 100000-199999, gid 100): app files world-readable, bytecode compiled at build,
  `PYTHONDONTWRITEBYTECODE=1`, no `VOLUME`s or `/state`/`/anchors` dirs, `nova serve` reads `$PORT` (default 8200;
  cli.py:1114). Entrypoint: `nova init --if-new`, then `nova serve --agents`.
- An unauthenticated `/healthz` (if none exists) for the template's HTTP readiness.

**E. Path prefix (fallback only, if the install can't use subdomains)** (`server.py`, `assets.py`,
`office_pages.py`)
- Read `X-Forwarded-Prefix` in Tapas mode. Prefix `X-Redirect` in `make_handler._do` (server.py:5767-5777); Tapas
  already rewrites `Location`. Rewrite root-absolute `href|action|src|formaction` in HTML, `<meta name="nova-root">`
  in the heads (server.py:808, office_pages.py:288), one JS `novaUrl()` used by `call()` (assets.py:4004),
  `NovaChat.ask()` (:6619), raw `fetch`, `pushState` and chat links; strip the prefix where `location.pathname` is
  read (:3622, :7695); drop `Referrer-Policy: no-referrer` (office_pages.py:314), since path mode refuses
  Referer-less fetches.

Not in the first cut, because a Restricted app is reached only with a Tapas session: the client portal, inbound
webhooks, Collabora (WOPI) and outside MCP clients. The route for them (a second, Public portal app on the same
database, and Phase 6 for MCP) is decided after Phase 5.

Check-in after Phase 1.

## Phase 2: the package (`deploy/tapas/` in practice-hub)

- `deploy/tapas/mongo/`: Helm chart for namespace `nova-data`, from `deploy/helm/nova/templates/mongo.yaml`
  (mongo:7.0, one-node rs0), plus keyfile and root user from a generated Secret; readiness by an unauthenticated
  `ping` and `rs.initiate` in an authenticated setup Job (today's probe calls `rs.status()` with no credentials and
  would fail once auth is on); per-app users (readWrite `nova_<app>`; insert+find on `nova_<app>_anchors`);
  NetworkPolicy admitting only Nova's pods (namespace label `javo.nebari.dev/managed=true` and pod label
  `javo.nebari.dev/owner=<owner>`) on 27017; pack metadata.
- **Storage, not Longhorn.** Nebari's Longhorn keeps its replicas on the nodes' own disks, which are deleted with the
  node: a `nic deploy` that rolled the storage nodes lost every Longhorn volume on a real cluster
  (nebari-dev/nebari-infrastructure-core#572, open). Since 2026-11-03 Nebari no longer installs Longhorn on AWS by
  default (#756; a later release removes it there) and makes gp3 EBS the default class. The chart takes
  `storageClassName` (empty: the cluster's default), and `docs/tapas.md` says to pick a class whose disks outlive the
  nodes: gp3 EBS on AWS, the cloud's own disks on GCP and Azure, the provider's CSI class (`hcloud-volumes`) where
  Longhorn is still the default (Hetzner, existing clusters). A gp3 disk stays in one availability zone, so Mongo
  reschedules only inside it; one member is accepted for now.
- **Backups of our own.** A CronJob in `nova-data` runs `mongodump --oplog --gzip --archive` as a `backup`-role user
  (a consistent copy of the replica set, attached files included) and uploads it to a bucket the admin names at
  install (S3 or S3-compatible; credentials in a Secret in `nova-data`), keeping a set number. CSI volume snapshots
  may be added where the cluster has a snapshot class, but the dump is the backup.
- `deploy/tapas/searxng/` (same namespace): SearXNG with the `json` format on (`nova/internet.py` needs it), its
  limiter off, a generated secret key, NetworkPolicy admitting only Nova's pods. `NOVA_SEARCH_URL` (new, read by
  `web_access.config`) means provider `searxng` at that address, so the address is not written into a pack;
  `web_search` is offered only when the provider is `searxng` (`web_access.py:1350`). The app also needs
  `NOVA_ALLOW_INTERNET=1` (`web_access.py:118`), or no agent gets web tools.
- `deploy/tapas/tapas-values.yaml`: Tapas values to add: `networkPolicy.egress.allowNamespaces` (`nova-data`, plus
  the llm-serving namespace if used) and subdomain app addresses.
- `deploy/tapas/nova.template.json`: admin template `nova`: kind `custom`, pinned Nova image (gets platform pull
  secrets), port 8200, `basePath`, `appLogin: Disabled`, `maxSharing: Restricted`, `readinessPath: /healthz`.
- `nova tapas deploy` (new `nova/tapas.py` + subcommand in `cli.py` `main` ~1097): with the owner's Tapas token it
  creates secrets (`POST /api/secrets`: Mongo URLs, `NOVA_SECRET`, the Anthropic key, later the Google key and the
  GitHub read token), the app (`POST /api/workspaces`, template `nova`, env by secret, `idleStopMinutes: 0`,
  `apiAccess: None`, `NOVA_TAPAS_OWNER`, `NOVA_SEARCH_URL`, `NOVA_ALLOW_INTERNET=1`) and sharing (`PUT …/sharing`). With an admin
  token it also writes the template.
  Idempotent; prints the app URL.
- `docs/tapas.md`: install (choosing the storage class), upgrade (template image bump), backups and restore, each
  secret.
- Local test bed: Tapas `deploy/compose` (k3s) with `JAVO_PORT=8090` in its gitignored `.env`, subdomain mode, a
  local registry. Nothing pushed to nebari-dev/tapas; no image published to ghcr.io without asking.

Check-in after Phase 2.

## Phase 3: Google Drive: linked files and live search

**Shared parts**
- **Credential**: a Google service account with domain-wide delegation, scope `drive.readonly` only; key in Tapas
  secret `nova-google`, bound to the app. A Workspace super admin grants the delegation once. Every call
  impersonates a member, so Google applies that person's own access.
- **Signing** the service-account assertion (RS256) without a new dependency: a PKCS#1 v1.5 signer on Python's
  `pow()` with a DER key reader in `nova/integrations/google.py`, tested against `openssl dgst -sign`. Access tokens
  are cached in memory per person until they expire; nothing is stored.
- **`outside.Service`** (`nova/outside.py:115`): per-call bearer token, form-encoded POST, bytes mode with a cap;
  calls still recorded through `hub.outside` (hub.py:1160).
- **Reading a file** (`google.drive_text`): Docs and Slides exported as `text/plain`, Sheets as `text/csv`, PDFs
  through pypdf; other binaries refused in words; a size cap per file. Exported text is cached in process memory by
  file id and modified time (a few minutes, a size cap), never written to Mongo.

**Linked Drive files** (what the SBIR analyst uses)
- A core field type `drive_file` (one or many), usable on any record type and in a pack's editable settings. A person
  pastes Drive links (`docs.google.com/<kind>/d/<id>`, `drive.google.com/file/d/<id>`, `open?id=<id>`); Nova reads
  the file's metadata **as that person** and refuses a file they cannot open. Kept per file: id, name, type, Drive
  link, who linked it and when. No file content is kept.
- A linked file is read **as the person who linked it**: linking a file vouches for its words reaching the agent
  and the people who read its drafts. The link and who made it are on the track. If that person can no longer open
  the file (left the organization, access removed), the agent is told the file could not be read, and the page
  shows "link it again".
- Read live each time an agent's material is gathered, so an edit in Drive shows at the next run; what the agent
  read is recorded with each file's modified time.

**Live search** (chat, document agents, and agents at work on a workflow step)
- A live `drive:` source in `nova/sources.py` (`KINDS` :41, `parse_source` :183, `describe` :566), written
  `drive:all` or `drive:<shared drive id>`. Agents and chat already search and read sources through the
  `sources_search` and `sources_read` tools (:685, :693); for `drive:` specs:
  1. **Retrieve**: `files.list` as the asker with `fullText contains` clauses built from the query's terms
     (`tokens` :92; all terms first, any term if too few hits), `corpora=allDrives`, trashed files left out; the top
     8 files, read with `drive_text`, a time budget per search.
  2. **Rank**: split with `passages` (:130) and score those passages with the same BM25 as `_rank` (:484), worked
     over the fetched passages in memory; merge with indexed record hits in `search` (:522) and return the best,
     each citing the file name and its Drive link.
  3. `sources_read` on a Drive hit reads that file part live, again as the asker.
- **Sources on a workflow step** (generic core): today `sources_search` is a chat extension for document agents
  only (`sources.py:711`). A step may now name sources (`"sources": ["drive:all"]`); an agent doing that step gets
  `sources_search` and `sources_read` over them, beside the step's `internet` tools (`web_access.step_tools` :990).
- **Whose access**: in chat, the person chatting; on a workflow step, the person the item is for (as `readable`
  does for records, :307). A member with no Workspace email gets no Drive results.
- UI: "Google Drive" offered as a source on document agents and in chat; a Drive error shows as a plain note in the
  answer, not a failure.

Check-in after Phase 3.

## Phase 4: the SBIR workflow on real data (`overlays/openteams`, generic core where needed)

Today the SBIR work (`overlays/openteams`: batch, proposal and monthly workflows; `scripts/sbir_*.py`) runs on the
demo's `stand_in` topics and invented company pages, with one `sbir-analyst` limited to `fetch`. The batch walks
`pending` → (`read` / `loaded` from `to-load`) → `drafting` (the analyst drafts the month's review) → `to-keep` →
`under-review` → `closed`. On Tapas it runs on real data:

| Source | What it gives | Read by | How |
|---|---|---|---|
| SBIR.gov public API | the month's real topics | the collect tick | existing `sbir_source.connect` / `sbir_collect`, `stand_in: false` |
| SBIR.gov awards API | past awards on like topics (who won, how much) | scout | the same public client, a new read |
| Agency exports | topics the API lacks | the lead attaches | existing `from_export` path |
| The web (SearXNG) | agency pages, dates, public context | **scout** | `web_search` + `web_fetch` |
| Google Drive | capability statement, past proposals, CVs, past performance | **analyst** | files people link, read whole by the provider; and a Drive search during its step (Phase 3) |
| GitHub | the company's repositories as evidence of past work | **analyst** | GitHub's MCP server, read tools only |
| Nova wiki | the kept company pages | **analyst** | existing `company_pages` provider |

**A. The scout** (new `sbir-scout` agent member, a web agent, `[internet.only]` search + fetch)
- New state `scouting`: the `read` and `loaded` edges go to it instead of `drafting`; the scout works there; a
  `scouted` edge goes on to `drafting`. Built as states and edges like the rest of the batch workflow.
- A new provider (`provider:openteams-sbir-scout`, `sbir_providers.py`) shows it the kept topics' public text only,
  framed as untrusted outside words: never company pages, Drive, GitHub or the month's review.
- It writes one draft note per kept topic (agency links, dates, past awards, related public work). The analyst's
  provider shows the notes framed as outside words; the lead sees them beside the review at `to-keep`.
- Roles and grants mirror the analyst's: no grant on batch or proposal records.

**B. The analyst** (`sbir-analyst`, keeps `fetch`, never searches the web)
- **Drive files people link, not a search.** Two places hold them:
  - `sbir.drive_files` in the editable settings: the organization's standing material (capability statement, CVs,
    past performance), set by a policy owner and given to every review and application.
  - a new `drive_files` field on `SbirProposal`: files for that one application (a past proposal to build on, a
    letter of support), added by the proposal's lead, SME or manager.
- The batch provider shows the settings' files; the topic provider shows the settings' files and the proposal's
  own. Each file is read whole through `drive_text`, as the person who linked it, framed as the company's own
  material with its name and Drive link, beside the wiki's company pages (`sbir_providers.py`, `PAGE_CAP` :12 for
  pages; Drive files get their own caps, about 40,000 characters a file and 150,000 in all). A cut or an unreadable
  file is named in words, so the agent knows what it did not see.
- **Drive search as well.** The analyst's drafting steps (batch review, application) name `"sources": ["drive:all"]`,
  so it can search Drive for what nobody linked, as the person the item is for (the lead for the month's review, the
  proposal's assignee for an application). The search goes to Google inside the Workspace, never to a web search
  engine. Its instructions: start from the linked files, search for the gaps. Every Drive file a draft draws on is
  cited with its link, so the person keeping the draft sees what came in.
- **GitHub through MCP.** The github connector follows pull requests and builds on project management, which this
  organization does not run. Instead, an `[internet.mcp]` entry for GitHub's MCP server (http transport), listing
  only `sbir-analyst` and only its read tools (repository details, file contents, commits; no search tools),
  `auth_env` naming a read-only token held as a Tapas secret. `[internet.only]` gives the analyst `fetch` and
  `mcp:github`, and its drafting steps list both in `internet` (`step_tools` gives a step only what it names). The repositories that count as evidence are named in the `sbir` settings (`repos`).
- Its review and application drafts cite Drive files, repositories and wiki pages.

**C. Real values in the running Nova only**
- **Editable pack settings** (generic core): a pack may mark parts of its organization table as editable by policy
  owners, each checked by a script the pack names and tracked with its old value, as `set_organization` is
  (`nova/hub.py:2760`, `ORGANIZATION_EDITABLE`). `openteams` marks `sbir`, checked by `sbir_config`, so the owner
  sets `stand_in: false` and the real agencies, programs, keywords, lead, space, company pages, Drive files and
  repos on the settings page.
- **Demo-only people** (generic core): installing a pack makes all its members today (`nova/hub.py:1596`), so the
  overlay's seven invented people would join a real install, Sophie as owner. Members gain `"demo": true`, made only
  with `--demo`; `openteams` marks its people that way and keeps its two agents. On a real install an agent whose
  sponsor is a demo person is sponsored by the first owner (`NOVA_TAPAS_OWNER`), and the admin adds the real people
  and gives them the `sbir-*` roles.
- The install is `init --overlay openteams` without `--demo`. The demo install is unchanged.
- **Real company material**: the key Drive files linked in `sbir.drive_files`; wiki company pages written in the
  running Nova where a kept summary helps, named in `sbir.company_pages`. SBIR applications stay private in Nova.
- **Models**: agents on Anthropic Opus, key as a Tapas secret.

Check-in after Phase 4.

## Phase 5: verify on local Tapas, merge, then the cluster

On the k3s Tapas: Mongo chart installed; template and `nova tapas deploy`; the owner's first visit makes them
owner; an invited second user binds by email; an uninvited user gets the 403 page; sharing to a group; forms, chat
and live updates work on the subdomain; an app restart keeps everything; Mongo refuses other users' pods; a backup
is taken and restored into a scratch database; a workflow
walked with agents on Anthropic; Drive files linked and read, and a chat question answered from Drive, against
the fake Google server and then the real Workspace once delegation is granted, with two people seeing different
search results; the Phase 4 SBIR month run
end to end. Then merge `tapas-app` to main and push, and install on the real Nebari cluster: an admin adds the
template and the Tapas Helm values, then `nova tapas deploy` and the same checks against the real Keycloak and Workspace,
plus Mongo's node drained and replaced with its data kept, and a backup landing in the bucket.

## Phase 6 (separate approval): Nova as a Tapas connector

Nova's `/mcp/` registered with `connectors.internalHosts`, accepting Keycloak tokens through
`nova/integrations/keycloak.py` (introspection; map to the member by the Tapas id hash of `iss`+`sub`, not
`preferred_username`), protected-resource metadata at `/.well-known/` (reserved, pack.py:482).

## Phase 7: notes for the Tapas maintainers (drafted, not filed)

Shared apps have no writable volume; no model access for shared apps; apps can't call connectors as the visitor; no
organization-level connector token; no web search for agents; no way into a Restricted app without a Tapas session (portal, webhooks);
seccomp blocks user namespaces for app sandboxes; no MCP tool to create an app; MongoDB's SSPL licence.

## Verification (targeted tests per lane)

- 1A: `tests/test_csrf.py`, `tests/test_web.py`, `tests/test_rules.py` (owner recovery), new `tests/test_tapas_auth.py`.
- 1B: `tests/test_rules.py` anchor/backup cases, `tests/test_cli_overlay.py`, new Mongo-anchor tests.
- 1C: sandbox tests with the boundary forced off.
- 1E (if built): prefix tests on `make_handler` (port 0) and `tests/test_answer_in_browser.py` behind a prefixing proxy.
- Phase 2: `nova tapas deploy` against a fake Tapas API; `helm lint` and `helm template` on the chart, with
  `storageClassName` set and empty; the backup CronJob run once against a local S3 store (MinIO) on the test bed, and
  its archive restored.
- Phase 3: `tests/test_outside.py`, `tests/test_source_agents.py`, new `tests/test_drive.py` with a fake Google
  server (like `tests/fake_github.py`) that answers per impersonated person: a link to a file the person can't open
  is refused; a linked file is read as its linker; a linker who lost access gives a named gap, not an error; chat
  search sees only the asker's files; a step that names `drive:all` gives its agent the sources tools, searching as
  the item's person, and a step that names none gives none. The signer checked against openssl.
- Phase 4: the overlay's SBIR tests with the stand-in topics: the scout's provider shows no company words; the
  analyst has no `web_search` and only the GitHub read tools; the review shows the settings' Drive files and an
  application also its proposal's own (fake Google server), within the caps; the analyst's Drive search runs as the
  lead for a review and as the assignee for an application; editable `sbir` settings are checked and tracked; a non-demo install makes no invented people. Then one
  real month on local Tapas.
- Tests use `scripts/test-mongo.sh` Mongo and the standin model; only the tests each change needs.
- End to end: the Phase 5 walk.

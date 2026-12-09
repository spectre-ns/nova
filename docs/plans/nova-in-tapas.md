# Plan: Nova inside Tapas, as an app on the shared services

Status: planned 2026-12-08, not started; check in after each phase. Written for whoever implements it; read
`AGENTS.md` first.

Line numbers are from Nova main `4304da01` and Tapas main `00de5b8b` (nebari-dev/tapas) on 2026-12-08; find code by
name if the lines have moved.

## Context

The owner was asked to port Nova into Tapas (github.com/nebari-dev/tapas, formerly Javo: binary, Go module and Helm
chart still say `javo`). Tapas runs people's apps behind Keycloak sign-in on Nebari. Nova should become one of those
apps and lean on what Tapas and Nebari already run, instead of carrying its own sign-in, routing and hosting.

Owner decisions (2026-12-08):

- Nova is a **packaged Tapas app**; **Tapas's source is not changed** (its API, admin-made templates and Helm values
  are fine).
- **MongoDB stays.**
- Use **Tapas's and Nebari's shared services where possible**.
- **Google Drive**: indexed by a **batch job** using an **organization-level token held in Tapas**; each indexed
  document keeps its **access profile**, and a person only finds what that profile lets them read. Index
  **everything members can see**. The Google client is **internal to the Workspace**.
- **People**: an **admin adds people** in Nova (matched by email on first visit); nobody else gets in.

## Target shape

```
browser ── Tapas gateway (Keycloak sign-in, sharing, X-Tapas-* headers)
              │  only gateway pods may reach app pods; Nova gets its own subdomain
              ▼
        Nova app (admin template `nova`: Nova image, port $PORT=8200, no files kept)
              │                                       ▲ same owner, same secrets
              ▼                                       │
   namespace nova-data: MongoDB (our chart)     Tapas scheduled job on template `nova`:
     db nova_<app>, db nova_<app>_anchors          `nova drive index` hourly ──► Google APIs
              ▲
              └── Tapas Helm value allowNamespaces: [nova-data, <llm-serving ns>]
```

| Shared service | Used for | How (no Tapas source change) |
|---|---|---|
| Keycloak via Tapas sign-in | who the person is | `X-Tapas-Id/-Email/-Name` headers into Nova |
| Tapas sharing | who reaches Nova at all | `PUT /api/workspaces/{name}/sharing` to a group |
| Tapas templates | packaged Nova: pinned image, pull secrets, HTTP readiness, jobs | admin `PUT /api/templates/nova` |
| Tapas secrets | Mongo URLs, `NOVA_SECRET`, model keys, Google key | bound by name to the app and the jobs |
| Tapas jobs | Drive index batch: schedule, history, logs | `POST /api/jobs` on template `nova` |
| Tapas app log view | Nova's stdout logs | built in |
| Nebari Longhorn backups | Mongo volume backups | Mongo PVC on Longhorn |
| Nebari llm-serving-pack | in-cluster models (optional) | Nova's `litellm/<model>` provider; its namespace in `allowNamespaces` |
| Anthropic | hosted agents (Opus) | key as a Tapas secret (public internet egress is allowed) |

Not usable without Tapas changes, so they become maintainer notes (Phase 6): the model proxy (private agent apps only,
`internal/gateway/apps/apiaccess.go:138`); connectors called from an app (`internal/connectors/caller.go:65`) or
with an organization token; Tapas's backup bucket; a writable home for shared apps (`workspace/plan.go:216`).
Nebari has no shared MongoDB or S3 service.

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
database, and Phase 5 for MCP) is decided after Phase 4.

Check-in after Phase 1.

## Phase 2: the package (`deploy/tapas/` in practice-hub)

- `deploy/tapas/mongo/`: Helm chart for namespace `nova-data`, from `deploy/helm/nova/templates/mongo.yaml`
  (mongo:7.0, one-node rs0), plus keyfile and root user from a generated Secret; readiness by an unauthenticated
  `ping` and `rs.initiate` in an authenticated setup Job (today's probe calls `rs.status()` with no credentials and
  would fail once auth is on); per-app users (readWrite `nova_<app>`; insert+find on `nova_<app>_anchors`);
  NetworkPolicy admitting only Nova's pods (namespace label `javo.nebari.dev/managed=true` and pod label
  `javo.nebari.dev/owner=<owner>`) on 27017; Longhorn storage; pack metadata.
- `deploy/tapas/tapas-values.yaml`: Tapas values to add: `networkPolicy.egress.allowNamespaces` (`nova-data`, plus
  the llm-serving namespace if used) and subdomain app addresses.
- `deploy/tapas/nova.template.json`: admin template `nova`: kind `custom`, pinned Nova image (gets platform pull
  secrets), port 8200, `basePath`, `appLogin: Disabled`, `maxSharing: Restricted`, `readinessPath: /healthz`,
  `jobs.engines: [command]`. If Tapas refuses jobs on an app template, split into `nova` and job-only `nova-jobs`.
- `nova tapas deploy` (new `nova/tapas.py` + subcommand in `cli.py` `main` ~1097): with the owner's Tapas token it
  creates secrets (`POST /api/secrets`), the app (`POST /api/workspaces`, template `nova`, env by secret,
  `idleStopMinutes: 0`, `apiAccess: None`, `NOVA_TAPAS_OWNER`), sharing (`PUT …/sharing`) and the scheduled jobs
  (`POST /api/jobs`; jobs and secrets share the owner). With an admin token it also writes the template.
  Idempotent; prints the app URL.
- `docs/tapas.md`: install, upgrade (template image bump), backups, each secret.
- Local test bed: Tapas `deploy/compose` (k3s) with `JAVO_PORT=8090` in its gitignored `.env`, subdomain mode, a
  local registry. Nothing pushed to nebari-dev/tapas; no image published to ghcr.io without asking.

Check-in after Phase 2.

## Phase 3: Drive index from an organization token

- **Credential**: a Google service account with domain-wide delegation (`drive.readonly`,
  `admin.directory.group.readonly`); key in Tapas secret `nova-google`, bound to the job and the app. A Workspace
  super admin grants the delegation once.
- **Signing** the service-account assertion (RS256) without a new dependency: a PKCS#1 v1.5 signer on Python's
  `pow()` with a DER key reader in `nova/integrations/google.py`, tested against `openssl dgst -sign`. Nothing is
  encrypted at rest, so no cipher is needed.
- **`outside.Service`** (`nova/outside.py:115`): per-call bearer token, form-encoded POST, bytes mode with a cap;
  calls still recorded through `hub.outside` (hub.py:1160).
- **`nova drive index`** (CLI, a Tapas job hourly, `concurrency: Forbid`; also a pack `TICK` for local dev):
  1. For each active member with a Workspace email, impersonate them; first run `files.list`
     (`includeItemsFromAllDrives`), later `changes.list` from a page token kept per member.
  2. Per file, the **access profile** from `permissions.list` (`supportsAllDrives`, inherited shared-drive members
     included): `{users, groups, domains, anyone}`. Trashed files skipped.
  3. Text: Docs/Slides export `text/plain`, Sheets `text/csv`, PDFs through pypdf, size cap, other binaries skipped;
     stored in GridFS by SHA-256 so `index_doc`/`_blocks` (sources.py:403-444) work unchanged.
  4. Groups found in profiles expanded once per run with the Directory API into `drive_groups`.
  5. Deleted files, and files no member can read any more, leave the index.
- **Index model**: source kind `drive:` in `nova/sources.py` (`KINDS` :41, `parse_source` :183, `resolve` :286,
  `describe` :566); `source_docs` gains `drive_id`, `access`, `modified`; new `drive_state` and `drive_groups`; all
  in `SHAPES`/`INDEXES` (`nova/db.py`).
- **Access at answer time** (sources.py's rule kept): `readable()` (:307) passes a `drive:` doc when the person's
  email is in `users` or an expanded group, their domain is in `domains`, or `anyone` is set ("anyone with the link"
  counts as every member). Ranking statistics only over readable docs (`_rank` :484, `search` :522). An agent reads
  with the access of the person its item is for. Before passages are shown, one live `files.get` impersonating the
  asker confirms access (cached 5 minutes).
- UI: a "Google Drive" source for agents and chat (`drive:all` or one shared drive); last run, file count and errors
  on the admin page.

Check-in after Phase 3.

## Phase 4: verify on local Tapas, then merge

On the k3s Tapas: Mongo chart installed; template and `nova tapas deploy`; the owner's first visit makes them
owner; an invited second user binds by email; an uninvited user gets the 403 page; sharing to a group; forms, chat
and live updates work on the subdomain; an app restart keeps everything; Mongo refuses other users' pods; a workflow
walked with agents on Anthropic; the Drive job runs against the fake Google server (the real Workspace once
delegation is granted). Then merge `tapas-app` to main and push.

## Phase 5 (separate approval): Nova as a Tapas connector

Nova's `/mcp/` registered with `connectors.internalHosts`, accepting Keycloak tokens through
`nova/integrations/keycloak.py` (introspection; map to the member by the Tapas id hash of `iss`+`sub`, not
`preferred_username`), protected-resource metadata at `/.well-known/` (reserved, pack.py:482).

## Phase 6: notes for the Tapas maintainers (drafted, not filed)

Shared apps have no writable volume; no model access for shared apps; apps can't call connectors as the visitor; no
organization-level connector token; no way into a Restricted app without a Tapas session (portal, webhooks);
seccomp blocks user namespaces for app sandboxes; no MCP tool to create an app; MongoDB's SSPL licence.

## Verification (targeted tests per lane)

- 1A: `tests/test_csrf.py`, `tests/test_web.py`, `tests/test_rules.py` (owner recovery), new `tests/test_tapas_auth.py`.
- 1B: `tests/test_rules.py` anchor/backup cases, `tests/test_cli_overlay.py`, new Mongo-anchor tests.
- 1C: sandbox tests with the boundary forced off.
- 1E (if built): prefix tests on `make_handler` (port 0) and `tests/test_answer_in_browser.py` behind a prefixing proxy.
- Phase 2: `nova tapas deploy` against a fake Tapas API; `helm lint` and `helm template` on the chart.
- Phase 3: `tests/test_outside.py`, `tests/test_source_agents.py`, new `tests/test_drive_index.py` with a fake
  Google server (like `tests/fake_github.py`); the signer checked against openssl.
- Tests use `scripts/test-mongo.sh` Mongo and the standin model; only the tests each change needs.
- End to end: the Phase 4 walk.

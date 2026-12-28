# Shared runtime operations

This guide covers shared storage, migration, admission controls and operational
deployment. For the owner coding-validation pilot and its evidence limits, see
the [ATLAS manual](../ATLAS_MANUAL.md#owner-isolated-validation-and-coding-measurements).
Agent-run and repository boundaries are summarized in the
[agent runtime reference](engineering/agent_runtime.md).

## Local startup

From the repository root on Windows, `.\start-mammothos.bat` starts the
backend and UI. To start them separately after installing dependencies:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn api_server:app --host 127.0.0.1 --port 8000 --reload
```

In another terminal:

```powershell
Set-Location ui\mad-architecht-command-center
npm run dev
```

The UI normally runs at `http://localhost:5173`. If port 8000 is occupied,
identify the listener and check its owner before stopping anything; the
environment may be shared. The local development-server health check uses
`MAMMOTH_DEV_SERVER_PORT` (default 5173), is a warning rather than a runtime
gate, and is not reported in production.

## Deployment and release gates

The [DigitalOcean workflow](../.github/workflows/deploy-digitalocean.yml) runs
guardrail tests before its deployment job on pushes to `main` and on manual
dispatch. A push-triggered deploy is skipped if required secrets are absent;
manual dispatch instead fails. A successful test job alone does not establish
that deployment occurred. The separate
[release guardrails workflow](../.github/workflows/release-guardrails.yml) runs
on pull requests, pushes to `main`, and manual dispatch. Required branch checks
are configured separately in GitHub; inspect current rules rather than assuming
workflow existence makes a check mandatory.

The production environment requires `DO_HOST`, `DO_USER`, `DO_APP_PATH`,
`DO_DEPLOY_COMMAND`, and either `DO_SSH_PRIVATE_KEY_B64` or
`DO_SSH_PRIVATE_KEY`. Optional settings include `DO_PORT`, `DO_BRANCH`, and
`DO_KNOWN_HOSTS`. Prefer a verified `DO_KNOWN_HOSTS`: without it the workflow
uses `ssh-keyscan`, which alone does not authenticate the host. Keep private
keys in the deployment secret store, never in the repository.

On the configured server, use systemd to restart and inspect the backend:

```bash
sudo systemctl restart mammothos
sudo systemctl status mammothos
sudo journalctl -u mammothos -n 50
```

The deployment script is [scripts/deploy-droplet.sh](../scripts/deploy-droplet.sh).
It validates public Supabase configuration before publishing, installs readers
in the backend environment, and validates its targeted nginx changes. Hashed
assets are published before the HTML entry point; retain prior chunks for tabs
already open. Review disk usage separately rather than purging old chunks during
deployment. Set `MAMMOTH_PYTHON` or `MAMMOTH_NGINX_SITE` when discovery is
ambiguous. For upload limits, storage cutovers and rollback, review the sections
below before changing production.

## Backend layout and audit

`api_server.py` remains the public FastAPI entrypoint. Route fragments in
[`server_routes/`](../server_routes/) execute in its namespace; they are not
standalone router modules. Keep shared helpers in the entrypoint or a real
`mammoth_os` module, and preserve existing imports and monkeypatching.
Operators can inspect `GET /api/audit` or use `GET /api/audit/export` and
Diagnostics > **Export CSV**, subject to backend access checks.

## Free access and beta launch preparation

With authentication enabled, Explorer users receive an operator-configured
daily per-login admission ceiling for covered AI completions. The provisional
default is 50,000 tokens per UTC day; `MAMMOTH_FREE_DAILY_TOKEN_LIMIT` can be
set to a whole number from 0 to 100,000,000. Invalid values fail closed. This
is a product starting point, not a measured cost target or an unlimited-use
promise. Admins, Pro/Enterprise and developer access retain their existing
personal or tenant limits instead of this Explorer limit. A user can set a
lower personal ceiling, but cannot raise or remove the plan ceiling.

The limit applies to leaf calls passing through shared completion admission.
Reservations include estimated input and output allowances; unknown outcomes
retain their reservations, and reported usage can exceed an estimate. Internal
provider SDK retries, embeddings, custom paths and invoices are not separately
covered. It is not a dollar cap. Per-login quotas alone do not prevent repeated
anonymous signups or control deployment-wide spend.

### Guest signup pause and launch prerequisites

The app does not offer guest signup and the authenticated backend rejects
Supabase anonymous user sessions, including previously created sessions.
Changing the old `VITE_ENABLE_GUEST_SIGN_IN` setting does not re-enable guest
access. Existing guest sessions are not automatically signed out or deleted:
signing out can lose access to that account and its data. Operators should
provide support before asking guests to sign out or delete anything.

The backend needs an explicit `is_anonymous` value from Supabase's verified
`get_user` response. If it is absent or invalid, requests fail closed with
`identity_unavailable`; verify SDK/Auth compatibility before deployment.
For staging acceptance, run this candidate backend against the explicitly
identified staging project and use an existing non-anonymous staging test
account to sign in and request `/api/entitlements` with authentication required.
Verify the request succeeds; the guard rejects an anonymous user or a response
without a verified `is_anonymous` value. Never share tokens or credentials.
Also exercise the paused-guest response with a safely provisioned existing
guest only if one is available. Do not enable anonymous signup or create guest
accounts merely for this check. A reachable Auth endpoint or fixture tests
alone do not establish this hosted compatibility. On 2026-12-25, the operator
reported a successful signed-in staging request and owner access against the
local candidate backend; existing-guest rejection and new Supabase key formats
were not verified by that check.

This only protects Mammoth's API, not direct requests to Supabase or other
services. In the Supabase Auth dashboard, **disable anonymous sign-ins** now;
the application cannot change that project setting. Review RLS: anonymous
users use the `authenticated` role, not the `anon` role. Audit existing guest
accounts and stored data; Supabase does not automatically delete them. Do not
perform bulk deletion without an approved retention and erasure process.

Before any future guest launch, independently verify Supabase signup settings,
CAPTCHA integration and server-side validation, appropriate signup rate limits,
RLS, abuse monitoring, storage limits and provider/tenant spending controls.
Test direct Supabase signup attempts and shared-network accessibility, and
document recovery and retention. Email signups can also be abused; the guest
pause is not a general bot, fraud, or spending guarantee. See Supabase's
[anonymous sign-in guidance](https://supabase.com/docs/guides/auth/auth-anonymous).

### Supabase API key migration

Supabase is retiring legacy `anon` and `service_role` keys in early 2027. The
backend requires `supabase>=2.31,<3`, installed in the actual service Python
environment. New installations can use `SUPABASE_PUBLISHABLE_KEY` for public
access and `SUPABASE_SECRET_KEY` for server-only privileged operations. Existing
`SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_KEY` remain
supported, including new-format values in the old variables. Backend client
selection prefers the new secret key, legacy service-role key, generic key, new
publishable key, then legacy anon key. Service-only RPCs require an explicitly
configured secret/service-role variable; a public or generic key alone does not
enable them. Legacy CLI agents keep their existing public-first REST selection.

The browser uses `VITE_SUPABASE_PUBLISHABLE_KEY`, falling back to
`VITE_SUPABASE_ANON_KEY`. Never put a secret or service-role key in any `VITE_`
variable. The deployment preflight rejects new-format secret keys in either
public-key setting and refuses explicitly named frontend secret settings; this
is a guard, not a substitute for protecting the deployment environment.

Migrate one environment at a time: identify the project and its real backend
Python, upgrade its SDK, configure the corresponding new keys in the private
server environment and public frontend build, then restart/rebuild only that
environment. In staging, verify normal login, the fail-closed guest guard and
user/tenant isolation; separately exercise reviewed service-only RPCs with a
staging secret key and disposable staging records. A successful public sign-in
does not verify privileged access or RLS isolation. Recheck all workers,
scripts, integrations and retained builds before retiring legacy credentials.
The standalone `atlas_ingest.py`, `.mammoth/check_supabase.py`, and
`backend/notes_api.py` and `backend/notes_service.py` tools still use legacy
environment-variable names; inventory and update or separately configure any
that are actually deployed before removing those names.
Do not disable old keys or change production until the migration is verified.
See [Supabase's migration guide](https://supabase.com/docs/guides/getting-started/migrating-to-new-api-keys).

Aggregate spending controls are deployment-wide guardrails across users and
accounts, distinct from a per-login token limit. They require a shared,
atomic admission budget for covered calls, conservative reservations with
unknown outcomes retained, alerts and an emergency stop, and provider-side
limits where available. Estimate-based limits are not invoices or a guaranteed
dollar cap; account for uncovered calls, retries, concurrency and provider
billing delays. Current tenant limits do not establish a deployment-wide cap.

Agent Workspace and Mammoth Mind start/chat/continuation APIs require Pro,
developer, admin or explicitly allowlisted beta access; owned run retrieval and
cancellation remain available. ATLAS learning routes continue to use their
existing access and learning controls. Configure server-side beta access with
`MAMMOTH_BETA_TESTER_USER_IDS`; frontend-only
email lists are not authorization. Beta access does not confer host or admin
rights, a paid subscription, or an exemption from the Explorer ceiling.
Existing beta deployments must migrate their allowlists before rollout.

Before public trials or billing, prepare for qualified legal review: document
actual guest/account data, provider subprocessors and retention; verify the
account-erasure process and its exceptions; decide age and educational-use
scope; review trial limits, expiration and data portability; and obtain advice
on applicable privacy, consumer, subscription, renewal, cancellation, refund
and tax obligations for the jurisdictions served. Do not claim compliance or
enable checkout based on this checklist. Billing remains disabled.

## What this release changes

Generic JSON collections (notes, tasks, approvals, activity, audit, feedback,
build log, sales, snapshots, generated-document ownership and eval history)
use a common read/modify/write store. Local saves are locked, atomic and fsynced.
Concurrent disjoint keyed records merge; competing edits are rejected, not
last-write-wins. An unkeyed collection cannot be safely merged and returns a
conflict. A 409 requires reloading and an explicit new decision, never blindly
retrying a side effect. Corrupt records produce 503 without resetting data.
Activity events use a separate atomic append-and-retain operation: local locking
or a fresh bounded CAS computation keeps the latest 250 entries without turning
normal retention contention into a failed workflow. Only the pure event append
is recomputed, never the action that produced it; ordinary edits retain conflicts.

Onboarding, notifications, execution events and account-deletion request records
also use this backend, not direct filesystem overwrites. Disjoint keyed updates
merge while competing record edits fail explicitly. Notifications retain the
latest 1,000 entries and execution events the latest 200 through atomic
append-and-retain; workflow actions are not replayed to retry these writes.
Corrupt/wrong-shaped records are errors, never silently replaced by empty data.
Account export reads the selected backend for these shared collections.
Legacy unkeyed trust metrics also use the selected backend without changing
their payload shape. Their concurrent changes may conflict; telemetry failures
are explicitly logged and do not replay or fail an already-computed response.
Deletion requests remain the existing request/cancellation workflow, not proof
that provider records, backups or every stored copy have been erased.
The legacy scheduled timestamp and grace-days fields are retained for client
compatibility; they do not establish that an erasure job exists or that deletion
will occur on that date. Historical deletion notifications are corrected when
read without rewriting stored records. Operators must separately review and
handle pending requests; this workflow does not provide an erasure receipt.

Legacy approvals commit a unique `executing` claim before running an action.
Only pending approvals execute. A lost worker leaves a retained unknown outcome
that cannot be replayed or discarded automatically. Inspect external evidence
before deciding on a new, separately approved action.

Learner JSON remains local: its existing erasure/recovery locks and fences stay
in place, with added stale-write detection and explicit corruption errors.
It is **not** migrated by selecting the generic shared backend.

## Account-erasure inventory and proposed process

This is a code-based inventory for a future operator-reviewed process, not an
implemented account-wide erasure service, legal opinion, or proof of a deployed
configuration. Review the actual enabled backends and every deployment/backup
before acting. A signed-in user and an ATLAS workspace account are distinct
scopes; shared tenant data cannot be deleted merely because one member leaves.

| Store / data | Current location or backend | Retention and deletion boundary |
| --- | --- | --- |
| Learning sessions, study aids, workspace artifacts and agent history | Per-login local ATLAS state and per-account workspace sidecars (`api_server.py`, `learning_workspace.py`) | Lesson history and study aids are count-bounded (80 and 120); archived outputs are capped at 120 and agent history at 160. These are not age-based erasure. The saved-learning action erases only its stated active-account session/recovery fields. |
| Saved curricula | Per-login local curriculum library (`curriculum_library.py`) | Maximum 20 courses, 2 MB per course. Saved-learning deletion excludes this separate store; enumerate and verify it independently. |
| Learner adaptation | Scoped local learner-model files and ATLAS caches (`learner_model.py`) | The separate confirmed private-adaptation action fences and verifies its stated active-account scope. Legacy/unowned models and content previously generated from adaptation remain outside that receipt. |
| Uploads, extracted sections and indexed reviews | Per-user document library; local SQLite/files or configured PostgreSQL (`documents.py`, `postgres_documents.py`) | Default raw upload quotas are 50 MiB/file, 500 MiB and 200 files per owner. The document delete operation removes the scoped file and associated review; inventory legacy folders and temporary files separately. Quotas are not retention periods. |
| Chat threads | Per-user local files or configured PostgreSQL (`chat_threads.py`) | Shared chat has a 200-active-thread cap and retains deletion tombstones without automatic expiry. Legacy local names are lossy; ownership must be independently established before deleting or migrating. |
| Generated documents | Local generated binaries and ownership index, or configured shared generated-artifact backend | Shared quotas are 50 MiB/file, 2 GiB and 2,000 files per owner; legacy unowned documents require review. Check binary and ownership metadata together. |
| Agent runs, tool events, runtime usage and learning controls | Local run/ledger stores or explicitly configured PostgreSQL backends | Inventory owner-scoped runs, approvals, ledgers and operation records separately. Learning controls retain all unfinished and the latest 100 finished operations; local daily usage older than 31 days is pruned on admission. These limits are not an erasure receipt. |
| Notes, feedback, activity, notifications, deletion requests and other operational JSON | Local or selected shared JSON backend | Filters, per-record ownership and shared/global records require review. Feedback is count-bounded; activity, notifications and execution events use bounded retention. A deletion request records a pending request, not completion. |
| Reusable context, memory, snapshots, repository connections and operator records | In-process RAG context, local memory/snapshot stores, tenant repo sources and configured operational backends | Context expiration does not establish removal from every process or other store. Memory, custodial snapshots, repository metadata and mixed-owner operator records need ownership and retention review; do not erase shared records by assumption. |
| Auth, tenant membership, usage, billing/audit and policy records | Supabase auth and tenant blueprint (`.mammoth/supabase_tenant_auth.sql`), where deployed | Determine actual schema, tenant ownership, legal retention and shared-member effects; blueprint cascades are not evidence that every external or local store was erased. |
| Browser data, provider copies, logs and backups | Browser storage, model/document providers, server logs, exports and deployment backups | Inventory each configured destination, access and retention separately. Existing scoped receipts explicitly do not confirm provider or backup erasure. |

Proposed acceptance before any account-wide delete endpoint or operator tool:

1. Authenticate the requester and establish authoritative login/tenant/account
   ownership, inventory all enabled stores and ambiguous legacy records, and
   identify shared data, legal holds, retention exceptions and subprocessors.
   Do not infer identity from lossy filenames or delete other members' data.
2. Produce an expiring, revision-bound scope preview listing every included,
   excluded, unavailable and uncertain store; require explicit confirmation
   and operator review of ambiguous ownership. Block rather than silently skip.
3. Persist an idempotent deletion job and a durable account-level write fence
   before cancellation/deletion. Stop new writes, handle in-flight provider calls
   honestly, and apply per-store deletion with durable progress and explicit
   partial-failure recovery. Avoid deleting auth identity before ownership and
   shared-tenant handling are resolved.
4. Independently re-read each in-scope active store and issue a narrowly scoped
   receipt only after verified absence. Report retained legal records, unknown
   outcomes, provider copies, backups and restoration controls separately;
   never claim verified erasure of them without evidence.
5. Test cross-user/tenant isolation, concurrent writers, deletion races, partial
   backend failure, repeated execution, process restart, restore from backup,
   legal holds and stale client requests. Have qualified privacy counsel review
   applicable rights, response deadlines and retention before public claims.

## Explicit storage cutover

Defaults remain local. No production migration is automatic.

1. Back up the database and private `.mammoth` directory; stop all writers.
2. Apply `.mammoth/supabase_tenant_auth.sql` only according to the existing
   deployment procedure, then the additive `supabase_runtime_state.sql` and
   `supabase_tenant_admission.sql`. The new operational tables/RPCs deny direct
   `anon`/`authenticated` access. They do not duplicate product tables.
3. Configure `SUPABASE_URL` and `SUPABASE_SECRET_KEY` on the backend only.
   The legacy `SUPABASE_SERVICE_ROLE_KEY` remains supported during migration.
   Never send the service key to a browser or SDK. Select a distinct
   alphanumeric/hyphen/underscore `MAMMOTH_STATE_NAMESPACE` per deployment.
4. For each reviewed generic record, run the explicit import while quiesced:

   ```powershell
   $env:PYTHONPATH="$PWD\src"
   python scripts\migrate_shared_state.py import --key production/notes.json --file .mammoth\notes.json --confirm-quiesced
   ```

   Keys preserve the original path relative to `.mammoth`, prefixed by the
   deployment namespace. Review existing ownership before importing; this tool
   never assigns old operator data to a new tenant. Existing backend records
   are refused, not overwritten.
5. Set `MAMMOTH_STATE_BACKEND=supabase`, then restart through the normal approved
   deployment process. A backend failure is a storage error, not local fallback.
6. Smoke-test authorized read/update/conflict behavior before reopening writes.
   Retain backups. To roll back, stop writers, export each latest backend record
   to a **new private file**, review it, then replace the local copy through the
   normal backup/restore procedure and select `local`. Do not switch to stale
   local files while shared writers remain active.

   ```powershell
   python scripts\migrate_shared_state.py export --key production/notes.json --file C:\private-backup\notes-restored.json
   ```

   Export refuses an existing output file. Keep backup directories private.

## Tenant-wide token and estimated-dollar admission

Set `MAMMOTH_USAGE_BACKEND=supabase` only after the migration and membership
checks pass. This is separate from selecting shared JSON storage. Both backends
are opt-in. The private login-wide ceiling remains additive, using SQLite by
default or the explicitly selected PostgreSQL backend described below.

When admission is not enabled, policy updates return `tenant_admission_disabled`
and `policy_outcome: not_saved` without writing. Usage reads still require
membership. The guard applies per application process, not to privileged
database RPCs; keep worker configuration consistent and do not treat the
selector alone as a rollback control.

An unavailable policy update reports `policy_outcome: unknown` when the write
could not be confirmed, or `saved` if it succeeded but the following usage read
failed. Reload before deciding on another change; do not automatically retry.
The Settings UI also requires a successful reload after any failed policy
request, including a network failure whose write outcome is unknown.
It rejects malformed usage snapshots and responses for another tenant rather
than treating them as successful reloads.

On 2026-12-02, a local test process running the candidate API used real hosted
staging authentication and two disposable tenants. The owner could save a
policy with admission enabled; disabled admission refused both a new and an
existing policy update without changing the saved limit. Anonymous and
cross-tenant requests were denied. An independent exact-ID check confirmed
removal of the test accounts, tenants, memberships, policies, attempts and
tenant audit records. This was not a hosted application deployment, provider
admission test, backup/rollback rehearsal or complete erasure verification.

Settings > Tenant usage controls lists only active memberships. Selecting a
tenant scopes subsequent UI requests with `X-Mammoth-Tenant-ID`; selection is
memory-only and keyed to the authenticated user. SDKs can send the same header.
New run checkpoints bind their tenant so continuation cannot silently charge a
different tenant. Without an explicit selection, exactly one active membership
is required. Owner/admin/member may generate; viewers may read usage only.
Only owners/admins can change limits, and policy changes are audit-logged.

Daily limits use the admission's UTC day. Empty means uncapped; zero blocks new
covered calls. `daily_usd_limit_micros` is an integer: 1 USD = 1,000,000 microUSD.
Reservations serialize at the tenant-policy row before any covered provider
attempt. Unknown/failed/interrupted outcomes retain the full allowance; there
is no automatic reservation expiry or paid replay. Identical settlements are
idempotent; inconsistent repeat settlements are rejected.

### Reviewed price catalog

An operator must populate `public.mammoth_runtime_prices` through the trusted
database administration path with the **exact** provider/model, a version,
source, expiry and integer input/output microUSD-per-million-token rates.
Use current provider documentation and the deployment's actual contract.
No prices are invented or bundled, and tenant members cannot edit prices.

For example, convert a verified input price of `P` USD per million tokens to
`P * 1000000` integer microUSD per million; output uses its own verified rate.
The reservation rounds the combined cost up to the next microUSD. Each attempt
pins the full price record; later catalog updates do not reprice old attempts.
There is deliberately no executable SQL sample containing placeholder prices.

An enabled dollar ceiling blocks missing/expired exact prices and any prior
unpriced admission that day. Uncapped unpriced attempts remain explicitly
unknown, not free. Reported input/output counts settle estimates; total-only
usage keeps at least the reservation and prices larger totals at the higher
rate. Missing/invalid counts retain the reservation. Reported overruns are
stored truthfully and can exceed a limit; future admissions then stop.
Limits cannot cancel or perfectly predict a provider's already-started call.

Coverage is hosted leaf calls through `llm_completion`, including standard
OpenAI/Ollama text adapters. Embeddings, uninstrumented/custom paid services,
provider-SDK internal retries, external SDK usage and invoices are not complete
accounting. Estimated USD is never presented as invoice-verified spend.

## Optional tenant audit read endpoint

`GET /api/runtime/tenant-audit?tenant_id=<uuid>&limit=50` is independently
disabled by default. After human approval, apply the reviewed updated
`.mammoth/supabase_tenant_admission.sql` against the existing tenant-auth schema
and verify its service-role-only function grants in staging. Only then enable
`MAMMOTH_TENANT_AUDIT_ENABLED=1` through the normal approved deployment process,
with authentication required. This flag does not enable shared admission,
shared learner storage, or any other experimental feature.

The function checks active tenant owner/admin membership while holding a
shared membership-row lock through its read. A concurrent revocation or
demotion that holds the row lock is resolved before authorization proceeds.
Platform administrator status alone is not sufficient. This adds an API/RPC
read boundary; it does not change existing direct-database RLS policies.

Acceptance must verify tenant filtering, current membership and revocation,
bounded newest-first results (1-100, default 50), SQL reapplication, and honest
503 errors when storage or response validation fails. The response contract is
`mammoth.tenant-audit.v1`; its coverage is explicitly
`recorded_tenant_events_only_not_all_platform_actions`. Only already-recorded
events are returned; this is not comprehensive audit collection or proof of
release readiness. Treat returned metadata as private tenant data.

To disable the application read surface, remove the flag or set it to `0` and
restart through the approved deployment process. That does not delete records,
revoke privileged database access, or undo the SQL. Database permission
changes require a separate reviewed operator action. Local fixture tests do
not certify hosted deployment, provider configuration, or multi-replica safety.

## Actual-host trusted container acceptance

Dispatch **Owner Container Acceptance** with `target=production`,
`image=configured` (or an explicitly reviewed digest) and
`pull_reviewed_image=false`. The protected production job uses existing
`DO_*` SSH secrets and requires pinned `DO_KNOWN_HOSTS`; it never keyscans.
It does not invoke the deployment command.

Preflight requires a running `mammothos` service, the expected checkout and the
same SSH/live-service UID. It uses the live process's Python and environment
without exposing environment contents. The reviewed branch's trusted acceptance harness is staged only in a temporary
directory and imports the **deployed** executor, using an already-cached reviewed
digest. This allows harness fixes to be tested without deploying runtime code.
No deploy, image pull,
service restart, policy loosening or host fallback occurs.

The `mammoth.hosted-container-evidence.v1` receipt binds the deployed commit,
deployed executor hash, deployed/candidate probe hashes, reviewed image and nested
strict container receipt. A failure or
missing precondition remains `not_verified`; a green runner-only probe cannot
substitute for actual-host evidence. Even a verified trusted-fixture receipt is
not hostile-code, tenant isolation, frontend-executor or production certification.

## Shared run checkpoints and private login admission

Ordinary and recursive runs can now use PostgreSQL checkpoints and dedicated
session advisory leases. Distinct workers coordinate without a shared disk.
A dead worker releases its database-session lease; a worker that loses its
connection cannot silently reconnect and save a late checkpoint. Checkpoint
revisions reject stale writes. Cancellation survives process loss, is writable
from another worker and cannot be undone by an older checkpoint. Retention
does not delete active, approval-pending or currently leased runs.

The private login-wide token ledger also has an optional normalized PostgreSQL
backend. Admission, settlement and limit changes serialize per owner.
Unknown outcomes retain reservations; larger reported totals remain visible.
Its public usage/observed-provider-health contract is unchanged. This does not
add invoice reconciliation or extend paid-path coverage.

### Reviewed migration and rollback

These settings do not migrate existing data. Stop writers and back up the
private directory/database before activation. Do not select an empty backend.

1. Apply `supabase_agent_runs.sql` and `supabase_private_admission.sql` through
   the trusted database administration path. Both are additive, service-only
   tables, with anonymous/authenticated SQL access denied.
2. Set `MAMMOTH_POSTGRES_DSN` privately on the backend, a deployment-specific
   `MAMMOTH_STATE_NAMESPACE`, and `MAMMOTH_POSTGRES_SESSION_MODE=direct`.
   **Direct or session-mode pooling only: never transaction pooling.**
   Install the declared `postgres` package extra (included in server requirements).
3. Inventory each actual user's hashed storage key and its associated owner
   through trusted administration. There is deliberately no reverse ownership
   guess from a directory name. For every reviewed owner, create a private
   runtime backup from their existing run directory and SQLite usage file:

   ```powershell
   python scripts\migrate_runtime_storage.py local-export --user-id REVIEWED_OWNER --runs-dir C:\private\REVIEWED_RUN_FOLDER --ledger-file C:\private\REVIEWED_USAGE.sqlite3 --file C:\private\runtime-backup.json --confirm-quiesced
   python scripts\migrate_runtime_storage.py import --user-id REVIEWED_OWNER --file C:\private\runtime-backup.json --confirm-quiesced
   ```

   Both local paths must exist; missing state is not assumed to be empty.
   The all-or-nothing per-owner import refuses any existing destination state.
   It preserves run revisions, approval/workflow evidence, cancellation,
   limits and all historical/pending/unknown reservations.
4. Export the imported owner into a new private file and compare the payload:

   ```powershell
   python scripts\migrate_runtime_storage.py export --user-id REVIEWED_OWNER --file C:\private\runtime-verified.json --confirm-quiesced
   ```

5. Only after every ownership/import check passes, select
   `MAMMOTH_RUN_BACKEND=postgres` and `MAMMOTH_PRIVATE_USAGE_BACKEND=postgres`,
   then restart through the approved deployment process and smoke-test before
   reopening writes. Either switch can be deferred independently. Database
   failure is explicit; there is no success-shaped local fallback.
6. To roll back after shared writes, stop writers again and export the **latest**
   database snapshot. Restore to new private paths:

   ```powershell
   python scripts\migrate_runtime_storage.py restore-local --user-id REVIEWED_OWNER --file C:\private\runtime-latest.json --runs-dir C:\private\restored-runs --ledger-file C:\private\restored-usage.sqlite3 --confirm-quiesced
   ```

   Outputs must not exist. Verify the restored files, retain both backups,
   then install them into the reviewed owner's original private paths through
   normal backup/restore procedures before selecting `local`. A failed restore
   is not usable state. Never switch onto stale originals.

For read-only production discovery, dispatch **Owner Container Acceptance**
with `target=storage-preflight`. It uses pinned SSH and the live service UID/
checkout, emits only credential-presence booleans and allowlisted backend
labels, and never deploys, connects to the database, migrates or restarts.
Presence of a DSN does not prove database connectivity, privileges or schema
readiness. Without an authorized database administration/session connection,
production migration is blocked; do not improvise a replacement database.

## Shared learning request controls

`MAMMOTH_LEARNING_CONTROLS_BACKEND=postgres` additionally replaces the private
per-login learning-controls SQLite database, after applying the service-only
`supabase_learning_controls.sql`. It uses the same private DSN and deployment
namespace. Default is `local`; invalid settings/database errors never fall back.

Request-count ceilings serialize per owner across workers. Cancellation is
shared across worker/thread safe boundaries, including account-specific
cancellation; it does not cancel an already-sent provider call or refund the
admission. Unknown/running operations remain retained without automatic replay.
The latest 100 finished operations are retained alongside **all** unfinished
operations. The public `mammoth.learning-controls.v1` payload is unchanged.
These counts are still admitted HTTP requests, not tokens or dollars.

Include each reviewed owner's existing controls database in the quiesced runtime
backup using `--learning-controls-file C:\private\REVIEWED_CONTROLS.sqlite3`.
The same import transaction then preserves its limit, daily admission counts,
operation/account ownership, completion evidence and pending cancellations.
Export includes controls when present. For rollback, add
`--learning-controls-file C:\private\restored-controls.sqlite3` to `restore-local`;
it must be a new output path. A backup containing controls cannot be restored
without this explicit path, and an absent controls backup cannot create an empty
policy. Apply all documented schemas before running the combined exporter.
Verify the restored payload before selecting local storage again.

This removes one local-disk component, **not** the learner state/draft/model
erasure and recovery transaction boundary. Their filesystem locks remain
required, so this setting does not authorize independent replicas.

## Shared documents, indexed sections and review checkpoints

`MAMMOTH_DOCUMENT_BACKEND=postgres` replaces document-library SQLite metadata,
raw uploaded binaries, extracted-section JSON and saved indexed-review state
**together**, after applying `supabase_documents.sql`. It uses the same private
DSN and deployment namespace. Every query is owner/namespace-scoped; service-only
SQL permissions and foreign keys enforce document/review identity and cascading
deletion. Nothing is exposed through browser database credentials.

Uploads still stream into bounded private temporary parser input, with the
existing extension, size, extraction and processing-slot limits. Successful
ingestion commits raw bytes, metadata and sections atomically; parser failure
does not consume durable quota. Temporary input is removed before the request
returns. Cross-worker file/byte quotas serialize per owner. The default 50 MiB
file and 500 MiB per-owner raw-storage bounds remain unchanged. Indexed-section
and review API payloads remain unchanged; no filesystem paths are returned.

The initial durable binary store is PostgreSQL `bytea`, not an object-storage
bucket or a claim of unlimited binary scale. It avoids partial cross-system
commits and additional bucket credentials for the existing bounded library.
Database backups/storage capacity now include uploaded bytes and indexed text;
operators must provision/monitor that cost and capacity before activation.
This option does not move generated-artifact binaries or host repositories.

Saved-review quota/create and advance/synthesis claims are transactional.
Unknown/inflight model work stays blocked after restart, never replayed.
Budget changes retain their expected-ceiling check and audit history. Deleting
a document removes its bytes, sections and reviews in one transaction; a late
review save cannot resurrect them.

### Document migration and rollback

Stop **all** upload/review writers and back up the source/database. For every
explicitly reviewed owner, use real source directories (no ownership guessing):

```powershell
python scripts\migrate_document_storage.py local-export --user-id REVIEWED_OWNER --local-dir C:\private\REVIEWED_LIBRARY --legacy-chat-dir C:\private\REVIEWED_CHAT --legacy-atlas-dir C:\private\REVIEWED_ATLAS --backup-dir C:\private\document-backup --confirm-quiesced
python scripts\migrate_document_storage.py import --user-id REVIEWED_OWNER --backup-dir C:\private\document-backup --confirm-quiesced
python scripts\migrate_document_storage.py export --user-id REVIEWED_OWNER --backup-dir C:\private\document-verified --confirm-quiesced
```

Backup outputs must be new directories. Each contains per-file metadata/index/
review JSON, raw binary and SHA-256, with the owner manifest written **last**.
A missing manifest, changed checksum, missing original binary, invalid owner,
duplicate review or exceeded configured quota blocks import rather than
discarding content. Resolve source corruption before migration. Private
backups contain original user content; keep them out of source control/artifacts.
The per-owner import is all-or-nothing and refuses existing documents. Compare
both backups, including hashes and pending-review markers, before selecting
`MAMMOTH_DOCUMENT_BACKEND=postgres` through the approved deployment procedure.

For rollback, stop writers again, export the latest shared state into a new
backup directory and restore into a **new** private library:

```powershell
python scripts\migrate_document_storage.py restore-local --user-id REVIEWED_OWNER --backup-dir C:\private\document-latest --local-dir C:\private\restored-library --confirm-quiesced
```

Only a completed restore has `restore-complete.json`. Verify its re-export
against the latest backup before installing it into the reviewed owner's
original location and selecting `local`. A failed partial restore must never
be activated; existing output directories are never overwritten.

## Shared generated research documents (optional)

`MAMMOTH_GENERATED_ARTIFACT_BACKEND=postgres` stores generated DOCX ownership and
bytes together in private PostgreSQL tables. `local` remains the default.
Apply `.mammoth\supabase_generated_artifacts.sql` through the reviewed SQL
administration channel first. Configure the private `MAMMOTH_POSTGRES_DSN` and
explicit `MAMMOTH_STATE_NAMESPACE`; never put connection values in chat, source,
backup manifests or browser configuration. Invalid/unavailable storage does
not fall back to local downloads.

The generator still writes a private staging file. Publication commits the
bytes before removing that file; downloads on another worker use the database,
not the generator's disk. Staging cleanup failures are logged separately.
Document publication runs before workspace archival. A failed publication keeps
the draft text but removes the download filename and records
`quality.generated_document.status: "failed"` with a stable error code. It does
not replay paid work.

Limits are 50 MiB per file, 2 GiB and 2,000 files per owner. Quotas serialize
across workers; reaching them fails publication without pruning older files.
Identical owner/name/content registration is idempotent. A filename cannot be
overwritten or claimed by another owner, even by an administrator. Downloads
retain signed-in, owner-or-admin access and identical missing/not-owner 404s.
Imported documents without ownership remain admin-only, never auto-assigned.
SQL access is service-only with RLS; browser roles cannot read the tables.
Database backups/capacity must include these `bytea` binaries.

### Generated-document migration and rollback

This is a **namespace-wide** backup containing private documents from multiple
users, including admin-only legacy files. Stop all generator, ownership,
download and other writers during the reviewed cutover. Review the explicit
source directory and authoritative ownership snapshot; do not infer ownership
from filenames. If ownership currently uses shared JSON, first export that
record through the existing shared-state backup procedure; a stale local index
is not an authoritative snapshot.

```powershell
python scripts\migrate_generated_artifacts.py local-export --namespace REVIEWED_NAMESPACE --generated-dir C:\private\generated_docs --owners-file C:\private\generated_doc_owners.json --backup C:\private\generated-before --confirm-quiesced
python scripts\migrate_generated_artifacts.py import --namespace REVIEWED_NAMESPACE --backup C:\private\generated-before --confirm-quiesced
python scripts\migrate_generated_artifacts.py export --namespace REVIEWED_NAMESPACE --backup C:\private\generated-after --confirm-quiesced
```

Outputs must be new private directories. The `mammoth.generated-artifacts-backup.v1`
manifest is written last and records names, owners (or null for admin-only),
sizes and SHA-256 checksums, never credentials. Import validates every binary
and ownership record in a single transaction, refuses nonempty destinations,
and rolls back earlier inserts if any later record fails. Compare the
re-exported manifest and binaries before selecting the PostgreSQL backend.
Backup directories require the same protection as the originals.

For rollback, stop writers, export the latest shared state into a new backup
and restore into a **new** private directory:

```powershell
python scripts\migrate_generated_artifacts.py restore-local --namespace REVIEWED_NAMESPACE --backup C:\private\generated-latest --restore-dir C:\private\generated-restored --confirm-quiesced
```

Only a completed restore has `restore-complete.json`. Verify its re-export
before installing `generated_docs` and `generated_doc_owners.json` into the
reviewed local locations and selecting `local`. Do not activate a partial
restore or merge a rollback into existing files. Missing original binaries or
owner references block migration instead of silently omitting data.

## Shared chat threads (optional)

`MAMMOTH_CHAT_BACKEND=postgres` stores thread metadata and up to 120 messages
together under exact namespace/user/thread identities. Apply
`.mammoth\supabase_chat_threads.sql` first; use the existing private
`MAMMOTH_POSTGRES_DSN` and explicit `MAMMOTH_STATE_NAMESPACE`. `local` remains
the default; invalid/unavailable configuration never falls back to disk.
Legacy local ownership paths still use lossy normalization: do not infer an
owner from their directory names or silently activate shared storage over them.

Thread operations serialize per owner. The active limit is 200 threads; create
fails at the limit rather than silently pruning conversations. Each combined
metadata/message record is limited to 4 MiB of ASCII-escaped JSON. Metadata and
messages commit together. Whole-history replacement checks its pre-generation
revision; run exchanges are keyed by run ID and merge without duplicating
prompts. Renames survive run-exchange writes.

Deletion clears metadata/messages but retains a minimal identity/revision
tombstone. Missing/deleted thread IDs cannot be auto-created by a late model
completion, continuation or restored request. These fences are not message
content, are retained without automatic expiry, and must be included in backup
and rollback capacity planning. This is not a full account-erasure certificate.
Stream completion payloads add `thread_save` (legacy chat) or `chat_save`
(agent-run terminal event) so a generated response can explicitly report a
failed save without replaying paid work. Existing event fields are unchanged.
Global learner-backed chat history still requires its separate migration.

### Chat migration and rollback

Stop chat/run/continuation/deletion writers. Explicitly review the legacy
directory and owner: normalization collisions, unindexed messages or missing
message files block export rather than silently assigning or omitting data.
Supply `--confirm-legacy-owner` only after that review:

```powershell
python scripts\migrate_chat_threads.py local-export --user-id REVIEWED_OWNER --local-dir C:\private\reviewed-chat-owner --backup C:\private\chat-before --confirm-quiesced --confirm-legacy-owner
python scripts\migrate_chat_threads.py import --user-id REVIEWED_OWNER --namespace REVIEWED_NAMESPACE --backup C:\private\chat-before --confirm-quiesced
python scripts\migrate_chat_threads.py export --user-id REVIEWED_OWNER --namespace REVIEWED_NAMESPACE --backup C:\private\chat-after --confirm-quiesced
```

Backups use `mammoth.chat-threads-backup.v1`, a SHA-256 checksum, explicit owner,
revisions and deletion fences; the manifest is written last. Import validates
the full backup before its single transaction and refuses existing records or
fences. Verify re-exported metadata, messages and identities before selecting
the PostgreSQL backend. Local imports assign revision 1; shared re-exports
preserve subsequent revisions.

For rollback, stop writers, export the latest shared state and restore to a new
directory:

```powershell
python scripts\migrate_chat_threads.py restore-local --user-id REVIEWED_OWNER --backup C:\private\chat-latest --local-dir C:\private\chat-restored --confirm-quiesced
```

Only a completed restore has `restore-complete.json`. Verify its re-export
before installing it into the explicitly reviewed legacy owner directory and
selecting `local`. The local reader honors restored `_deleted.json` fences.
Rollback refuses identities that would collide under legacy filename
normalization. Do not activate partial restores or discard fences to bypass a
conflict. Backups contain private conversation content; protect them accordingly.

## Offline learner-source recovery (no activation)

`scripts\backup_learner_source.py` inventories reviewed local learner sources,
backs up one owner's state/drafts/scoped adaptation models, verifies checksums
and record shapes, and restores those records into a **new** directory. It does
not import into PostgreSQL, change the runtime backend, or authorize activation.
Run rehearsals on synthetic fixtures first. No command stops writers for you:
`--confirm-quiesced` is an operator acknowledgment, not a lock or live check.

Independently establish ownership before supplying owner and account IDs.
Legacy owner filenames normalize identifiers and can collide; matching names
or hashes are not proof of ownership. Include independently identified removed
accounts, including accounts no longer in saved state. Orphan model hashes
cannot establish their owner or account.

For a quiesced source directory, a private reviewed inventory file contains
exactly these fields (identifiers below are examples):

```json
{"owners": {"reviewed-owner": ["removed-account"]}, "reviewed_curricula": []}
```

```powershell
$env:PYTHONPATH="$PWD\src"
python scripts\backup_learner_source.py inventory --state-dir C:\private\atlas_state --inventory-file C:\private\reviewed-owners.json --confirm-quiesced
python scripts\backup_learner_source.py backup --user-id REVIEWED_OWNER --state-file C:\private\atlas_state\atlas_state_REVIEWED_OWNER.json --backup C:\private\learner-before --confirm-quiesced
python scripts\backup_learner_source.py verify --user-id REVIEWED_OWNER --backup C:\private\learner-before
python scripts\backup_learner_source.py restore-fresh --user-id REVIEWED_OWNER --backup C:\private\learner-before --restore-dir C:\private\learner-restored
```

Use the actual normalized legacy state filename, not the uppercase placeholder.
Supply additional reviewed accounts with repeated `--account-id` options on
backup. Inventory requires every owner state file to be accounted for and every
existing curriculum filename to be explicitly listed in `reviewed_curricula`.
It rejects owner collisions, unknown state/draft/model files, unclassified
top-level entries, symlinks, controls WAL files and possible interrupted writes.
Recognized lock sidecars are allowed but never prove that writers have stopped.
Existing controls databases are inspected read-only: unknown tables/columns,
unreviewed account IDs and unfinished operations block inventory rather than
being silently omitted. Reconcile such records under a separate reviewed plan;
do not delete them merely to pass this check.

Inventory does **not** create a backup. The per-owner backup preserves unknown
JSON fields, reviewed drafts/models and pending erasure fences. It excludes
separate curricula, controls databases, linked notes, uploads, artifacts,
provider records, prior backups and all other external sources; arrange their
separate reviewed backups. Backup alone cannot discover unattributed model
directories. Neither command establishes complete source coverage or ownership.

Targets must be new private directories. The manifest is written last; a
missing manifest means backup creation is incomplete. Restore rereads and
compares all restored records before writing `restore-complete.json`; a missing
marker means the restore is partial and must not be used. Existing destinations
are never overwritten. These files contain private learner data: configure
filesystem ACLs explicitly on Windows and use operator-approved protected
storage. The SHA-256 checksum is not encryption, a signature, authenticity
verification or an erasure certificate. Local fixture success does not prove
hosted backups, writer quiescence, rollback or multi-replica readiness.

## Experimental learner snapshot primitive (unwired)

`mammoth_os.postgres_learner_bundle.PostgresLearnerBundle` and
`.mammoth/supabase_learner_bundles.sql` provide an isolated-test foundation,
**not a runtime backend or production migration**. No API route, backend
selector or existing learner-file reader uses this primitive. Do not apply
the schema to production or expose raw whole-bundle writes through an endpoint.

The primitive atomically reads/writes `state`, `drafts` and `models` under an
exact, case-sensitive owner and namespace. Revision `0` means no saved row and
permits create-only writes; subsequent writes require the exact saved revision.
Competing writers receive a conflict rather than silently overwriting one
another. Unknown JSON fields are retained; unsupported/lossy JSON and
unavailable storage fail explicitly rather than resetting or falling back.

Only a trusted backend caller may choose the authenticated owner. This class
does not authenticate callers, validate learner-domain records, enforce account
switching/deletion semantics, or provide an erasure receipt. Those transaction
and access boundaries remain required before any runtime integration.

Transactions acquire a shared namespace advisory lock, allowing a future
reviewed migration tool to exclude participating readers/writers with the
matching exclusive lock. This does not stop existing learner/control writers
or establish quiescence. Source ownership, complete backups, fresh-target
restore, hosted acceptance and real rollback remain separate approval gates.
Only disposable PostgreSQL fixtures apply this schema in the test suite.

The experimental `PostgresLearnerTransactions` facade adds active-account
workspace reads and revision-bound draft save/clear operations. It checks the
owner, namespace, current account, owner-bundle revision, draft revision and
exercise identity under a row lock. Save/clear changes only the draft column
and bundle revision; it does not submit work or change state, mastery or models.
Ordinary saves retain unknown draft metadata; explicit clear resets the draft.
Corrupt records and storage failures are errors, never empty recovery success.

The shared workspace helper separates persisted content identity from an
optional `learning_account_epoch` request fence. Existing no-epoch identities
stay compatible. Participating account writers must advance that epoch on
every switch; after returning, saved content survives but old request tokens
do not. The unwired facade's `switch_account` now advances that root-owned
epoch on every actual transition. Switching to the already-active account is
a revision-checked no-op. Known session fields are saved/restored; root fields
take precedence and absent root fields retain the saved session fallback.
Unknown session extensions are retained but never promoted into root state.
The facade additionally scopes lesson telemetry and curriculum-library state
to the account, and clears cached learner model/context/profile/storage fields
instead of trusting caches from the destination session.

`read_active_account` returns only the account ID and owner revision.
`switch_account` and `delete_account` require the exact owner-bundle revision
and current account under the same row lock as draft writes. They write only
the state column and bundle revision. Account collections, canonical IDs and
saved profile metadata must be valid; corrupt data is not normalized or reset.
Account transitions/removals also advance `account_collections_epoch`.

`delete_account` removes the target account metadata and saved session, never
the last account. Removing the active account selects the lexically first
remaining account, without resaving the removed session, and advances the
account request epoch. Removing an inactive account leaves the current session
and request epoch unchanged. **This is account removal, not private-data
erasure**: drafts, models, existing erasure fences and external stores remain
intact. Removal is not authorization to reuse an identity or an erasure receipt.

These methods remain experimental and unwired. Existing API session/cache
field lists are shared without changing the live lists or routing behavior.
Workspace profile/tier flags are not tenant membership or permission to access
the host. No epoch advancement is added to the live account routes.

### Experimental account creation and metadata (unwired)

`read_account_view` returns an allowlisted metadata snapshot and owner revision:
active account, profile display name/email/organization, workspace tier/developer
flags and timestamps. Its session object is empty; saved sessions, drafts,
models, audit history and unknown metadata extensions are never returned.
Corrupt account collections or known metadata fields fail explicitly.

`create_account` and `update_account_metadata` require the exact owner/namespace,
positive revision and active account under the existing bundle row lock. Both
return the new revision and write only state/revision, never drafts or models.
Creation requires a complete string profile and canonical, genuinely new ID.
It refuses IDs already present in accounts, sessions, drafts, models or saved
adaptation-erasure records, including null private records. The trusted caller
must review external sources and historical ownership when selecting an ID;
this primitive neither inventories external stores nor restores deleted users.

New accounts always start as Explorer with developer access disabled. Optional
activation uses the existing switch behavior, clears root learner caches and
atomically requests cancellation for the departing account. Inactive creation
preserves the current session and request epoch. Both creation modes advance
the account-collection epoch, fencing older learning results.

Metadata changes accept only a complete profile, supported workspace tier
and/or actual boolean developer flag. Profile extensions survive updates;
unknown account/state fields and all sessions remain intact. Root and active
account projections, field timestamps, a bounded 250-entry metadata audit and
the collection epoch commit together. Audit entries contain changed field
names, not profile values; action labels and timestamps are backend-supplied.
The account request epoch does not change, but prior collection-bound
operations are stale even if a caller obtains the new revision.

These are trusted backend primitives, not authorization or approval APIs.
Callers still enforce tenant membership, privileged-change checks and required
approvals; workspace flags never grant host access. No routes, backend
selectors, runtime activation or deployment change. Approval-bound
onboarding/reset/erasure and reviewed migration/recovery remain separate gates.

### Experimental coordinated learning operations (unwired)

The separate `.mammoth/supabase_learner_operation_fences.sql` requires both the
learning-controls and learner-bundle schemas. Only disposable tests apply it;
this is not a production migration instruction. Fences are private, immutable
to the service role, and tied to the exact owner/namespace bundle and operation.
They are removed with the corresponding operation during existing finished-
operation retention; unfinished operations are not pruned.

`begin_operation` checks the active account and exact owner revision under the
bundle row lock, then uses the existing PostgreSQL daily request admission
within that same transaction. The count, operation receipt and fence either
all commit or all roll back. Admission does not advance the bundle revision.
Legacy controls and this facade share the same UTC request ceiling; these
counts are not token/dollar billing. A successful admission is not refunded
by later cancellation.

The fence captures the account, account-collection, saved-learning erasure,
adaptation-erasure and reset epochs. Pending adaptation erasure blocks new
admissions and session publication; malformed erasure records fail explicitly.
The API and facade reuse the same pure erasure-record validator.

`read_learning_session` returns only allowlisted lesson/session fields, never
account metadata or cached adaptation. `update_learning_session` requires a
running, unfinished, same-account operation, the unchanged fence and current
owner revision. It locks the operation row before publishing, so a preceding
cancellation or completion prevents the write. Allowed JSON changes/removals
are mirrored into root and active-session state; only the state column and
bundle revision change. Models, drafts, mastery, accounts, profile/cache fields,
approvals and fence epochs cannot be supplied through this method. This is a
trusted backend primitive: callers must still validate authored lesson content,
apply existing comprehension/mastery gates and enforce request access.

Actual account switches and removals now request cancellation for the departing
or removed account in the same transaction as the state change. A same-account
switch cancels nothing. Unrelated owners/accounts are not cancelled, although
an account-collection change invalidates earlier collection-bound results.
Cancellation is cooperative: it cannot undo an already-committed result or
stop an external provider mid-call.

PostgreSQL controls now participate in the bundle namespace migration lock.
This only coordinates participating database callers, not existing local files,
external sources or nonparticipating writers. No automatic replay, idempotent
client retry, provider execution or crash recovery is added; inspect uncertain
operations rather than blindly admitting them again. Legacy `controls.begin`
does not create a learner fence and cannot authorize facade session writes.

### Experimental fenced adaptation and results (unwired)

`save_adaptation` requires the same current revision, active account and live
operation fence. It validates model ownership and strict, lossless JSON, then
changes only the models column and owner revision. Unknown top-level model
extensions must retain their existing values; changing/removing them requires
separate review. Other accounts, drafts and state/cache projections are not
rewritten by this model-only method.

`record_learning_result` computes adaptation with the same pure result helper
used by the existing local `update_learner_model`; the local storage interface,
mastery math, history bounds and pacing rules are unchanged. Its new input
contract requires an explicit boolean `passed` and, when supplied, boolean
`mastery_evidence`. Coverage-only outcomes retain mastery/confidence scores.
Callers still own assessment validity and existing comprehension/mastery gates;
this is not an endpoint for client-authored mastery or model-written readiness.

The result, allowlisted session changes, model and derived model/context/profile/
storage-scope caches commit together under the owner and operation locks.
Root and active-session cache projections match; the authenticated backend
owner determines the storage scope, never a payload user ID. Only state,
models and the owner revision change; drafts and other accounts remain intact.
Invalid proposals, stale operations and storage errors do not partially save.
An absent model may initialize on its first result, but a saved null/corrupt
model fails explicitly rather than being silently replaced.

These are trusted backend primitives, not idempotent retry APIs. They do not
finish the operation automatically or authorize replay after an uncertain
response. No API/SDK route or learner-backend selector uses these methods yet.

### Experimental approval-context, reset and scoped erasure (unwired)

`read_approval_guard` returns the owner revision and a context fence bound to
namespace, authenticated owner, active account and the existing operation
epochs. `update_onboarding` and `reset_learner` require that exact fence and a
current positive revision. Switching away/back, metadata changes, resets and
either erasure invalidate older guards even with a refreshed revision. Pending
adaptation deletion blocks guard issuance and both model mutations.

**A context guard is not human approval or permission.** The domain mutations
below do not authorize a request or automatically permit replay after an
uncertain response. The experimental approval ledger in the next section binds
an operation/payload to this guard, but remains unselected by public routes.

Onboarding reuses the local model's pure normalization/validation helper.
The existing local API and PostgreSQL reset share the same pure progress reset:
mastery, confidence, attempts, streak, errors, outcomes and graph are cleared;
onboarding and unknown model extensions remain. The PostgreSQL reset also
advances workspace/reset epochs, clears active lesson telemetry, resets the
recovery draft with a new content identity, rebuilds caches and cancels tracked
account operations atomically. Only a session reset changes status to `reset`.
Other accounts remain intact. Onboarding updates state/models only; reset
updates state/drafts/models together.

`preview_adaptation_erasure` and `preview_learning_erasure` return scopes and
tokens, never saved private content. Confirmation requires the exact phrase
(`DELETE PRIVATE ADAPTATION` or `DELETE SAVED LEARNING`) and token bound to the
kind, namespace, owner, account, revision and complete saved bundle. A stale
preview cannot be reused with a new revision. Corrupt relevant records fail
explicitly; unknown model extensions block adaptation deletion for review.

Adaptation confirmation deletes only the active private model and root/session
adaptation caches, writes a completed erasure epoch and cancels tracked account
work in one state/model transaction. A pending marker may complete only after
the current model can be safely reviewed. Saved-learning confirmation instead
clears the shared allowlist of lesson/session fields and the active draft,
advances learning/workspace epochs and cancels work in one state/draft
transaction; models, cached model/context and lesson telemetry are retained.
Both return an erasure epoch and new revision. Unknown state/session extensions,
other accounts and each preview's stated external stores remain excluded.
Fresh intentional activity can create new adaptation; stale operations and
guards cannot resurrect deleted data.

Cancellation is cooperative; providers may finish an in-flight call. These are
scoped database receipts, not proof of erasure from files, external sources,
provider records or backups. The shared exclusion policies keep the existing
local API's lists unchanged. No routes, selectors, schema or deployment change.
Remaining gates are runtime integration, reviewed migration, backup/
restore/rollback and hosted acceptance; shared learner mode remains disabled.

### Experimental learner approval execution and API bridge (unselected)

`create_learner_approval`, `read_learner_approvals`, `approve_learner_approval`
and `delete_learner_approval` store owner-scoped requests, completion receipts
and bounded audit entries in the existing learner bundle. Only
`atlas_onboard_update`, `atlas_learner_reset` and `atlas_session_reset` are
accepted. There is no generic agent, filesystem, git or host-operation dispatch.
The facade is a trusted-server primitive, not an authorization service: callers
must authorize creation/approval and supply the authenticated owner's scope.

Creation requires a current revision and two exact, canonically typed context
guards (the supplied guard and the one stored in the request). Requests bind
the operation, target, payload, account, owner and context; subsequent actions
accept only the saved ID, never a replacement operation or payload. Onboarding
payloads contain exactly an onboarding object; reset payloads are empty.
Request/read results are detached copies. Saved null/corrupt approval, audit,
model or relevant draft data fails explicitly rather than initializing empty
state or reporting success.

Approval holds the owner row lock through the canonical onboarding/reset
mutation, cache/draft changes, coordinated cancellation, receipt, audit and
revision commit. It reuses the same in-transaction mutation helpers as direct
guarded writes; it does not nest transactions or execute local helpers.
Concurrent approvals return the same retained receipt without repeating the
effect or audit; approval versus discard has one winner. A database failure
rolls back the effect, receipt, audit and cancellation together. A completed
receipt may be reread after context changes, but never reapplies its action.
Pending requests become unusable after an account roundtrip, metadata edit,
reset or either scoped erasure. Stale pending requests may still be discarded.

There are at most 400 requests/receipts per owner and 400 audit events.
Admission evicts the oldest terminal entry when full, never a pending request;
400 pending requests block new admission until one is resolved. Deduplication
is limited to retained IDs: there is no global exactly-once guarantee,
automatic recreation/retry of missing requests, or receipt for provider work.
Missing, stale, duplicate or already-discarded IDs raise `StateConflict`;
corrupt storage raises `StateUnavailable`.

The private `_create_shared_learner_approval`, `_read_shared_learner_approvals`,
`_approve_shared_learner_record` and `_delete_shared_learner_record` API bridges
derive the owner from authenticated request context, never payload user IDs.
Creation builds the preview server-side, including the account and full
requested onboarding object. Read/approve/discard retain the existing admin
check; this slice does not relax it to membership or ordinary sign-in.
The bridges map invalid requests to HTTP 400, conflicts to 409 and unavailable
storage to 503 without local state, task, activity or execution fallback.
Their durable audit is the scoped bundle audit, not a local operator-task mirror.

**No public route selects these bridges, and environment variables do not
activate them.** Synthetic tests explicitly bind read/approve/discard helpers
to the existing routes to exercise their authorization and owner boundary;
creation is tested through the private bridge under authenticated context.
The default local approval flow and `approval_mode`/`preview_only` behavior
remain unchanged. A future complete learner-runtime selector must coordinate
every writer and safely wire creation, status, controls, sessions and privacy
routes before selecting shared approvals; this is not a partial runtime mode.

Approval history includes reviewed onboarding payloads and is retained audit
history, not private-model storage. Both PostgreSQL deletion previews explicitly
exclude `learner_approval_history`; erasure invalidates pending requests but
does not delete their history. This does not claim complete personal-data
erasure, external backup removal, hosted acceptance or replica readiness.
No schema, production configuration or deployment change is included.

## Replica boundary and verification

This release is **not independent-replica readiness**. Generic JSON RPCs and the
tenant admission ledger coordinate via Postgres, with new optional PostgreSQL
run leases/checkpoints, private login ceilings, learning controls and document
libraries, plus optional generated-document ownership/bytes and chat threads.
Unmigrated global chat history, host-side stores and learner erasure/recovery still need a
single-writer/shared-disk deployment. The request gate refuses
`MAMMOTH_REPLICA_COUNT` values other than `1`; it does not discover undeclared
replicas. Do not autoscale the backend to independent disks yet.

CI's required `shared-postgres` job runs the real migrations in an isolated
PostgreSQL 16 database and tests SQL permissions, concurrent reservations,
unknown costs, settlement and completion wiring. Local equivalent:

```powershell
$env:PYTHONPATH="$PWD\src"
$env:MAMMOTH_TEST_POSTGRES_CONTAINER="your-dedicated-test-container"
$env:MAMMOTH_REQUIRE_POSTGRES_TESTS="1"
python -m pytest tests\test_shared_state_admission.py tests\test_postgres_run_store.py tests\test_postgres_learner_bundle.py tests\test_postgres_learner_transactions.py tests\test_postgres_documents.py tests\test_generated_artifacts.py tests\test_postgres_chat_threads.py -q
```

The named container must be dedicated test infrastructure. Tests create/drop a
random database, never use production, and make no paid provider calls.

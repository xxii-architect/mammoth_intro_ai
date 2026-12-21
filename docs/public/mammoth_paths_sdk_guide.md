# Mammoth Paths Workspace SDK

This guide is published content. The MammothOS Guide (`/guide`) answers from it, so keep it accurate and free of internal details.

## What Mammoth Paths is

Mammoth Paths is the MammothOS **workspace SDK**. It lets developers put the MammothOS workspace inside their own software:

- **Mammoth Mind agent runs**: ask a question, watch the plan, tool calls, and proposed diffs stream in, and approve or reject risky steps.
- **Your repositories**: connect a public GitHub repository and use it as context. Changes come back as a patch and are never pushed.
- **Notes** and the **build log**: personal records stored for your account only.
- **Terminal**: available to the workspace owner only.

The name has two meanings: the file paths in your code, and the path the guide walks with you.

Mammoth Paths is separate from the **Mammoth Mind tutor SDK** (formerly ATLAS FAB), which embeds adaptive lessons and tutoring.

## Packages

- Python: `from mammoth_os import MammothPaths`
- JavaScript: `@mammothos/paths` (no dependencies; works in browsers and Node 18+)

## Privacy model

- Every request is tied to your sign-in. You only ever see your own runs, repositories, notes, and build log.
- No repository selected means no repository context.
- The MammothOS platform repository is never available to customers.
- Notes and the build log need a Pro plan or higher.
- Starting or continuing Mammoth Mind runs requires Pro, developer, admin or
  explicitly approved beta access. Existing owned runs can still be read or
  cancelled after access changes.

## Runtime usage and ceilings

### Optional shared tenant admission

Python `runtime_tenants()`, `tenant_runtime_usage(tenant_id)` and
`set_tenant_runtime_limits(tenant_id, daily_token_limit=..., daily_usd_limit_micros=...)`
match JS `runtimeTenants()`, `tenantRuntimeUsage(tenantId)` and
`setTenantRuntimeLimits(tenantId, { dailyTokenLimit, dailyUsdLimitMicros })`.
The shared response contract is `mammoth.tenant-usage.v1`.
Use an `X-Mammoth-Tenant-ID` client header for covered generation requests when
the caller has multiple active memberships. Membership and policy authority
are checked by the backend; headers never grant access.

USD limits are integer microUSD (1 USD = 1,000,000), or null for uncapped.
Only tenant owners/admins may change them. Private login ceilings remain
additive. Unknown outcomes retain reservations; missing/expired exact prices
block dollar-capped admission. Estimates are not invoices or complete paid-path
metering. Configuration/migration is an operator action, not an SDK action.

### Optional tenant audit reads

Python `tenant_audit(tenant_id, limit=50)` matches JavaScript
`tenantAudit(tenantId, { limit: 50 })`. Both make one read request without
automatic retries. Limits must be whole numbers from 1 through 100. The backend
uses your authenticated identity and the explicit tenant argument; a client
header or supplied user ID never grants access.

This endpoint requires current active owner/admin membership in the requested
tenant, including for platform administrators. Its `mammoth.tenant-audit.v1`
response contains `tenant_id`, newest-first `events`, and
`coverage: recorded_tenant_events_only_not_all_platform_actions`.
These are existing recorded tenant events, not complete platform activity,
billing verification, or proof that an unlisted action did not happen.
An authorized empty result is distinct from an unavailable or denied request.

The endpoint is disabled by default (503). Operators must separately approve
its database function and enable authenticated access; the SDK never changes
configuration. Ordinary members, revoked memberships and non-members receive
403 when enabled; anonymous requests require sign-in. Successful and
handler-generated error responses use `Cache-Control: no-store`.

### Private runtime usage

Python `runtime_usage()` / JavaScript `runtimeUsage()` reads the private
`mammoth.runtime-usage.v1` ledger. `set_runtime_token_limit(100000)` /
`setRuntimeTokenLimit(100000)` sets a UTC daily login-wide admission ceiling;
`0` blocks new covered calls and `None` / `null` removes the personal ceiling.
An Explorer plan ceiling still applies when the personal ceiling is removed.
`plan_daily_token_limit` and `effective_daily_token_limit` identify the plan
and combined limits; `remaining_tokens` reflects the effective limit.
Both methods require your ordinary authenticated backend access.

Reported tokens, unresolved reservations and accounting completeness stay
separate. Unknown outcomes retain capacity; setters do not reset usage or replay
work. This is shared-disk hosted completion admission, not dollars, invoices,
Copilot credits, embeddings, custom paths or authoritative tenant billing.
Local SDK generation outside the hosted request context is not metered by this
ledger. Read-only refreshes do not invoke a model.

## Approvals

Read-only tools run automatically. Anything that would run a command or change something pauses with an approval request. In the SDK you can supply an approval policy, or leave the run paused and decide later.

## Agent Workspace context

Both clients support the same additive run options:

| Python | JavaScript | Purpose |
| --- | --- | --- |
| `surface` | `surface` | `mind` (backend default) or `agent_workspace` |
| `task` | `task` | Server-owned task key, such as `analyze_codebase` |
| `history` | `history` | Conversation objects with `role` and `text` or `message` |
| `attached_file_ids` | `attachedFileIds` | Previously uploaded, caller-accessible document IDs |

```python
result = paths.run(
    "Review this module",
    surface="agent_workspace",
    task="analyze_codebase",
    history=[{"role": "user", "text": "Focus on input validation"}],
    attached_file_ids=["your-uploaded-document-id"],
)
```

```js
const result = await paths.run('Review this module', {
  surface: 'agent_workspace',
  task: 'analyze_codebase',
  history: [{ role: 'user', text: 'Focus on input validation' }],
  attachedFileIds: ['your-uploaded-document-id'],
})
```

Omitted fields leave existing requests unchanged; explicit empty lists remain
empty. Agent Workspace uses the supplied history (last eight turns, up to 800
characters each), not private Mind history, and does not append its exchanges to
Mind threads. A `thread_id` / `threadId` cannot change that boundary. Mind continues
to use server-scoped history. Task keys select server-owned briefs; unknown keys
add no brief. Document IDs and repo selectors are not access grants: the backend
still checks ownership and permissions. No repo option means no repo context.

Python `token_provider` and JavaScript `getToken` are evaluated per request;
refresh tokens in your own authentication layer. Denials retain backend status,
code and payload in `PathsError`, including streamed requests. No automatic
authentication retry or provider retry is introduced by these options.

## Usage metering

Both clients accept a usage hook that reports each call (surface, status, duration) so you can meter usage in your own product.

## JSON response validation

Both clients raise `PathsError` with code `invalid_response` for malformed JSON,
empty successful JSON bodies, wrong object/list containers, or missing/invalid
saved-run envelope fields. Tasks, notes and build-log lists must be arrays of
objects; other JSON methods return objects. Real empty lists and extension
fields are preserved. Run listing/retrieval require `runs`/`run` fields; missing
or null fields do not silently become empty results. Custom transports should
return the documented container, not null or an empty body.

Malformed-body messages do not echo raw upstream text. HTTP/application error
objects retain backend code, status and payload. Usage hooks still report
transport status, not response validity or authoritative billing. These guards
check containers, not all nested domain fields; saved-run recovery and document
reviews add the deeper checks described below. No retries or new permissions
are introduced.

## Stream and saved-run validation

Malformed UTF-8, invalid JSON and non-object SSE data now fail explicitly with
`invalid_stream`; frames are not silently discarded. Valid BOM, comments,
multiline data, CR/LF/CRLF, split chunks and trailing data at EOF are supported.
Ending before a terminal event reports `stream_interrupted`. JavaScript releases
and cancels the reader on exit; Python closes the response on completion/failure.

Events require contract `mammoth.run.v1`, nonblank string `type`, `run_id` and
`ts`, positive safe-integer `seq`, and object `data`. Invalid envelopes or mixed
run IDs/broken sequences report `invalid_event` before callbacks. Unknown event
types and extensions remain supported. A resumed stream can start above one;
subsequent events must be consecutive. Approval/continuation streams must belong
to the requested run. The app uses the same checks. Custom transports must supply
complete envelopes, not rely on coercion/default fields. Timestamp text is not
validated as a calendar date.
Failed streams retain received text and show errors without leaving stale
chat approval/continuation controls active.

Full recovery requires valid envelopes and consecutive history starting at one.
It additionally checks optional plan/diagnostic object arrays, recursive metadata
objects, boolean `can_continue` and string `failure_code`. Invalid saved content
reports `invalid_snapshot`; recovery remains read-only and current saved state
is authoritative. These bounded guards do not validate every nested field,
automatically reconnect/retry, or prove production streaming/proxy behavior.

## Coding routing and planning

Both clients reach the same backend route: the coding lane and
proposal/validation/application goals request a coding-specific provider policy.
The default preference is OpenAI (`gpt-4o-mini` unless configured), with DeepSeek
and then Ollama/local fallback. Operators can prefer DeepSeek for coding with
`MAMMOTH_CODING_LLM_ADAPTER=deepseek`; this is not a tenant privilege or a
client-supplied setting. General/tutor routing is unchanged. Diagnostics report
the provider/model actually used, including fallback, rather than a claimed
quality score.

Repository search accepts an optional exact relative `path`. After two discovery
calls produce source matches, the next coding decision cannot keep searching,
listing or refreshing readiness; it must use the reported evidence or explain
a blocker. This does not auto-select a source file, guarantee a valid patch or
change either execution approval gate.

## Recover and review saved runs

Use Python `paths.recover_run(run_id)` or JavaScript
`paths.recoverRun(runId)` after an interrupted stream. They make one read-only
request, never another model call, continuation or approval. Python returns a
`RunResult` with the saved `snapshot`; JavaScript returns a `RunState`. Current
saved status/approval wins over historical events. JavaScript also exports
`hydrateRun(fullSnapshot)` for custom transports. Use the complete snapshot,
not an event suffix fetched with `after`.

The shared JavaScript reducer ignores duplicate sequence numbers and rejects
cross-run or new out-of-order events. Refresh the full snapshot after an ordering
error. This is explicit recovery, not automatic reconnect or background execution.
All backend ownership, repository access and approval-expiry checks remain.

In the app, **Workspace > Run Review** exposes saved traces, checks, blockers and
branch receipts without action controls. Refresh never spends model credits.
An explicit JSON download may include prompts, source excerpts, arguments and
logs: review it before sharing. Saved runs follow server retention and are not a
permanent archive or independent correctness assessment.

## Private document paging

Python `paths.read_document(file_id, scope="chat", start=0, count=6)` and JS
`client.readDocument(fileId, {scope: 'chat', start: 0, count: 6})` page through
private indexed text. `scope` accepts `chat` or `atlas`; the server enforces
ownership, collection scope and count 1-10. Follow `next_start` until null.
`total_chunks`, `sections[*].chunk_index` and `selection` describe this page,
not model comprehension or full original-file extraction. Retain warnings.
No model runs or automatic retries occur; usage hooks identify `documents`.

Recursive snapshots/events add `budget`, `completed_stages` and `partial_output`.
Actual reported usage remains distinct from hybrid model-text/byte-envelope
allowances or conservative byte fallback. A failed review's saved draft is explicitly unverified; do not infer
completion, auto-continue or raise a budget merely because a draft exists.

### Explicit saved indexed review

Both clients expose create/list/get/advance/delete document review methods:
Python `create_document_review(file_id, goal, scope="chat")`,
`list_document_reviews(file_id, scope="chat")`, `get_document_review(id)`,
`advance_document_review(id, confirm_model_usage=True)` and
`delete_document_review(id)`; JavaScript uses `createDocumentReview`,
`listDocumentReviews`, `getDocumentReview`, `advanceDocumentReview` and
`deleteDocumentReview`, with camelCase `confirmModelUsage: true` and `{scope}`.
Creation is model-free. Each advance explicitly permits up to three section
assessments, never an automatic retry. Allow over 180 seconds of transport time
for a batch, or recover saved state after a gateway timeout before further work.

Envelopes contain `review` or `reviews`. The additive
`mammoth.document-review.v1` record contains indexed coverage, source hash, literal
quotes, model summaries, extraction warnings, reported usage and stop reasons.
The default 64,000 reported-token ceiling spans all batches; it is not renewed on resume.
Unknown inflight outcomes, changed/deleted sources and cap stops block replay.
Reading saved state never spends model credits. Source deletion purges reviews;
explicit review deletion frees the private library's 20-review quota.
Completion is indexed assessment coverage, not original extraction, factual
verification or cross-section synthesis. Ordinary recursive review remains
a separate opt-in workflow.

Both clients guard nested saved-review evidence, not just its JSON container:
identity/file/scope, sequential coverage and source hashes, safe-integer usage,
inflight markers, budget history and hierarchical synthesis/citation lineage.
Malformed evidence raises `PathsError` with `invalid_response` without exposing
raw response content or retrying. Valid empty lists, additive fields, blocked/
active checkpoints and reported usage above the ceiling are retained. The app
shares the JavaScript `validateDocumentReview` guard for its custom transport.
These checks do not authorize access, prove live source freshness, verify facts
or validate every unrelated SDK domain.

On timeout, disconnect or invalid mutation evidence, read the saved review
before considering another explicit batch. A failed HTTP response is not proof
the provider did no work. A separate local loopback acceptance harness exercises
both installed clients over real sockets with an offline scripted model:
timeout during an inflight section, abrupt worker termination, SQLite restart,
GET-only recovery and refusal to replay/unlock unknown work; a known partial
checkpoint resumes only at the next section after explicit confirmation.
This is not production proxy timing, paid-provider, synthesis-disconnect or
general agent SSE restart acceptance. Python's default transport timeout is
120 seconds; set `timeout` above 180 seconds plus overhead when appropriate.
JavaScript embedders control timeouts through their supplied `fetch`.

After assessment completes, call
`synthesize_document_review(id, confirm_model_usage=True)` or
`synthesizeDocumentReview(id, {confirmModelUsage: true})` for each synthesis
batch. Up to three units combine groups of at most eight saved assessments or
intermediate summaries, checkpointing progress in `review.synthesis`. A final
result requires input traversal of every indexed assessment, not silent
truncation. This is lossy summary synthesis, not full-source rereading or verified
entailment. Source-index citations resolve to existing literal quotes. Synthesis
shares review usage and the 180-second batch ceiling; GET remains model-free.

To deliberately permit more future usage, call
`extend_document_review_budget(id, expected_max_tokens=64000, max_tokens=100000,
confirm_budget_extension=True)` or
`extendDocumentReviewBudget(id, {expectedMaxTokens: 64000, maxTokens: 100000,
confirmBudgetExtension: true})`. This audited, model-free operation compares
the current ceiling and permits at most 128,000 reported tokens total. It never
resets usage or triggers another model call. Stale confirmations return 409.
Only known cap stops with no uncertain/invalid call may resume; paid completed
units are not resubmitted. Recursive-run ceilings and tenant billing limits
are separate and unchanged.

## Owner-only isolated validation

### Portable applied-branch export

After separate application approval, Python
`export_owner_branch(id, repo="owner/repo", expected_commit=commit,
confirm_private_export=True)` and JavaScript
`exportOwnerBranch(id, {repo: 'owner/repo', expectedCommit: commit,
confirmPrivateExport: true})` explicitly export private source without a model,
push, merge or import. The route rechecks admin membership, execution ownership
and selected repository access. This remains an owner pilot, not tenant write
permission.

The `export` envelope uses `mammoth.owner-branch-export.v1`: execution/repository,
branch, base and commit, bounded size (8 MiB), SHA-256 and base64 bundle bytes,
`requires_base: true`, `automatic_push: false`. Clients check identity, bounds,
encoding/header and checksum; malformed evidence is `invalid_response`, never
an automatic retry. JS requires Web Crypto in a secure context (Node embedders
must supply Web Crypto if their runtime lacks it); otherwise
`verification_unavailable` is explicit. Python is still stdlib-only.

Python `from mammoth_os.paths import decode_owner_branch_export` returns bytes
from `(receipt, execution_id, expected_commit)`; JS
`await decodeOwnerBranchExport(receipt, {executionId, expectedCommit})` returns
`Uint8Array`. Store downloaded source privately. A checksum is transport
consistency, not a signature, factual check or independent review.

The backend verifies the unchanged applied branch, exactly one approved parent
and the approved tree, then exports only that commit relative to its base.
It preserves your selected checkout/index; the recipient must already have the
base. Use a local Git-capable tool to `git bundle verify` the file, fetch its
explicit branch without force, then compare the imported commit before selecting
it in Desktop and explicitly publishing. GitHub Desktop does not directly import
bundles. Neither SDK executes import commands or grants GitHub write access.
The UI's exact GitHub branch link works only once published and accessible.

The disabled-by-default owner pilot adds matching Python/JS methods:

| Python | JavaScript |
| --- | --- |
| `owner_execution_capabilities(repo)` | `ownerExecutionCapabilities(repo)` |
| `prepare_owner_execution(repo, changes, base_sha=..., profile=...)` | `prepareOwnerExecution(repo, changes, {baseSha, profile})` |
| `get_owner_execution(id)` | `getOwnerExecution(id)` |
| `approve_owner_execution(id, repo=..., approval_digest=...)` | `approveOwnerExecution(id, {repo, approvalDigest})` |
| `cancel_owner_execution(id)` | `cancelOwnerExecution(id)` |
| `apply_owner_execution(id, repo=..., approval_digest=...)` | `applyOwnerExecution(id, {repo, approvalDigest})` |

These preserve backend response objects and meter the `owner_execution` surface.
The backend enforces owner/admin access, explicit repo selection and frozen
approval. Changes accept full text `{path, content}` or small
`{path, edits: [{old, new}]}` objects. Each old string must match once in the
frozen committed base; new files need content. Explicit deletion is
`{path, delete: true}`, without content/edits, for an existing permitted base file.
Empty content empties a file; it does not delete it. Removal appears in the patch,
isolated candidate and separately approved branch. Both clients accept optional
`acceptance` with `expected_behavior` and `regression_tests` arrays when preparing.
Fixed profiles:
`python_unittest`, `python_pytest`, `node_test`, `ui_build`, `ui_component`, `ui_browser`.
The optional frontend profiles need a separately reviewed, locked dependency
image. Build compiles production assets; component checks render the actual
trust row at explicit zero/low/high scores. These checks do not prove browser
interactions, calibrated confidence or general acceptance. Baseline/candidate checks use
committed snapshots in disposable offline Docker containers, not host fallback.
Uncommitted changes are excluded. Patches remain unapplied until a second owner
approval creates a commit on a new local branch; no checkout/index changes,
merge, push or deployment. Use `execution.application.approval_digest` for this
second approval, available only after successful validation without observed
regressions. Its approval expires after 15 minutes. Application returns branch
and commit evidence and refuses to overwrite an existing branch. After an
interruption query the saved execution; do not assume success or retry blindly.
Tenant/paid application is not enabled.
Capabilities expose `isolation.profiles`; frontend profiles additionally compare
the selected committed repository's manifests with the reviewed image.
`isolation.profile_reasons` explains mismatches. Preparation rejects incompatible
base/candidate manifests before an approval is created. The current `ui_*`
profiles target the MammothOS command-center workspace, not arbitrary Next/Vite
apps. Other apps need compatible operator-reviewed validation support; do not
switch repositories or use unrelated tests as a substitute. Generic tool
availability is not a dependency or coverage guarantee. `ui_browser` builds and
runs the declared workspace suites, with behavior evidence separate from build.
Use Python `timeout=420` for synchronous approval and query saved state after
transport failures. Approval expires after 15 minutes; changed HEAD/reused
approval fails. Containers share the host kernel and require reviewed pinned
images with dependencies preinstalled. This is not hostile-code VM isolation.

Run options support Python `completion_goal` / JavaScript `completionGoal`:
`answer`, `proposal`, `validated`, `applied`. The goal is a minimum result,
not permission to bypass approvals. It can rise, never fall. Event and saved-run
`progress` report read ranges/hashes, actual executions/checks, blockers, and
branch/commit evidence. `RunResult.progress` (Python) and result/state `progress`
(JS) expose the latest inventory. Missing evidence ends partial/incomplete,
not a completed coding task; plans and model prose are not verification.

For managed owner goals (`validated` / `applied`), the runtime schedules approvals
from fresh preparation/check receipts rather than model-guessed execution IDs.
Failed checks consume the validation approval. Repair needs a newly prepared
candidate against committed source and fresh approvals; old jobs/digests cannot
be reused. `progress.executions[].failure_excerpts` retains bounded error
excerpts (with truncation flags), even when recent observations are clipped.
This supplies repair evidence; it does not guarantee model repair quality.

`progress.readiness`, when present, records the observed base SHA and available
profiles from this run. It is not a remote sync; a new observation does not
update old approvals. Refreshing HEAD only reads the selected backend checkout.
After a verified owner commit, completion is emitted directly from the saved
application receipt, including branch and commit, without another model action.
Chat/tutor reply confidence is nullable and explicitly `not_assessed` when
uncalibrated; availability and citation count are not correctness probabilities.

The standalone coding benchmark uses fixed independent acceptance tests.
Reference mode only calibrates the harness; `--model` explicitly consumes credits.
Small synthetic measurements never authorize autonomous execution. See the root
README for operator setup, limits and report thresholds.

## Tasks and saved artifacts

Python / JavaScript method pairs:

| Python | JavaScript | Result |
| --- | --- | --- |
| `list_tasks()` | `listTasks()` | Your task array |
| `save_task(task)` | `saveTask(task)` | Saved manual card; run-backed edits return 409 |
| `list_artifacts()` | `listArtifacts()` | Artifact index and category definitions |
| `save_artifact(artifact)` | `saveArtifact(artifact)` | `{status, artifact}` with server-assigned revision |
| `get_artifact_run(id)` | `getArtifactRun(id)` | Associated task and/or client-supplied saved history |
| `delete_artifact(id)` | `deleteArtifact(id)` | Removal result |
| `clear_artifacts()` | `clearArtifacts()` | Clear saved outputs, not curricula/notes/flashcards |

These preserve backend payloads and use the same authentication, errors and
usage hooks as other methods; the `mammoth.paths.v1` contract is unchanged.
Artifacts include recorded `origin`, `lineage`, `quality`, `verification`,
`revision`, and `revisions` (up to ten previous snapshots). Missing repo/base
SHA data stays empty. A base SHA identifies the selected Git ref, not a
clean-working-tree guarantee. Run lookup is read-only, account-scoped, and
returns 404 when unavailable. Recorded checks and saved history do not prove
correctness or confer approval to apply changes.

## Partial work and continuation

A `run.partial` event ends the current stream without declaring success. A
recoverable failed or partial run exposes `can_continue`. Explicitly call
Python `continue_run(run_id)` or JavaScript `continueRun(runId)` to keep working
from its saved evidence and original request. This uses additional model
credits, is limited to two continuations, and rechecks access and approvals.
Neither SDK automatically retries a partial task. Model diagnostics contain
reported finish reason and token usage when available, not a correctness score.

# Agent runtime and repository access

This reference collects the operational agent contracts from the former root
operations guide. The [agent instructions](../../AGENTS.md) define development
invariants; the [platform roadmap](../../PLATFORM_UPGRADE_ROADMAP.md) tracks
open reliability work. User-facing instructions are in the
[Mammoth Mind guide](../public/mammoth_mind_user_guide.md).

## Repository access

`src/mammoth_os/repo_access.py` is the server-side policy. No repository
selected means no repository context. The platform repository is owner/admin
only; other users connect their own public GitHub repositories and select them
by source ID or slug, never a host path. Private repository integration is not
yet enabled. Repository writes are proposals: a local branch and patch, never
an automatic push. Host-executing agents remain privileged, and shared agents
receive server-forced sandbox restrictions.

The repo-source endpoints list, connect, sync, remove and propose changes:
`GET/POST /api/mammoth/repo-sources`,
`POST /api/mammoth/repo-sources/{id}/sync`,
`DELETE /api/mammoth/repo-sources/{id}`, and
`POST /api/mammoth/repo-sources/{id}/propose`.
`POST /api/mammoth/repo-context` is subject to the same policy.
Select a repository before requesting file contents; a precise relative path is
usually more useful than a broad question. Client selection is not authorization.

## Mammoth Mind runs

Agent mode uses the shared `mammoth.run.v1` plan/tool/observe loop in
`src/mammoth_os/agent_loop/`. `POST /api/mammoth/runs` streams events; the run
list, replay, approval, cancellation and explicit continuation endpoints expose
saved evidence. Events include plan updates, short model-written reasoning
summaries, tool calls/results, approval requests, proposed diffs, message
deltas and terminal states. They are not independent proof of correctness.

Tools declare `read`, `network`, `write`, or `exec` tiers. Repository tools
use policy-checked roots and path validation. Writes are proposal-only and
execution requires approval; MCP `git_push` is never offered. Unknown
interrupted outcomes are not automatically replayed. Recover saved evidence
before deciding whether to continue or retry. Saved runs are scoped to their
owner and subject to retention, not a permanent archive. For SDK event and
recovery contracts, see the [Paths guide](../public/mammoth_paths_sdk_guide.md).

Agent Workspace uses the same loop with `surface: "agent_workspace"`, a
server-owned task key and its own supplied history. Conversation history and
earlier results travel as scoped background, not spliced into an agent prompt.
Review tool proposals and approvals; a model's plan tick or prose is not proof
that a check ran. The owner-only isolated validation pilot has separate
validation and application approvals; see the
[ATLAS manual](../../ATLAS_MANUAL.md#owner-isolated-validation-and-coding-measurements).

## MCP, web search and weather

MCP launchers live in `mcp/` and declare admin or tenant access. A configured
launcher is not a healthy connection; a live initialized client in the current
context is required for `connected`. Listing status must not start a server.
The external filesystem bridge is disabled until isolation and path enforcement
are reviewed; do not expose it or the git server to shared agents.

Web search uses `mammoth_os.web_search`, with Brave or Tavily keys kept on the
server. No configured provider means `not_configured`, not invented results.
Relevance and instruction filtering are heuristics, not factual verification.
Weather uses `mammoth_os.weather` and requires an explicitly named location.
Commercial deployments require `OPEN_METEO_API_KEY`; retain the Open-Meteo
attribution with results.

## Source-aware outputs and feedback

Research strips private reasoning into a separate trace, filters and deduplicates
sources, and checks quoted excerpts and labels. `source_linked` means links
were checked, not that claims were independently verified. Insufficient
evidence must remain explicit. Existing-file coding requests need the original
source; generated tests remain `not_run` until actually executed. These checks
do not establish behavioral correctness or authorize patch application.

## OpenAI model retirement planning

As checked on 2026-12-20, OpenAI lists `gpt-4o-mini` and its dated snapshot for
API shutdown on 2027-01-14, with `gpt-6-luna` as the recommended replacement
([deprecation notice](https://developers.openai.com/api/docs/deprecations)).
This affects Mammoth's OpenAI coding preference and OpenAI fallback/default,
including hard-coded legacy CLI calls; it does not itself retire DeepSeek or
Ollama. The runtime can fall back on an explicit provider error code
`model_not_found` as well as certain billing/auth/network errors. This means
the requested model is unavailable, not necessarily retired, and does not
guarantee that a provider or useful fallback will be available.

`gpt-6-luna` is an opt-in candidate, not a validated production migration.
OpenAI's [model page](https://developers.openai.com/api/docs/models/gpt-6-luna)
lists standard short-context input/output pricing of $0.10/$0.50 per million
tokens, versus $0.15/$0.60 for
[gpt-4o-mini](https://developers.openai.com/api/docs/models/gpt-4o-mini).
Cached-input, long-context, reasoning usage and total cost per successful task
differ; these rates do not guarantee lower bills. Availability depends on the
operator's actual project and service tier.

The official OpenAI adapter recognizes the exact `gpt-6-luna` model ID when
explicitly configured: it sends `reasoning_effort="none"`, translates the
existing output allowance to `max_completion_tokens`, and supports strict
decision schemas. The `none` setting preserves the existing temperature
behavior, but does not exercise Luna's reasoning modes. The legacy `main.py`
OpenAI calls now respect `OPENAI_MODEL`, but their health check and warmup use
the provider's default reasoning setting rather than the adapter's `none`.
Custom OpenAI-compatible endpoints do not inherit these model-specific
assumptions. Luna input admission remains the explicitly labeled UTF-8 byte
bound, not a verified tokenizer. The installed OpenAI SDK must support
`reasoning_effort` and `max_completion_tokens`.

Before any production switch: verify project access and settings, then compare
representative outputs, latency, actual usage and cost under a separately
approved paid evaluation. Fixture tests cover request shape, schema decisions,
fallback and admission, but do not establish live model compatibility or
quality. OpenAI's
[migration guidance](https://developers.openai.com/api/docs/guides/latest-model/gpt-6-astra#migration-quickstart)
states that reasoning modes other than `none` do not support `temperature`,
and Chat Completions function calling for Luna requires
`reasoning_effort="none"`. Merely setting `OPENAI_MODEL` is not a verified
migration. Existing defaults, provider routing and deployed configuration
remain unchanged.

On 2026-12-25, a bounded live smoke comparison used the configured OpenAI
credential, the official endpoint and SDK 2.43.0. It sent three synthetic tasks
to each model with retries disabled and a 120-token output cap per call.
The Luna adapter used `reasoning_effort="none"`; the old model used its normal
settings. Both completed a JSON-mode arithmetic check and a short teaching
example. Luna returned the requested single expression in the coding check;
the old model returned a code-fenced assignment instead. These simple checks
are not a representative quality evaluation.

| Model | Input tokens | Output tokens | Observed call times |
| --- | ---: | ---: | --- |
| `gpt-6-luna` | 80 | 64 | 1.78-2.88 seconds |
| `gpt-4o-mini` | 83 | 103 | 0.73-2.63 seconds |

Using the published standard uncached text rates, the six calls estimate
$0.000114 in total, not a verified invoice. This confirms live access for the
credential used and these limited request shapes, not production access,
strict-schema/tool behavior, broader quality, latency or cost per successful
task. A representative evaluation is still required before switching defaults.

Reply ratings are scoped to the signed-in user's stored conversation. The
backend derives excerpts rather than trusting client-supplied text; aggregates
and regression cases are admin-only. Ratings do not automatically change
models, prompts or routing. The offline `mammoth_os.feedback_replay` CLI
supports human review, not automatic grading. See the
[provenance contract](../../PROVENANCE_CONTRACT.md) for the separate trust
metadata contract.

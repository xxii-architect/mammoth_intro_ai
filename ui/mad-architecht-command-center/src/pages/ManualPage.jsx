import {
  AlertTriangle,
  BookOpen,
  Bot,
  CheckCircle2,
  ClipboardList,
  Compass,
  FolderOpen,
  Globe,
  GraduationCap,
  MessageSquare,
  ShieldCheck,
  Terminal,
} from 'lucide-react'
import OnboardingGuide from '../components/OnboardingGuide'

const sectionStyle = {
  padding: 18,
  marginBottom: 16,
  borderRadius: 14,
}

const liveNow = [
  'Runtime reliability: run API approval/continuation streams use cross-process leases and atomic revision-checked checkpoints on shared durable disk. Cancellation survives worker restarts and is cooperative, not an undo/provider stop. Ordinary interrupted runs retain evidence but become non-continuable on saved-state read; unknown model/tool outcomes never automatically replay. Active/approval-pending records are not evicted by recent-run retention.',
  'Observed health: configured keys and discovered agents are not availability proof. Diagnostics and Modules expose timestamped provider completion and explicit agent heartbeat/HTTP/dispatch observations with five-minute freshness. Stale/unknown remain distinct. Refresh performs no paid model probe; one successful call does not prove every model/tool works.',
  'Runtime usage: Settings > Runtime usage controls sets a private login-wide UTC token-admission ceiling across accounts. Empty is uncapped; zero blocks new covered calls. Atomic SQLite reservations prevent concurrent oversubscription. Reported tokens replace allowances; failed/missing/killed-worker outcomes retain reservations and are not automatically retried. Changing limits never resets usage or cancels started calls. Shared completion and standard OpenAI/Ollama text adapters are covered. Embeddings, custom paths, internal provider-SDK retries, local generation outside hosted requests and invoices are not separately covered. Not dollar spend, Copilot credits or authoritative multi-member tenant billing; workers require shared durable disk. Both Paths clients expose matching read/ceiling methods.',
  'Tenant usage: optional Settings > Tenant usage controls uses active backend memberships and owner/admin-only shared UTC token/estimated-USD limits. Select the billing tenant before generating; private login limits remain additive. Dollar-capped calls require exact expiring operator-reviewed prices. Unknown outcomes keep reservations, unknown prices are not free, and policy changes are audited. Estimates are not invoices or full paid-path accounting. Generic shared JSON now merges independent keyed changes and rejects competing edits with 409; reload instead of blindly retrying. Claimed approvals never replay unknown side effects. Independent-replica run/upload/learner storage and production cutover remain separate rollout gates.',
  'ATLAS privacy: Edit learning profile > Learning privacy & costs offers saved-learning JSON with retained conversations, lessons/exercises/cards, owned linked notes, recovery and the actual saved private learner adaptation. The additive learner_adaptation block includes supported onboarding/mastery/confidence/outcome/memory-graph fields, or not_saved with a null model if absent; no default creation or history trimming. Account export includes the same payload. No model calls; other accounts, unsaved tab drafts, uploads, unverified legacy models, unknown learner extension fields, telemetry, Artifacts, Mammoth Mind threads and external copies are excluded. It is not a full archive or atomic concurrent-edit snapshot. Corrupt/foreign storage fails explicitly; exports over 8 MiB are rejected, not shortened. Export does not expand deletion scope. Count windows are not age-based deletion; price estimates remain unavailable. Resets are not wipes and deletion requests are not verified erasure.',
  'ATLAS request controls: Refresh learning request controls to set an optional UTC daily HTTP-request cap, inspect private request records or request cooperative cancellation. Blank means uncapped; zero pauses covered routes. Failed, guarded, gated and cancelled requests count, not tokens/dollars. Non-streaming Learning-panel requests share the cap through the catalog-restricted /api/atlas/agents/run endpoint. General workspace runs, repository/tool-loop runs, Mammoth Mind and SDK/local calls remain outside it; this is not a platform-wide spending guarantee. Cancellation waits for a checked model/save/response boundary, may still incur provider charges and does not undo completed side effects. Preview saved learning deletion, review exclusions and type DELETE SAVED LEARNING to remove the active saved lesson session/recovery with a receipt and stale-write protection. Notes, uploads, saved curricula, learner models/context/mastery, telemetry, other accounts, Artifacts/plans, provider records and backups remain; this is not a full account wipe.',
  'ATLAS reading access: size, spacing and focused mode survive same-tab navigation, not refresh, and clear on signed-in account changes. Headings, code and tables scale with text size. Read and Practice move keyboard focus to content; focused-reading toggles return focus to Reading options. Tab to wide code examples or tables and use arrow keys to inspect overflow. This is not an accessibility certification.',
  'ATLAS mobile: Lesson, Tutor, Agents and Curricula use one compact navigation row. Modules opens a separate browser; Back to lesson preserves the current exercise draft. Read and Practice jump within the lesson. Reading options controls text size, line spacing, focused reading and adaptive exercises; profile setup and lesson outline remain available on demand. Layout changes do not demonstrate mastery or use AI credits.',
  'ATLAS recovery: Workspace saved confirms that the current exercise responses, checklist, unsent tutor message, mode and selected view can recover after refresh alongside saved lesson/chat history. A failed save keeps the local draft and offers Retry save. Competing tabs cannot silently overwrite a newer revision; copy edits before Reload saved workspace. Exercise changes start a new draft and resets clear recovery. Unsaved last keystrokes are not guaranteed after closing the tab.',
  'ATLAS adaptation storage: hosted onboarding, mastery/confidence and memory graphs are isolated by signed-in user and learning account. Unverified shared legacy models and cached adaptation are not imported; legacy files and existing lessons/conversations are preserved. Re-enter starting preferences if needed. Corrupt or foreign records fail explicitly instead of silently resetting. Atomic writes and serialized updates protect saved attempts; evaluation probes use temporary storage. Saved private adaptation is included in learning/Account exports. Reviewed legacy recovery remains pending; export is not verified erasure.',
  'ATLAS adaptation scope review: Learning privacy offers Review private adaptation deletion scope. It reads only the active account private model and returns supported field names and saved record counts, or explicit not_saved; it does not generate a model, import legacy records or reveal concept/goal text. This endpoint remains read-only, with deletion_available false and no cancellation, confirmation token or receipt. Use the separate deletion preview to request erasure. Corrupt records fail explicitly; a failed refresh clears the old review without retry.',
  'ATLAS private adaptation deletion: Preview private adaptation deletion binds the owner, active account, actual model/cache contents and erasure generation. Type DELETE PRIVATE ADAPTATION to erase only the private model and learner model/context/profile/storage caches. Lessons, conversations, drafts, previously generated content, notes, files, other accounts, unverified legacy files, telemetry, audit/usage, provider copies and backups remain. Unknown model extension fields block deletion for review. Tracked account requests receive cooperative cancellation, not a provider stop or refund. Durable pending/complete fences reject older hosted writes/state envelopes and old or unbound learner approvals. Partial deletion blocks hydration/writes until an explicit reviewed retry; read-only review and export remain available with pending_deletion, not a receipt. A receipt requires verification; there is no automatic retry. Success clears profile edits and refreshes adaptation without deleting lesson drafts. Reload other tabs. New deliberate activity may create fresh adaptation. Local SDK storage APIs are unchanged; this is not full account or provider erasure.',
  'ATLAS study help: select lesson text, Explain instructions, or Work on feedback to open an on-demand dialog. Only Ask tutor spends model credits; opening it and drafting source-derived recall cards do not. Help never submits, replaces an exercise or establishes mastery. Feedback-based hints use actual feedback, not an invented diagnosis. Failed or stale requests are explicit and never automatically retried.',
  'Connected study: review before saving linked notes to private Notes (existing Pro/developer access) or cards to lesson flashcards. Saved-item views show lesson/section/quotation/authorship and recorded source links; provenance is not factual verification. Study drafts and pending help survive same-tab page navigation, not browser refresh. Different selected text starts a new draft. Check the destination before retrying an ambiguous save, which can create a duplicate.',
  'Lecture foundation: the authenticated /api/atlas/lecture API and tutor SDK lesson_lecture() expose source-derived transcript sections, stable section IDs and a lesson revision without model calls. This is not an audio player: no voice/provider is configured, all playback times are null, and no microphone permission or mastery change occurs. Playback, narration and lecture commands remain planned.',
  'Page navigation: Agent full results and team previews/follow-ups, Mammoth Mind conversation/composer/repo/attachments, Notes drafts and Build Log form/filter stay in account-scoped memory when you visit another page. Inactive pages stop polling; returning does not rerun agents or approvals. Sign-out/account changes clear this memory. It is not a permanent archive or a guarantee that live streaming continues after leaving; save/export important results. Unsubmitted Notes/Build Log drafts do not survive browser refresh.',
  'Save and export: agent outputs and team runs preserve complete structured snapshots plus readable Markdown in your private Artifacts. Check the saved/failed message; export important results for an independent archive. Existing retention is 120 outputs and ten prior revisions. Snapshots over 4 MB fail explicitly rather than being shortened.',
  'Use Export complete JSON for nested sources, findings and team step outputs; Markdown is the readable export. Mammoth Mind has Save / export output beneath finished replies. View recorded run in Artifacts reopens saved data without running agents. Older text-only artifacts cannot recover previously omitted fields.',
  'Team follow-ups: enter a follow-up beneath a saved result, choose Prepare follow-up plan, review the plan, then explicitly run it. This is a new execution using bounded prior-result context and additional credits, not automatic continuation or approval.',
  'Document access: attached files initially contribute selected excerpts. Agent mode can use document_list, document_search and document_read to inspect more indexed sections, including later pages. Classic chat uses selected excerpts only. Indexed does not mean fully read; extraction limits, OCR-disabled scans and legacy previews remain explicit.',
  'Notes and Build Log now live in Workspace navigation. Notes supports search, edits, full-note exports and deletion confirmation. Build Log exports saved sessions, surfaces failures and derives phase/project summaries from actual entries. A failed ATLAS lesson start preserves the current exercise draft.',
  'Mammoth Mind supports multi-thread chat, file attachments, and repo-aware /guide flows.',
  'ATLAS Tutor now has clear Assistant / Tutor / Build lanes, Monaco lesson editing, and expandable guide cards.',
  'Learning materials can be uploaded into the ATLAS library for lesson-side context and reuse.',
  'Mammoth Mind Agent mode streams a run timeline: plan, short reasoning summaries, tool calls, proposed diffs, and inline Approve / Reject cards. Stop cancels a run at any time.',
  'Incomplete and recoverable failed runs offer Continue task: saved work is retained, access and approvals are rechecked, and additional model credits are used. Up to two continuations are allowed. Model call diagnostics are collapsed inside the run timeline; they are not a correctness guarantee.',
  'Supported OpenAI models use schema-constrained run decisions. Other providers retain validated JSON/text compatibility. The timeline diagnostics identify the protocol; all tools still require valid arguments, authorized context, and applicable approvals.',
  'Coding runs use an explicit provider policy, separate from tutor/general routing: OpenAI first by default, or an operator-configured DeepSeek preference, with cloud-to-local outage fallback. After two discovery calls return source locations, the next coding decision must use evidence instead of more searching/listing/readiness calls. This does not guarantee a correct edit or bypass either execution approval.',
  'The Mammoth Mind pill is in the top-right header, next to notifications. It opens a quick panel with a link to the full Mammoth Mind page.',
  'Mammoth Mind adapts response depth: short and natural for simple asks, structured and thorough when the work calls for it. Runtime health is a color-coded, expandable header pill, and the chat composer has no divider above it.',
  'Rate any Mammoth Mind reply with thumbs up or down (click again to clear). A thumbs-down can add a reason and a note. Owners see totals and the thumbs-down regression cases on Beta Feedback. Ratings are signal only and never retrain the model.',
  'Research output is cleaner. Model reasoning is moved into a separate trace, off-topic and disambiguation sources are filtered out, repeated paragraphs are removed, and cut-off sections are trimmed or retried. Long-form reports include a quality summary.',
  'Market Intel researches products as well as markets: it looks up sources by default, answers from excerpt-linked findings, and separates buying tradeoffs from evidence. Missing sizes, variants or availability stay unknown. Source links are not independent fact verification. Sources and excerpts appear in specialist replies and team-run details.',
  'Brand Voice, Field Ops and Community no longer replace malformed or unavailable model responses with canned success. A failed draft is reported explicitly. Brand Voice shows the finished copy, not just its change summary; operations plans retain weather/hazard handling and Community retains its reward/review policy.',
  'Recursive review is opt-in under Mammoth Mind More chat options. A clean pass normally uses four model-role calls; one revision normally uses seven, before extra tool/repair calls. Credits depend on actual tokens and providers, not a fixed multiplier. The default 64,000-token ceiling is a limit, not an upfront charge.',
  'Lessons now show a manifest (what to know first, sample input, expected output, done-when). Stuck detection suggests one concrete next move. Next checks that the exercise passed, and you can always choose Continue anyway.',
  'Mammoth Paths is the new workspace SDK (Python `MammothPaths`, JS `@mammothos/paths`) for embedding agent runs, your repos, notes, and the build log in other software. The tutor SDK is now called Mammoth Mind (formerly ATLAS FAB).',
  'Both workspace SDK clients accept surface, task, conversation history and uploaded-document IDs on runs. Agent Workspace uses bounded supplied history, not private Mind history, and does not save into Mind threads. Document/repo access remains server-enforced; omitting a repo adds no repo context. Tokens are resolved per request, and backend error status/code/payload are retained without automatic retries.',
  'Notes and the build log are now private to each account and enforced on the server for Pro tier and above.',
  'Release readiness now includes fail-closed health and eval gates, so weak runtime or missing eval data blocks green status.',
  'Pull requests now run a separate Chromium workspace interaction check alongside build/type and SDK checks. All four fixture-backed workspace suites must pass without skips, expected failures or retries. CI retains browser reports and failure traces for seven days. This is not a production-auth/provider test; repository branch protection must require the check to block merges.',
  'Python Paths has a separate pinned-tool correctness lint and strict package type gate. Both workspace clients now reject malformed JSON, wrong containers and missing run envelopes instead of producing empty defaults; valid empty lists and extensions remain intact. Nested domain fields and external implementation bodies remain explicit boundaries. Repository-wide legacy diagnostics remain non-blocking; branch rules must require the new check to block merges.',
  'Paths and the app now reject malformed UTF-8/SSE data, invalid run envelopes and mixed-run or broken live sequences before callbacks. Resumed streams may start above one; approval and continuation must match the requested run. Saved recovery checks full histories and metadata without executing work. Unknown event types/extensions remain supported; these are bounded checks, not complete nested schemas or automatic reconnect/retry.',
  'Owner validation now checks frontend profile compatibility against the selected committed repository and reviewed image manifests before preparing approval. The current ui_* profiles target the MammothOS command-center workspace, not arbitrary Next/Vite apps; incompatibility reasons are shown explicitly. Owner proposals can explicitly delete existing permitted base files with delete:true, previewed and validated before separate local-branch approval. Empty content is not deletion. No dependency installation, host execution or approval bypass is added.',
  'Legacy sandbox CI now records verified, failed or not_verified Docker smoke evidence without executing a host fallback. Infrastructure diagnostics may remain unverified; observed smoke or hardening failures fail the job. Artifacts and summaries distinguish collection from verification. This is not owner-image or production isolation acceptance, and seccomp suggestions require manual review.',
  'File previews offer sequential browsing and explicit saved indexed-section reviews. Create a review without model calls, then each paid next-batch click assesses up to three sections and saves source-linked quotes/summaries. After assessment, separately confirmed synthesis combines groups of at most eight saved inputs, up to three units per batch, checkpointing summaries/citations until all indexed assessments are traversed. Summaries are lossy, not full-source rereads or factual verification. Reopening only reads saved state. The default 64,000 reported-token ceiling spans assessment and synthesis; each batch has a 180-second ceiling. An audited, model-free confirmation can raise the total to 128,000 without resetting usage or unlocking uncertain calls. Paid batches still require separate clicks; ordinary recursive-run ceilings are unchanged. Admission uses local tokenizer text counts with conservative envelope/schema allowances for supported official models, otherwise a labeled byte bound; exact server counts remain provider-owned.',
  'The downloadable MammothOS Feature Handbook explains what features are for and when to avoid them. The Guide reads bundled public docs for each question and receives a content fingerprint plus timestamped caller-filtered capability metadata. Configured availability is not verified health; anonymous callers get public docs only. Updated source/docs must be deployed to reach a running server. The Guide does not automatically sync the platform repository or expose private operator diagnostics.',
  'Usage warnings are now surfaced through the billing usage endpoint when tenants approach limits.',
]

const surfaceMap = [
  {
    page: 'chat',
    label: 'Mammoth Mind',
    icon: MessageSquare,
    accent: 'var(--photon)',
    purpose: 'Agent-mode runs with visible tool traces and approvals, plus repo-aware chat, /guide walkthroughs, threads, and attachments. Toggle Agent / Classic in the chat toolbar; type / (or press the sparkle button in the composer) for slash commands and templates; repo context and run details live under the ⋯ menu.',
    useWhen: 'You want code-grounded explanations, planning help, or workflow support across the product.',
    avoid: 'Using vague messages with no target file, goal, or repo context.',
  },
  {
    page: 'atlas',
    label: 'ATLAS Tutor',
    icon: GraduationCap,
    accent: 'var(--mm-color-agent-default)',
    purpose: 'Adaptive tutoring, practice loops, learner memory, and exercise feedback.',
    useWhen: 'You need lesson flow, coaching, recap/quiz/review, or guided coding practice.',
    avoid: 'Expecting Tutor mode to dump direct answers for active exercises.',
  },
  {
    page: 'agent',
    label: 'Agent',
    icon: Bot,
    accent: 'var(--mm-color-agent-default)',
    purpose: 'Chat with a specific agent, hand off with @agent, or run a Team run: preview the plan, pick steps, and get one synthesized answer. Pick a repository in the Coding agent header and it reads your real files and proposes diffs (nothing is applied or pushed). On a phone, swipe the agent chips at the top to switch agents. The Changes button in the header (badge = waiting file-change previews) opens Pending Approvals and Rollback Snapshots; History & memory opens run history, autonomous runs and workspace memory. Traces and plan progress appear inline on each run.',
    useWhen: 'You want a specialist (research, coding, reflection, audit) to keep context across turns, or several agents to build on each other.',
    avoid: 'Running broad mutation-heavy prompts without scope, constraints, or verification criteria. The classic console is still under Advanced.',
  },
  {
    page: 'terminal',
    label: 'Terminal',
    icon: Terminal,
    accent: 'var(--mm-color-system-default)',
    purpose: 'Direct command execution for deterministic inspection and validation.',
    useWhen: 'You already know the exact command you need to run and want raw output.',
    avoid: 'Treating Terminal like a brainstorming surface instead of an execution surface.',
  },
]

const laneGuide = [
  {
    title: 'ATLAS Assistant',
    detail: 'Use for /guide, architecture help, repo-aware walkthroughs, and broader thinking. This is the least restrictive chat lane.',
  },
  {
    title: 'ATLAS Tutor',
    detail: 'Use for explanations, hints, recap, reflection, and anti-cheat-safe coaching during an active lesson.',
  },
  {
    title: 'ATLAS Build',
    detail: 'Use for worked examples, implementation thinking, and lesson-adjacent building help while staying learning-aware.',
  },
]

const promptPatterns = [
  {
    title: 'Code-grounded walkthrough',
    surface: 'Mammoth Mind Assistant',
    prompt: '/guide walk me through how atlas_chat handles assistant, tutor, and build modes',
  },
  {
    title: 'Repo-aware debugging',
    surface: 'Mammoth Mind Assistant',
    prompt: 'Look at api_server.py and explain why this route is returning a 422.',
  },
  {
    title: 'Lesson coaching',
    surface: 'ATLAS Tutor',
    prompt: 'I am stuck on this exercise. Tell me the likely misunderstanding, then give me the smallest next step.',
  },
  {
    title: 'Build-oriented practice',
    surface: 'ATLAS Build',
    prompt: 'Show me how to structure this solution, but stop short of giving me the full final answer.',
  },
  {
    title: 'Safe execution request',
    surface: 'Agent',
    prompt: 'Plan and execute a fix for the chat sidebar bug. Keep changes minimal, preserve behavior, and verify with the smallest relevant build/test.',
  },
]

const repoContextRules = [
  {
    title: 'Set your learning profile, then review and start a course',
    body: 'ATLAS onboarding lets you choose beginner through expert study, pacing, learning preference, goals, and focus areas; you can defer or edit it. Pacing is not mastery. The Curriculum learning agent shows modules and lesson content: review, Save to my curricula, then Start this curriculum. My curricula stores your private snapshots. Starting begins at lesson one and replaces the active course; continue the current course through Lesson & practice. Draft courses can be saved or exported but cannot start until authored content passes the shared checks. These checks do not verify factual accuracy or confer certification. Written practice uses lesson-grounded rubric feedback when available; coverage-only fallback feedback does not increase mastery. Profile changes apply to new teaching/exercises, not silent rewrites of existing content.',
  },
  {
    title: 'ATLAS is one learning workspace',
    body: 'Lesson & practice brings lesson content, exercises, and corrections into the main field. Consult ATLAS Tutor beside the lesson on desktop, or switch views on mobile. Learning agents includes Tutor, Curriculum, Research, Reflection, Coding, and Browser when registered, using your active lesson as context. Advanced tutor tools remain available. Lecture audio is planned, not enabled yet.',
  },
  {
    title: 'Review reply ratings by agent and date',
    body: 'Owners/admins can filter Beta Feedback reply ratings by agent and an inclusive UTC date range. Dates refer to the latest rating update. The summary and Cases JSON use the same filters; ratings remain review signals, not automatic model training.',
  },
  {
    title: 'No repository selected means no repo context',
    body: 'Mammoth Mind never falls back to a default repository. Pick a repo in the Repo Context panel or the agents answer without code context.',
  },
  {
    title: 'Connect your own repositories',
    body: 'Enter a public GitHub repo as owner/repo. MammothOS clones it into your private sandbox; other users can never see it. Use the sync button to refresh it.',
  },
  {
    title: 'Edits are proposals, never pushes',
    body: 'Write requests on a connected repo produce a local branch plus a git patch you can apply with `git am` or turn into a pull request. MammothOS never pushes to your repository.',
  },
  {
    title: 'The MammothOS platform repo is owner-only',
    body: 'Only the owner/admin sees the locked "MammothOS platform" option. The server enforces this; filesystem paths and forks of the platform repo are rejected for everyone else.',
  },
  {
    title: 'Your runs, tasks, and artifacts are private',
    body: 'The Agent Workbench (Pro), Task Inbox, and Artifacts only show items you created. Task Inbox reads backend state directly, surfaces load/update failures instead of local success fallbacks, and keeps run-backed task statuses read-only while manual cards remain editable. Shared agents run sandboxed for your account: they cannot read the host machine, run host tests, or fetch private-network addresses. The Terminal stays owner-only.',
  },
  {
    title: 'Apply owner-approved code changes',
    body: 'In Mammoth Mind Agent mode, select a repo and ask for an implementation, isolated checks, then application to a new local branch. The owner tools pause first for testing approval and again for branch-application approval. Review the full recorded patch and test evidence in the approval card; if evidence does not load within 20 seconds, use Retry loading evidence (nothing is approved meanwhile). The card shows when the approval window closes; once it closes it says the approval expired and disables Approve, so reject it and start a new run. After you click Approve, the card shows "Approval sent" and a live activity line names the current step, for example "Validating in isolation…" while the build check runs. Only successful validation without observed regression can be applied. Application creates a commit on mammoth/owner/<execution-id>; the selected checkout, staged index, remote and production deployment stay unchanged. No automatic merge or push. The separate application approval expires after 15 minutes; changed HEAD/image, modified proposals or reused approvals fail. Recorded branch/commit evidence appears in tasks and artifacts. Tenant writes stay proposal-only; no paid application tier is enabled.',
  },
  {
    title: 'What repository HEAD refresh changes',
    body: 'Refresh isolation and HEAD reads the selected backend checkout and probes installed profiles. It does not fetch GitHub, switch branches, include uncommitted changes or update your laptop. Connected clones use Sync separately. New agent runs can obtain fresh owner status without a manual panel refresh. Frozen proposals keep their original base; changed HEAD requires fresh preparation and approval. Applying a local owner branch does not move the selected checkout.',
  },
  {
    title: 'Repair failed owner validation',
    body: 'A failed check consumes that validation approval. For a required validated/applied result, Mammoth must prepare a corrected candidate against committed source as a new frozen job, then request fresh testing approval and separate application approval after passing. Managed run/apply transitions come from runtime receipts, not model-guessed execution IDs. Bounded failure excerpts remain in saved progress for review even after recent observations are clipped. These controls supply evidence and prevent reused approvals; they do not guarantee that the model will produce a correct repair.',
  },
  {
    title: 'Recover and review a saved run',
    body: 'Workspace > Run Review reads your saved run status, plans, traces, diagnostics, checks and branch receipts. Refresh never starts a model, continues work, approves a tool or syncs a repository. Saved status overrides old events, including cancelled approval requests. Download review JSON only when needed: prompts, source excerpts, arguments and logs may be included, so inspect before sharing. Retention is bounded; this is not permanent archival or independent correctness verification. Applied owner cards offer Prepare GitHub Desktop handoff (no push): reread execution evidence, download the private approved patch or confirmed branch bundle, or open the recorded GitHub repository in Desktop. The bundle preserves the exact applied commit and requires the recorded base in your local clone; its transport checksum is verified, not a signature or code review. Follow the local Git verify/fetch/commit-comparison instructions; no commands execute from the card. Desktop cannot directly import bundles, so fully terminal-free import still needs a local helper. A Desktop branch link requires acknowledgment that the branch is already local or published; verify its commit. View approved branch on GitHub (after publishing) is a website fallback, which may show not-found before pushing or without access. A patch alone is not branch import. No automatic launch, push or merge. Paths exposes recover_run (Python), recoverRun and hydrateRun (JavaScript full snapshots). Recovery does not automatically reconnect or execute work. Return to Mammoth Mind for explicit actions; backend access and approval-expiry checks still apply.',
  },
  {
    title: 'Read reply trust indicators honestly',
    body: 'Chat and tutor replies show Not assessed when answer correctness is unmeasured, including old heuristic confidence values. Provider health, citation counts and reply length do not establish correctness. Providers and source counts remain visible. Explicit scores in shared trust components are labelled reported and uncalibrated; missing, blank, boolean or invalid scores are not zero. Learner exercise results and mastery remain separate. A passed profile or recorded branch is execution evidence, not proof that the answer or change is correct.',
  },
  {
    title: 'Owner isolated coding validation',
    body: 'The owner/admin Coding workspace has an opt-in, approval-gated validation pilot. Select a repo, review exact changes against the committed base, then approve offline baseline/candidate Docker checks. UI JSX/TSX/CSS changes require explicit expected behavior and a declared workspace regression-test edit. ui_build compiles production assets; ui_component checks narrow trust-row rendering, not browser interactions. The additive ui_browser profile builds and runs the workspace browser suite, rejecting empty/skipped/flaky/failing results. It requires a rebuilt reviewed image with locked Playwright, Chromium and local Monaco assets. Browser-only limits are 1024 MB memory and 600 seconds per phase; other profiles retain their limits. Chromium runs without its own sandbox inside the offline, non-root, read-only, capability-dropped container; no extra container privileges or host fallback. Build and behavior evidence are separate; a green build alone leaves behavior not_tested. Passing generated tests is not independent acceptance or certification. Uncommitted work and the selected checkout stay unchanged. No runtime dependency installation, automatic merge or push. Containers share the host kernel. Approval expires after 15 minutes; changed HEAD requires a new proposal. Cancel/restart cleanup is job-scoped. Operators configure the disabled-by-default pilot on a Docker-capable backend.',
  },
  {
    title: 'Find and review saved artifacts',
    body: 'Artifacts groups saved outputs by type with search, agent, status, and date filters, previews and text/JSON or authenticated DOCX exports. Provenance shows recorded repository/base SHA, quality and verification details, and up to ten previous revisions. View recorded run loads your associated task state or explicitly client-supplied saved result; it does not replay or execute work. Missing runs show an error without removing the artifact. Ready is declared readiness, not factual verification, mastery, review approval, or code safety. Output-contract and syntax checks are not acceptance tests; generated tests and diffs remain proposals. A base SHA identifies the selected Git ref, not a clean working tree. Legacy outputs stay Uncategorized / Not assessed. Clearing outputs never deletes saved curricula or live Notes and Flashcards. Origin buttons open the workspace only. Backend failures remain visible; unscoped browser caches are not shown.',
  },
  {
    title: 'When curriculum authoring fails',
    body: 'Generation warnings distinguish invalid lesson JSON, missing or incorrectly typed fields, failed teaching checks, and provider/runtime failures. Authoring allows one correction attempt for lesson-output failures; provider exceptions use the runtime fallback chain instead. Corrections can add time and model usage. Lesson durations include practice and are checked against a word-based reading floor. Failed drafts stay blocked from starting and are never replaced with filler. Regenerate the curriculum after a fix; saved old drafts do not update automatically.',
  },
  {
    title: 'Read lessons without the wall of text',
    body: 'The lesson pane and curriculum previews format headings, paragraphs, emphasis, lists, code, and tables. Standard plain-text teaching headings are recognized too. Use In this lesson to jump to a section without leaving the lesson or losing your exercise draft. Examples keep their formatting, and stored content is not rewritten. Embedded images and active HTML are not loaded. Readability does not imply factual verification or mastery.',
  },
  {
    title: 'Dark mode while the platform is polished',
    body: 'Dark is currently the only supported appearance. The sidebar and Settings no longer offer theme toggles. Saved Aurora and older theme preferences migrate to Dark automatically, and leftover inline colors are cleared to keep text readable. Settings shows the active appearance.',
  },
  {
    title: 'Recover an interrupted page',
    body: 'Startup, sign-in checks, and page-render failures show a reload or retry control instead of a blank view. Sign-in checks time out after 15 seconds without treating the error as a signed-out session. Saved backend work is retained; unsent browser-only text may be lost when reloading. Older hashed frontend assets are retained during deployment so existing tabs can still open their pages.',
  },
  {
    title: 'Learning resources are not operational plans',
    body: 'Lesson Notes rebuilds lesson-matched notes, excluding unrelated recent notes and operational plan JSON. Other saved notes and run artifacts remain in their own libraries. Flashcards use saved question-and-answer pairs for your active lesson, or recall cards drawn from its actual teaching content and public exercise examples. Objectives are not answers. An empty deck means there is no answered content yet; it never silently displays demo cards. Use Refresh deck or Refresh lesson notes to load newly saved content.',
  },
  {
    title: 'Read Modules status literally',
    body: 'The owner/admin Modules view refreshes backend snapshots every 30 seconds and reports fetch failures. Catalog-only agents are unknown; discovered source files and integrated helpers are not claimed running or healthy. An MCP launcher being present means configured, not a verified connection. Connected means a live initialized MCP client in the current context. Needs context requires an authorized repository selection; needs setup requires backend configuration. The external filesystem bridge is disabled, and tenant MCP servers remain blocked until process isolation and path enforcement are implemented. Built-in repository tools remain available. Merely viewing Modules does not launch MCP servers.',
  },
  {
    title: 'Color roles and keyboard focus',
    body: 'Dark neutral surfaces and grey/white text form the base. Warm brass/copper identifies primary actions and agents; blue marks keyboard focus, links, and secondary interaction. Runtime health and success/warning/failure colors remain semantic, and destructive actions stay red. Disabled primary workspace controls are neutral. Decorative purple, pink, teal, and rainbow button gradients are removed; emoji and logo artwork are unchanged. Mammoth Mind lane and coding-task selectors retain their choices with readable dark controls and visible focus.',
  },
  {
    title: 'Upload and inspect learning documents',
    body: 'Chat and ATLAS use the same backend file policy: by default 50 MiB per file, 500 MiB combined raw-file storage, and 200 files per user. PDFs, DOCX, slides (PPTX), spreadsheets (XLSX), HTML, text/Markdown, CSV and supported code formats have real text readers. Transfer progress and processing are separate; extraction can be partial. Use Preview in My Learning Materials or chat’s Manage saved files to search a topic or page/slide number and inspect the extracted sections. Delete stored files to reclaim quota; removing an attachment alone does not delete them. Chat uses four attachments per request; ATLAS uses six. Retrieval searches the whole bounded extraction, not just its opening preview, but lexical matches are not factual verification. Scans need OCR, which is not enabled; embedded images and media are not transcribed. Re-upload old legacy-preview files for whole-document indexing. Cancellation may finish server-side if processing already started; use Refresh library before retrying. Delete failures retain the record rather than pretending success.',
  },
  {
    title: 'Research evidence is visible, not assumed',
    body: 'Research resolves “this lesson/course” from the active subject. With no subject it asks for context. Irrelevant search hits and missing excerpts cannot become evidence. Brief findings carry source IDs and exact matching excerpt quotes; invented quotes and unknown citations are excluded and available separately for review. Source-linked does not mean fact-verified. Evidence gaps stay explicit, contradictions are not automatically inferred, and long-form documents remain drafts requiring claim review. Supplied sources and no-web settings are honored for both brief and long-form research.',
  },
  {
    title: 'Reasoning is analysis, not a confidence score',
    body: 'Reasoning Agent examines your actual question, assumptions, competing explanations and a testable next step in both Agent and Classic modes. Explicit tutor coaching keeps Socratic hints and micro-lessons. Reflection is a separate learner feature; generated insight is shown instead of a canned progress summary. Model failures are explicit, not disguised as successful advice. Interpretation is analysis, Source-linked means excerpt links were checked (not factual truth), and Unverified means support is not established. Research prefers relevant government and institutional sources, but the date, jurisdiction and supporting passage must still match. No domain is automatically true. In Agent mode, More chat options → Recursive review enables bounded planning, execution, critique and synthesis for Assistant, Reasoning, Research and Coding. It is off by default, uses extra credits, and allows up to two passes, 64,000 reported tokens, 180 active seconds and 12 tool calls by default. Existing tool approvals remain mandatory; an uncertain-critique approval permits synthesis only. Saved stages survive approval/reload; unknown interrupted provider/tool outcomes stop rather than replay. Critique is not factual verification.',
  },
  {
    title: 'Coding produces proposals, not invented integrations',
    body: 'For existing-file changes, select your connected repository and a target, or paste the complete original in a code fence. Write code cannot bypass this requirement; multiline instructions are not source. The agent includes the original source and returns a reviewable diff, preserving existing interfaces. Python syntax checks do not execute code. Generated tests remain not run and integration not verified until real validation is performed; generating tests or docs does not confer confidence. Explicitly advice-only questions return recommendations labeled as advice, not generated code or file changes. Failed outputs show their summary and validation warnings rather than only status=error. Nothing here grants access to the platform repository or pushes to your repository.',
  },
  {
    title: 'Curricula follow their actual course sequence',
    body: 'New template courses first plan distinct subtopics, objectives, and earlier-only prerequisites in one outline call. If the outline fails validation, the course remains a draft without authoring every lesson. Each lesson author receives the actual sequence and the application adds the real next lesson. Invented numerical studies must be labeled hypothetical rather than presented as research. Authoring retains one bounded correction attempt. These structural checks are not independent factual review, and existing saved courses are not silently rewritten.',
  },
  {
    title: 'Queries determine what code gets surfaced',
    body: 'Generic chat like “do you see the code?” may return empty snippets. Ask for a file, symbol, route, or behavior you want inspected.',
  },
]

const agentRunRules = [
  {
    title: 'Agent mode shows its work',
    body: 'Each run shows a collapsible timeline: Answered for a normal response, Completed when the required work goal has tool evidence, or Incomplete/Blocked when it does not. Coding Required result can demand a proposal, successful validation or actual branch application. Recorded progress lists file reads, executions/checks, blockers and branch/commit evidence; a prose claim cannot satisfy these goals. Saved progress survives continuation. Plans and one-line reasoning summaries are model-written, not independently verified or hidden chain-of-thought. Both validation and branch application still require separate approvals.',
  },
  {
    title: 'Risky tools stop and ask',
    body: 'Write tools only produce proposals. Execution tools, and MCP tools that would change something, pause the run on an approval card. Approve to continue or Reject to let Mammoth Mind work around it.',
  },
  {
    title: 'Stop is always available',
    body: 'While a run is active the Send button becomes Stop. Cancelled runs keep the steps already completed.',
  },
  {
    title: 'Classic mode is still there',
    body: 'Slash commands (/guide, /research, /web, /plan) and messages with attachments use the classic chat path automatically. Switch to Classic in the header to use it for everything.',
  },
  {
    title: 'Live web search',
    body: 'When the server has a Brave or Tavily key, Agent mode gets a web_search tool. Research and Search share that provider; Research can fall back to free retrieval. Results are filtered for subject relevance, documentation intent, duplicate URLs, disambiguation pages, and obvious source instructions before reaching the model. Tool quality shows retained/dropped counts and reasons; no usable hits means insufficient evidence. Filtering adds no paid calls, does not prove sources official or fact-verified, and cannot catch every injection. Without a key, results say so plainly. Nothing is faked.',
  },
  {
    title: 'Live weather',
    body: 'Name a place ("near Stanley, Idaho") and Field Ops adds a live Open-Meteo forecast. Weather hazards raise the risk level and appear in the safety notes. Agent mode also has a weather_forecast tool.',
  },
]

const safetyRules = [
  'Use preview or approval-first flows for mutations whenever the surface supports them.',
  'Treat generated content as assistive output until it is validated against the repo, runtime, or course material.',
  'Use /research or /web for current-source lookups instead of expecting stale model memory to behave like a browser.',
  'Keep repo, learner, and operator context scoped correctly so one session does not pretend to represent another.',
]

const qaChecklist = [
  'Open Landing, Manual, and Command Library first to confirm product positioning and surface naming are current.',
  'Run one Mammoth Mind /guide request and verify expandable guide steps appear.',
  'Run one Mammoth Mind Agent-mode question and confirm the run timeline shows tool calls and a real final answer; press Stop on a second run to confirm cancellation.',
  'Run one ATLAS lesson loop: lesson start -> exercise -> submit -> adaptive feedback -> recap or quiz.',
  'Check /api/health and confirm health_gate is present and passed before release actions.',
  'Check /api/release-readiness and confirm release_gate and eval_gate are both passed.',
  'Upload one chat attachment or ATLAS material and confirm it appears in the right library.',
  'Capture final artifacts or tasks in Artifacts / Task Inbox so test sessions stay replayable.',
]

export default function ManualPage({ setPage }) {
  return (
    <div className="page-enter page-shell" style={{ maxWidth: 1180 }}>
      <h1 style={{ fontSize: '1.15rem', fontWeight: 700, marginBottom: 18, display: 'flex', alignItems: 'center', gap: 8 }}>
        <BookOpen size={20} color="var(--mm-color-system-default)" /> MammothOS Manual
      </h1>

      <OnboardingGuide variant="banner" currentPage="manual" setPage={setPage} />

      <div className="glass-card-solid" style={{ ...sectionStyle, borderLeft: '3px solid var(--mm-color-system-default)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
          <Compass size={16} color="var(--photon)" />
          <strong>What this page is for</strong>
        </div>
        <div style={{ color: 'var(--txt-sec)', lineHeight: 1.7, fontSize: '0.9rem', marginBottom: 14 }}>
          This manual is the clean operating map for MammothOS right now: what is live, which surface to use, how repo context behaves,
          and how to test the platform without getting lost in old prototype-era noise.
        </div>
        <div className="manual-grid-wide" style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
          {liveNow.map((item) => (
            <div key={item} style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12, background: 'rgba(255,255,255,0.02)', color: 'var(--txt-sec)', fontSize: '0.8rem', lineHeight: 1.55, display: 'flex', gap: 8 }}>
              <span style={{ color: 'var(--mm-color-system-default)' }}>✓</span>
              <span>{item}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="glass-card-solid" style={{ ...sectionStyle, borderLeft: '3px solid var(--mm-color-agent-default)' }}>
        <h2 style={{ fontSize: '0.96rem', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
          <CheckCircle2 size={16} color="var(--mm-color-agent-default)" /> Choose the right surface
        </h2>
        <div className="manual-grid-wide" style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
          {surfaceMap.map((item) => {
            const Icon = item.icon
            return (
              <div key={item.page} style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 14, display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Icon size={16} color={item.accent} />
                  <div style={{ fontSize: '0.84rem', color: 'var(--txt-pri)', fontWeight: 700 }}>{item.label}</div>
                </div>
                <div style={{ color: 'var(--txt-sec)', fontSize: '0.77rem', lineHeight: 1.55 }}><strong>Purpose:</strong> {item.purpose}</div>
                <div style={{ color: 'var(--txt-sec)', fontSize: '0.77rem', lineHeight: 1.55 }}><strong>Use when:</strong> {item.useWhen}</div>
                <div style={{ color: '#fca5a5', fontSize: '0.77rem', lineHeight: 1.55 }}><strong>Avoid:</strong> {item.avoid}</div>
                <button
                  onClick={() => setPage(item.page)}
                  style={{ marginTop: 'auto', padding: '9px 12px', borderRadius: 10, border: '1px solid rgba(255,255,255,0.08)', background: 'rgba(255,255,255,0.03)', color: 'var(--txt-pri)', fontSize: '0.78rem', fontWeight: 700, cursor: 'pointer' }}
                >
                  Open {item.label}
                </button>
              </div>
            )
          })}
        </div>
      </div>

      <div className="manual-grid-mid" style={{ display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))' }}>
        <div className="glass-card-solid" style={sectionStyle}>
          <h2 style={{ fontSize: '0.92rem', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
            <GraduationCap size={16} color="var(--mm-color-agent-default)" /> ATLAS lane guide
          </h2>
          <div style={{ display: 'grid', gap: 10 }}>
            {laneGuide.map((item) => (
              <div key={item.title} style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12 }}>
                <div style={{ fontSize: '0.8rem', color: 'var(--txt-pri)', fontWeight: 700, marginBottom: 6 }}>{item.title}</div>
                <div style={{ fontSize: '0.77rem', color: 'var(--txt-sec)', lineHeight: 1.6 }}>{item.detail}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="glass-card-solid" style={sectionStyle}>
          <h2 style={{ fontSize: '0.92rem', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
            <FolderOpen size={16} color="var(--photon)" /> Repo context rules
          </h2>
          <div style={{ display: 'grid', gap: 10 }}>
            {repoContextRules.map((item) => (
              <div key={item.title} style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12 }}>
                <div style={{ fontSize: '0.8rem', color: 'var(--txt-pri)', fontWeight: 700, marginBottom: 6 }}>{item.title}</div>
                <div style={{ fontSize: '0.77rem', color: 'var(--txt-sec)', lineHeight: 1.6 }}>{item.body}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="glass-card-solid" style={{ ...sectionStyle, borderLeft: '3px solid var(--photon)' }}>
        <h2 style={{ fontSize: '0.92rem', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
          <Bot size={16} color="var(--photon)" /> Mammoth Mind agent runs
        </h2>
        <div className="manual-grid-wide" style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
          {agentRunRules.map((item) => (
            <div key={item.title} style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12 }}>
              <div style={{ fontSize: '0.8rem', color: 'var(--txt-pri)', fontWeight: 700, marginBottom: 6 }}>{item.title}</div>
              <div style={{ fontSize: '0.77rem', color: 'var(--txt-sec)', lineHeight: 1.6 }}>{item.body}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="glass-card-solid" style={{ ...sectionStyle, borderLeft: '3px solid var(--mm-color-system-default)' }}>
        <h2 style={{ fontSize: '0.92rem', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
          <MessageSquare size={16} color="var(--mm-color-system-default)" /> Prompt patterns that actually work
        </h2>
        <div className="manual-grid-wide" style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))' }}>
          {promptPatterns.map((item) => (
            <div key={item.title} style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12 }}>
              <div style={{ fontSize: '0.8rem', color: 'var(--txt-pri)', fontWeight: 700, marginBottom: 4 }}>{item.title}</div>
              <div style={{ fontSize: '0.68rem', color: 'var(--txt-mut)', textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 8 }}>{item.surface}</div>
              <div style={{ color: 'var(--photon)', fontSize: '0.77rem', lineHeight: 1.6 }}>{item.prompt}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="manual-grid-mid" style={{ display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))' }}>
        <div className="glass-card-solid" style={sectionStyle}>
          <h2 style={{ fontSize: '0.92rem', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldCheck size={16} color="var(--mm-color-agent-default)" /> Safety and trust defaults
          </h2>
          <div style={{ display: 'grid', gap: 10 }}>
            {safetyRules.map((item) => (
              <div key={item} style={{ border: '1px solid var(--border)', borderRadius: 12, padding: 12, color: 'var(--txt-sec)', fontSize: '0.78rem', lineHeight: 1.6, display: 'flex', gap: 8 }}>
                <span style={{ color: 'var(--mm-color-agent-default)' }}>•</span>
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="glass-card-solid" style={sectionStyle}>
          <h2 style={{ fontSize: '0.92rem', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
            <ClipboardList size={16} color="var(--photon)" /> Clean validation loop
          </h2>
          <ol style={{ margin: 0, paddingLeft: 20, color: 'var(--txt-sec)', fontSize: '0.79rem', lineHeight: 1.85 }}>
            {qaChecklist.map((item) => (
              <li key={item} style={{ marginBottom: 6 }}>{item}</li>
            ))}
          </ol>
        </div>
      </div>

      <div className="glass-card-solid" style={{ ...sectionStyle, borderLeft: '3px solid var(--amber)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <Globe size={16} color="var(--mm-color-system-default)" />
          <strong>Fast memory hook</strong>
        </div>
        <div style={{ color: 'var(--txt-sec)', lineHeight: 1.7, fontSize: '0.86rem', marginBottom: 10 }}>
          If you need current information, use <span style={{ color: 'var(--photon)', fontFamily: 'JetBrains Mono, monospace' }}>/research</span> or <span style={{ color: 'var(--photon)', fontFamily: 'JetBrains Mono, monospace' }}>/web</span>.
          If you need code truth, target a file, route, or symbol. If you need learner-safe help, stay in Tutor mode.
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button onClick={() => setPage('commandlib')} style={{ padding: '10px 14px', borderRadius: 10, border: 'none', background: 'var(--mm-color-action-primary)', color: '#050608', fontWeight: 800, cursor: 'pointer', fontSize: '0.8rem' }}>
            Open Command Library
          </button>
          <button onClick={() => setPage('landing')} style={{ padding: '10px 14px', borderRadius: 10, border: '1px solid rgba(255,255,255,0.08)', background: 'rgba(255,255,255,0.03)', color: 'var(--txt-pri)', fontWeight: 700, cursor: 'pointer', fontSize: '0.8rem' }}>
            Open Landing Page
          </button>
        </div>
      </div>

      <div className="glass-card-solid" style={{ ...sectionStyle, borderLeft: '3px solid var(--mm-color-system-default)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <AlertTriangle size={16} color="var(--mm-color-system-default)" />
          <strong>Keep this page honest</strong>
        </div>
        <div style={{ color: 'var(--txt-sec)', lineHeight: 1.7, fontSize: '0.86rem' }}>
          Update this manual whenever surface names, repo-context behavior, lesson flows, guardrails, or visible capabilities change.
          The manual should reflect the product as it exists now, not the prototype it used to be.
        </div>
      </div>
    </div>
  )
}

# ATLAS learning workspace and lecture backlog

Keep the ATLAS name. Unify lessons, exercises, corrections, tutor conversation,
and education agents without requiring page changes. Preserve current gates,
source-aware research, document exports, and public SDK contracts.

## Delivery checklist

### Workspace reliability and resource scope

- [x] UI-BOOT: visible startup/session/render recovery; bounded session checks;
  retain older hashed frontend chunks and publish HTML last.
- [x] UI-CONTROLS: themed native controls, a CSS-backed command modal, and one
  compact attachment manager and Send/Stop toolbar above a full-width chat input. User-approved
  Dark-only appearance removes sidebar/Settings theme toggles and migrates old
  Aurora/legacy preferences without retaining unreadable inline colors.
- [x] UI-MODULES: backend module/MCP states with explicit load errors and periodic
  refresh; launcher presence is not represented as verified MCP health.
- [x] EDU-RESOURCES: lesson-only resource endpoint without unrelated-note
  fallbacks or cached plan blobs; flashcard answers use teaching content or saved
  Q/A rather than objectives, with truthful empty/error states.

Regression coverage includes failed imports/renders, rejected and timed-out
session checks with retry, portrait composer width, command modal theming,
account-switch deck isolation, produced answers, operational-plan exclusion,
registry failures, and MCP setup/context/handshake distinctions. These checks
do not establish the cause of every historical first-load failure or verify
third-party MCP packages. No new paid model calls are used for these refinements.
Final local checks: 99 targeted backend/deployment tests, 47 browser scenarios
across the final regression and dark-only selectors,
production UI build, correctness-focused helper/test lint, shell syntax, and
diff whitespace checks. The broader Python run passed 675 tests with one skip,
four expected failures and one non-strict xpass.

### Document-ingestion upgrade

- [x] FILE-01: shared chat/ATLAS capability-driven policy, 50 MiB default,
  hashed private storage, streaming/multipart bounds and transactional quotas.
- [x] FILE-02: proper PDF/DOCX/PPTX/XLSX/HTML/text/code readers with real
  page/slide/sheet/block/line locations, bounded processing and visible warnings.
- [x] FILE-03: source-section retrieval across the extracted document for chat,
  Mammoth Mind runs, and ATLAS; do not equate lexical matches with verified claims.
- [x] FILE-04: upload progress, processing status, cancellation/retry, format/limit
  display, extraction previews and truthful delete errors.
- [x] FILE-05: validate isolation, quotas, malformed formats, late textbook-page
  retrieval, mobile UI and regressions; update manuals and deployment wiring.
- [ ] FILE-OCR: opt-in local/cloud OCR with explicit page limits, cost/privacy
  review, page provenance and visible recognition errors. Not part of the
  text-document release; scans report `needs_ocr`.
- [ ] FILE-MEDIA: separate resumable large-media upload and opt-in transcription.
  No external OCR or transcription calls are made by the current readers.

Document validation includes a compressed 120-page synthetic PDF with final-page
retrieval and a mocked tutor response carrying `textbook.pdf, page 120`; real
DOCX/PPTX/XLSX readers; greater-than-4-MiB uploads; malformed/empty/encrypted
inputs; archive expansion/XML checks; parser timeout; concurrent combined quotas;
private metadata and cross-user rejection; multipart-body bounds; and legacy
migration. The actual 50-MiB boundary is accepted, and 50 MiB plus one byte is
rejected without a success record. A final 124-test backend/SDK selector and
34 browser scenarios passed, including chat-file quota reclamation and account
changes discarding private upload/previews.
The full local suite surfaced two compatibility regressions (empty run context
and inline exception-handler placement), both corrected and verified by the final
selector. Nginx configuration tests preserve existing higher limits and unrelated
routes. This is not a live textbook factual benchmark or enabled OCR.

- [x] EDU-01: compose the existing Lessons renderer and ATLAS Tutor in one calm,
  responsive workspace. Keep the old `lessons` page key as a compatibility alias.
- [x] EDU-02: show a backend-curated education roster (Tutor, Curriculum,
  Research, Reflection, Coding, Browser), with lesson context and isolated
  conversations. Never expose host maintenance agents or operational metadata.
- [x] EDU-03: verify new lesson delivery, exercise submission/corrections,
  mastery gate and override, tutor consultation, research, exports, mobile
  navigation, account switching, and unavailable backend behavior.
- [x] PLAN-01: fix irrelevant planning steps and structured-response failures.
  An education-design request must not produce community publishing or custodial
  restore actions. Balanced/ATLAS/autonomous education objectives now route to
  Tutor, Research, Reflection and synthesis; explicit software wording can add
  Coding. Explicit coding profiles retain their existing behavior. The shared
  planning policy also restricts model-generated education DAGs to research,
  reasoning, search and curriculum (plus Coding for explicit software work).
  Complete task JSON, unique IDs, object inputs and earlier-only dependencies
  are required. Malformed/truncated/prose/provider-failed responses return an
  explicit failed plan rather than synthesized task titles or agent-mention
  fallback actions. Empty saved curricula do not trigger unrelated planning.
  This is conservative lexical routing and structural validation, not semantic
  correctness certification or independent verification of teaching content.
- [x] AUDIO-01: add versioned lesson sections/narration contract. Read-only
  `mammoth.lesson_lecture.v1` derives Markdown transcript sections from actual
  lesson content/summary, teaching points and examples. Section IDs persist
  across unrelated insertions; changed text/title/lesson identity changes the
  relevant ID, and the full lesson revision changes. Repeated identical
  sections have occurrence suffixes (their individual identity is ambiguous
  when identical copies are inserted/deleted). Code fences are not headings.
  The authenticated `/api/atlas/lecture`, `ATLASSession.lesson_lecture()` and
  `MammothMind.lesson_lecture()` share the pure builder. Narration is explicitly
  not configured; durations and starts are null, never estimated timestamps.
  No playback, paid provider, microphone, mastery change or model call.
- [ ] AUDIO-02: choose a licensed TTS provider after operator review of quality,
  cost, retention, and usage rights. Implement one-lesson cached narration,
  playback, speed controls, seeking, and transcript fallback.
- [ ] AUDIO-03: add typed replay, contextual notes, and flashcard commands.
  Bind each command to the lesson revision, section, and playback position at
  invocation. Prevent duplicate saves on retries.
- [ ] AUDIO-04: add push-to-talk with explicit permission/microphone state.
  Always-listening interruption is an optional later feature, not a prerequisite.
- [ ] SDK-01: expose validated lecture/session APIs additively through the
  tutor SDK; retain AtlasFAB aliases and unchanged mastery defaults.
  The read-only transcript foundation is available now; playback/session
  controls and revision-bound commands remain pending AUDIO-02/03.

## Additional learning-workspace recommendations

### Current curriculum and adaptation delivery

- [x] COURSE-01: show readable module/lesson previews and explicit generation
  warnings; save private course snapshots and activate the exact reviewed course.
- [x] COURSE-02: reject whole-course ready claims when any lesson is invalid;
  stop substituting generic teaching text for failed model generation. Require
  substantive content, examples, distinct lessons, and unique lesson IDs.
- [x] PROFILE-01: visible, deferrable onboarding with beginner/intermediate/
  advanced/expert starting level, pacing, learning preference, goals, and focus.
  Preserve the existing learner model; separate pacing from evidence and show
  the reason for topic-specific difficulty recommendations.
- [x] ASSESS-01: lesson-grounded written-response rubric with explicit
  coverage-only fallback; unverified fallback feedback cannot increase mastery.
- [x] FLOW-01: use the current learner profile on new exercises, preserve saved
  teaching content, and prepare the next exercise before switching lessons.
  Add reviewed-course activation to the public tutor SDK without alias changes.

These improvements do not rewrite stored curriculum content on profile changes,
certify expertise, or guarantee factual correctness. Provider failures can still
prevent course authoring; the UI reports drafts rather than pretending success.
Durable exercise drafts are implemented in LEARN-01 below. Multi-course progress
switching and expert-reviewed subject assessments remain separate follow-ups.

Unchecked recommendations remain planned, not approved for
execution merely by appearing here. Prefer learning continuity and trustworthy
feedback over adding more agents or permanent panels.

- [x] LEARN-01: durable "resume where I left off" in the unified ATLAS workspace.
  Reuse the saved lesson and tutor history; privately save the current exercise
  responses, checklist, unsent tutor message, mode and selected view. Confirmed
  saves survive refresh. Display unsaved/saving/saved/failure and explicit retry.
  Revision checks reject competing tabs; exercise identity and reset epochs
  prevent stale draft restoration. Atomic sidecar storage avoids overwrites by
  slow lesson requests. No model calls, submissions or mastery changes on restore.
  Latest keystrokes before save confirmation are not guaranteed after tab close.
  Local drafts also survive navigation away and back within the same tab.
  Acceptance covers full reloads, writes during delayed saves, navigation during
  saving, competing tabs, variants, reset, corrupt/unavailable storage, and
  signed-in/local-account isolation. Full-result page memory is separately tested
  with an exact greater-than-40,000-character Agent JSON export, team continuity,
  Mammoth Mind conversation retention, note edits and Build Log drafts.
- [x] LEARN-02: contextual "Explain this" actions. Select lesson text, exercise
  instructions, or correction feedback and request a simpler explanation,
  worked example, or practice question. Send the exact selection and its lesson
  context to the tutor without introducing another permanent panel.
  Implemented as an on-demand, keyboard-accessible dialog. Only explicit Ask
  tutor spends model credits. Authoritative selection/exercise validation runs
  before generation and after delayed replies; failed help is not replaced with
  local echo. Reasoning is separate from the answer. Navigation retains study
  drafts and pending requests without repeating model calls; refresh does not
  recover unsaved dialog notes/cards.
- [x] LEARN-03: source-linked notes and flashcards. Extend the existing study
  tools rather than creating a second notes system. Link saved items to their
  lesson, section, and source; distinguish learner-written from AI-generated
  content. Let learners review generated cards before saving. Build this
  foundation independently of audio, then reuse it for lecture commands.
  Reviewed saves use existing private Notes (existing Pro gate) and lesson
  flashcards. Provenance records the validated lesson, heading, quotation,
  authorship, and available recorded source URLs; it is not fact verification.
  Source-derived recall previews are model-free and may return no card; learners
  can write one rather than receiving an invented answer. Saved-item views keep
  provenance. A failed save keeps the editable draft, with no automatic retry.
- [x] LEARN-04: evidence-based remediation. Offer a smaller explanation or
  targeted exercise addressing the actual mistake instead of regenerating the
  whole lesson by default. Distinguish attempted, completed, and demonstrated
  understanding. Reading, listening, or liking an answer never implies mastery.
  Work on feedback uses actual submission feedback for a smaller hint,
  analogous example and self-check. It cannot submit, replace the exercise or
  establish mastery, and does not claim to diagnose the cause of a mistake.
- [ ] LEARN-05: accessibility and focused reading. Add a distraction-reduced
  lesson view, adjustable text size, comfortable line spacing, keyboard
  navigation, and captions/transcripts when audio arrives. On mobile, prioritize
  the current task and collapse secondary tools.
  Mobile/focused-reading portion implemented: compact Lesson / Tutor /
  Agents / Curricula navigation; on-demand profile and module browser; a single
  lesson scroll surface with Read/Practice jumps; adjustable text size and line
  spacing; collapsed outline and progress. Phone landscape uses the same compact
  layout. Retention and time-to-competency figures are no longer fabricated from
  counts/confidence. No audio/captions are implemented; draft recovery is LEARN-01.
  Keyboard/readability refinement implemented: Read moves keyboard focus to the
  lesson scroll surface; entering/exiting focused reading returns focus to the
  still-visible Reading options button. Text size, spacing and focused mode
  survive same-tab page navigation and clear with signed-in account changes.
  Headings, code and tables scale with the chosen text size. Code examples and
  tables are keyboard-focusable horizontal scroll surfaces with accessible
  labels; tables retain native table semantics. Outline controls have 44px
  minimum targets. This is targeted accessibility coverage, not WCAG
  certification; assistive-technology review and future audio captions remain.
- [ ] LEARN-06: cost and privacy controls. Show estimates before expensive
  research or narration only when they can be calculated reliably. Add per-user
  limits, cancellation, and clear retention/export/delete controls for learning
  history. Ratings inform reviewed evaluations, not silent lesson changes or
  training on private learner content.
  Export/disclosure portion implemented: Edit learning profile opens Learning
  privacy & costs without a permanent toolbar row. Authenticated saved-learning
  JSON exports use the active account only, include retained full conversations,
  lessons/exercises/cards, explicitly owned linked notes and confirmed recovery,
  and also appear in Account's existing data export. The
  `mammoth.learning-export.v1` contract excludes unsaved tab edits, uploaded files,
  other accounts, unverified legacy learner models, unknown learner extension
  fields, telemetry, Artifacts, Mammoth
  Mind threads, provider copies and backups. It is not a full archive or an
  atomic snapshot during concurrent edits. No model calls, no-store responses,
  explicit corrupt-storage failures, and an 8 MiB ASCII-JSON limit without
  truncation. Existing retention windows are counts, not age-based erasure.
  The panel links to existing Notes/Account controls, warns that reset is not
  deletion and deletion requests are not verified erasure, and reports price
  estimates as unavailable rather than inventing a number.
  Additional bounded controls are implemented: opt-in, uncapped-by-default
  per-user UTC daily HTTP-request caps cover ATLAS lesson/submit/next/course
  activation/regenerate/chat/plan and the direct ATLAS agent route. Reservations
  are durable and atomic; failed/cancelled/guarded requests count, with no
  invented token/dollar accounting.   Non-streaming Learning-panel requests now use the authenticated
  `/api/atlas/agents/run` endpoint and share the same cap and private cooperative
  cancellation records. The backend restricts this endpoint to the six-agent
  learning catalog; worker-thread request/cancellation context is preserved.
  Cancelled delayed replies are discarded before task completion or checked retries.
  General workspace runs, repository/tool-loop runs, Mammoth Mind and SDK/local
  calls remain outside this cap; it is not a platform-wide spending guarantee.
  Private operation records support cooperative cancellation at checked
  model/fallback/save boundaries. Cancellation requests are not represented as
  instantaneous provider stops, and prior completed side effects are not undone.
  Reviewed, typed-confirmation deletion verifies active-account saved lesson
  session and recovery removal, returns a receipt, clears this tab's workspace/
  study drafts and rejects stale state writes after the erasure epoch changes.
  Linked notes, uploads, separately saved curricula, legacy learner models and
  cached context/mastery, telemetry, artifacts/plans, other accounts, provider
  copies and backups are not erased by this scoped action. The legacy learner
  model's tenant ownership needs a separate reviewed recovery process before import
  or deletion. New hosted adaptation now uses hashed signed-in-user + account
  storage scopes; unverified legacy models/cached adaptation are not imported.
  Existing lessons/conversations and legacy files are preserved. Learners can
  re-enter starting preferences without assigning shared legacy mastery by guess.
  Atomic writes and serialized onboarding/assessment updates reject corrupt/foreign
  records explicitly; evaluation probes use temporary storage. Reviewed legacy
  recovery remains open. The additive
  `learner_adaptation` export block now includes actual saved private-model
  supported fields (including untrimmed retained outcomes and memory graph), or
  explicit `not_saved`/null when absent. Learning and Account exports reuse it
  without model calls/default creation; corrupt/foreign records fail before
  success, and the complete export retains its exact 8 MiB bound.
  Full-platform limits/cancellation, age-based retention, reliable paid-action
  estimates and erasure of excluded stores remain open; LEARN-06 stays unchecked.
  Read-only adaptation scope review is available through
  `/api/atlas/learner/privacy-review`: private active-account supported field
  names and actual saved record counts, explicit absence, no model/default
  creation or deletion; this review provides no execution token or erasure receipt.
  A separate `mammoth.learner-erasure.v1` preview and exact
  `DELETE PRIVATE ADAPTATION` confirmation now erase only the active private model
  and its four root/session adaptation caches. Durable pending/complete
  generations serialize hosted model writers and reject stale envelopes/approvals.
  Partial failures block hydration/writes until reviewed retry; read-only review/
  export report `pending_deletion` without a receipt. Receipts require
  verification. Unknown model extensions block deletion. Lessons/conversations/
  drafts, other accounts, legacy files, usage and external copies are preserved.
  This does not erase old adaptation from previously generated content or local
  SDK storage. New deliberate activity can create fresh adaptation.
  This is not a compliance certification.

Recommended sequence: LEARN-01 recovery, LEARN-02 contextual tutoring,
LEARN-03 connected study materials, LEARN-04 remediation, LEARN-05 accessibility,
then the lecture pilot. Apply LEARN-06 privacy and cost controls alongside every
new persistent or paid feature rather than postponing them until the end.

## Dependencies and acceptance

- [x] LIBRARY-01 (requested follow-up after the current learning-flow work):
  organize the artifact library by explicit artifact type. Candidate categories:
  curricula, lessons, research/reports, notes, flashcards, code/patch proposals,
  and plans. Inspect existing contracts before choosing final wire values.
  Add search and type/agent/date filters, clear draft/ready/failed states, and
  links back to the originating lesson or run. Preserve existing artifacts,
  downloads, ownership boundaries, and an explicit uncategorized legacy bucket;
  do not infer permission or teaching readiness from a category.

  Implemented: backend-owned type taxonomy and additive artifact metadata;
  search/category/agent/status/local-date filters, previews, text/JSON exports,
  authenticated DOCX downloads, private curriculum references, and confirmed
  server-first removals. Unknown legacy metadata remains explicitly unassessed.
  Notes and flashcards are categories for saved outputs, not an unpermissioned
  merge of their separately gated live stores. Origin navigation opens the
  workspace with recorded provenance visible; historical replay is not added.
  Browser-only legacy caches without a known owner are left untouched but never
  displayed or reassigned to whichever account happens to sign in.

EDU-03 verifies EDU-01/02 before release. AUDIO-01 follows stable lesson delivery;
AUDIO-02 requires provider selection and AUDIO-01. AUDIO-03 builds on AUDIO-02;
AUDIO-04 and SDK-01 follow validated AUDIO-03 behavior.

- One active lesson state feeds lesson, tutor, and agent context.
- Switching workspace views must not discard an exercise draft or in-flight
  research. New lessons reset old drafts and correction state.
- On portrait mobile only one main learning surface is visible. Controls do not
  cover the composer or create horizontal overflow.
- On phone portrait, the lesson reading viewport occupies more than 55% of
  available workspace height at 320, 390 and 430px widths, with 64px reserved
  for app navigation. Workspace tabs have 44px minimum touch targets. Landscape
  focused reading meets the same height ratio. Opening Modules replaces rather
  than stacks above the mobile lesson; returning preserves the exercise draft.
- Agent catalog failure is explicit. Backend auth remains authoritative.
- Research does not replace lesson content or satisfy mastery.
- Audio listening never automatically implies comprehension.
- No repository context is granted by entering the education workspace.
- Lecture mode must not appear available until audio generation is implemented.

## Execution log

- Content-first mobile refinement: 122 browser checks passed, including 320/390/
  430px portrait reading-space thresholds, 44px workspace touch targets,
  landscape focused reading, profile deferral, module return/draft preservation,
  text-size/spacing controls, section jumps, mastery override and failure recovery.
  The combined archive/document/tenant/runtime/tutor pass also passed 239 Python
  checks, 20 JavaScript SDK checks, the production build and the changed Notes
  TypeScript graph. Whole-project TypeScript checking remains blocked by existing
  parse errors in `WireNotesSubsystem.tsx`; these unrelated errors were not changed.
  Checks use local API fixtures, not a live-provider teaching-quality evaluation.
- 2026-10-05: backlog created; EDU-01/02 implementation started. Audio and plan
  routing remain pending; this file does not grant production or push access.
- EDU-01/02/03 completed: 67 backend contract/access/SDK/delivery tests and ten
  isolated browser scenarios passed; the production UI build passed. The browser
  scenarios cover drafts, new lessons, correction feedback, mastery override,
  exercise variants, scoped research and authenticated document downloads,
  desktop consultation, portrait mobile, account changes, catalog failure, and
  the general Agent workspace's team-run control.
- Validation used local auth/API fixtures, not live provider calls or a deployed
  sign-in test. The local fixture server is not a place to enter real credentials.
  Catalog health is registry-reported, not a provider availability probe.
- Curriculum/onboarding follow-up: 107 targeted backend/SDK/retrieval tests and
  15 browser scenarios passed. Coverage includes private exact-course activation,
  draft rejection, model-output hygiene, starting level and topic-specific
  adaptation, rubric assessment, next-lesson failure safety, onboarding, previews,
  save/start, exports, and portrait layout. Content quality still needs ongoing
  real-provider and subject-expert evaluation; automated fixtures cannot prove
  that every generated course teaches its subject correctly.
- LIBRARY-01 completed: 60 targeted backend/producer/tenant/SDK checks and all
  22 browser scenarios (15 ATLAS + 7 artifact-library) passed, with a production
  UI build. Automatic saves preserve full report text and distinct run IDs
  instead of truncating at 4,000 characters or overwriting same-title runs.
  The prior learning release's CI also exposed a route-helper placement error
  and an outdated curriculum payload expectation; both were corrected and the
  route-layout and registry-contract regressions passed.
- Curriculum failure follow-up: reproduced a 450-word / 20-minute lesson being
  rejected by the old character-based duration heuristic. Replaced it with a
  word-based reading floor while keeping depth/examples/all-lesson gates.
  Added safe failure categories and one bounded schema/teaching repair per
  lesson, without retrying provider exceptions. A real-provider nutrition course
  subsequently passed all nine lessons (411-542 teaching words each); two
  lessons required their permitted schema correction. This verifies authoring
  shape and readiness, not subject-expert factual review. Course/module time
  estimates now follow authored lesson estimates. Old drafts need regeneration.
- Lesson readability refinement: shared sanitized Markdown reader for active
  lessons, examples, and curriculum previews; standard plain-text teaching
  headings, section jumps, reading-width/spacing, and mobile-safe code/tables.
  Stored content, assessment gates, and exercise drafts are unchanged.
  Validation: 25 browser scenarios and the production build passed, including
  readable plain headings/lists/code, section focus, unsafe HTML/link stripping,
  no embedded-image fetches, shared previews, and portrait draft preservation.
- User-output review follow-ups (not fixed by the readability work): contextual
  research about nutrition retrieved Ofsted curriculum-inspection sources,
  despite source-grounded labels. Add an evaluation for resolving "this
  curriculum" to the active subject and reject unrelated evidence/claims.
  Coding returned `generate_code` with `target unknown` for a minimal Health
  Module edit; require a selected repository and an actual target/read/diff
  before presenting such output as an integrated patch. The pasted standalone
  prototype is not proof of file integration or validation.

## Agent quality upgrade delivery

- [x] RESEARCH-01: preserve structured context through API/registry; resolve
  active lesson/course references to the subject. Reject unrelated search
  sources and missing excerpts instead of filling gaps with fabricated evidence.
- [x] RESEARCH-02: require real labels and exact excerpt quotes for brief
  findings; exclude unsupported claims, derive summary/facts from checked links,
  and calculate actual link coverage. Display excerpts, safe links, and gaps.
  Remove source-count/temperature confidence and keyword-based contradiction claims.
- [x] CODING-01: existing-file requests under Write code require source too.
  Multiline prose is not source. Preserve patch task type, include original
  source in prompts, retain module interfaces, and emit applicable named diffs.
  Python AST checks are explicit; generated tests remain unexecuted. No host
  permissions, repository access, automatic application, or pushes were added.
- [x] CURRICULUM-01: one bounded outline call assigns distinct subtopics and
  objectives while validating exact IDs/order and earlier-only prerequisites.
  Pass the real sequence to authors and derive next-lesson navigation from it.
  Reject unlabeled fictional numerical studies; preserve bounded repairs and
  all shared readiness/mastery/SDK contracts.
- [ ] EVIDENCE-REVIEW-01: independently evaluate claim entailment, factual
  accuracy, source trust/date, and contradiction reasoning against reviewed
  domain benchmarks. Exact quotes and lexical relevance are not this review.
  Long-form prose is explicitly a draft, not claim-verified research.
- [ ] CODE-EXEC-01: isolated tenant-scoped behavioral validation with explicit
  dependencies, approvals, resource limits, and verification receipts. Generated
  tests and AST parsing do not establish correctness.
- [ ] COURSE-REVIEW-01: expert-reviewed domain coverage and teaching evaluation
  for beginner through expert study. Structural readiness is not pedagogy
  certification, medical advice, or proof that every requested subtopic is taught.

Preliminary assessment reliability work (not expert review or a teaching-quality
benchmark): coverage-only feedback no longer records a comprehension pass or
unlocks the gate; explicit override remains available. A recorded assessed pass
survives later coverage-only feedback. Old pass telemetry is treated as ambiguous
when the latest saved submission is coverage-only; historical telemetry without
the corresponding submission cannot establish the original assessment method.
Once coverage makes a legacy pass ambiguous, later failed attempts do not
silently restore it; a new assessed pass or explicit override remains available.
Lesson-grounded assessment refuses inputs beyond its existing 18,000-character
lesson and 12,000-character response bounds instead of silently evaluating a
prefix. Hosted submissions disclose the limit and fall back to coverage-only
feedback; the SDK reports the error. These checks do not determine whether an AI
assessment is correct, verify sources, or replace a subject expert.
Coverage-only results are also labeled in lesson recaps, reviews, resume
summaries and tutor history; they do not count as project completions or supply
confidence scores. Existing saved summaries are rebuilt for display when their
latest submission is coverage-only, without changing historical submissions.

Curriculum request propagation: the original request now reaches both outline
planning and lesson authors along with the parsed subject, preserving requested
scope such as topics after a colon. The Agent workspace identifies this as
curriculum creation and explains how to save and open it in ATLAS. This does
not guarantee that the model covers every requested topic or that a long-running
request survives a deployed proxy timeout; expert review remains open.
After a page reload, an unfinished direct agent request now shows an unknown
outcome instead of a permanent working indicator. It is not automatically
retried or marked cancelled; the original request may still be running, and
this does not provide resumable generation or establish why a request failed.
When a complete result was archived, its recorded run in the Artifact library
can now reopen the curriculum preview and explicitly save it to ATLAS without
another generation call. Previously archived curriculum outputs may appear
under their original category; filter by `curriculum_agent` to find them.
Readiness is rechecked on save, and drafts remain drafts. An interruption before
archival, an archive failure, or a result no longer retained cannot be recovered
by this feature; it does not establish or fix a deployed gateway timeout.

Curriculum retry safety: a deterministic execution-loop regression reproduced
whole-agent reexecution after a failed summary or status check, including when
the caller requested three attempts. The curriculum runtime now permits one
outer attempt, retains the failed result and its recorded verification, and
leaves other agents' retry policies unchanged. This does not disable the
existing single lesson correction for schema/teaching-check failures, prevent
an explicit new course request, or prove that a hosted request was retried.
Scripted, model-free course fixtures also probe literal requested-topic presence
and preserve successful lessons when the first or last authoring call fails.
The fixture probe is not a production coverage gate, semantic assessment, or
subject-expert factual review. The curriculum preview and readiness note now
explicitly disclose that requested-topic coverage is not verified.

### Proposed curriculum checkpoint slice (not implemented)

Pause for an architecture decision before implementing this slice. Current
generation authors synchronously and archives only after the agent returns;
the existing artifact recovery cannot restore unfinished lessons.

- Persist a private, bounded versioned record scoped to the authenticated user
  and active account, with a server-issued ID, original request, validated
  outline/lesson IDs and order, saved completed lessons, per-unit outcome,
  revision and erasure fence. Never accept ownership from the request payload.
  Explicitly define retention and deletion before storing new learner content.
- Treat the outline, each lesson and any allowed correction as separate
  provider-call units. Atomically claim and persist an in-flight marker before
  each external call; atomically save a known result and its usage before the
  next unit. Recheck account, revision, cancellation and deletion fences before
  committing any late result. Existing bounded correction and readiness rules
  remain authoritative; generation never increases mastery.
- A known completed unit is never sent again. An in-flight marker after a
  disconnect, timeout, cancellation or worker restart means outcome unknown:
  block automatic replay, show completed work and any known cost/usage, and
  require an explicit reviewed decision before a separate new paid action.
  Only treat a failure as pre-dispatch when that fact is actually established.
  The current shared provider fallback can dispatch to another provider after
  a timeout; this proposed slice must guard each leaf provider dispatch, not
  merely the outer curriculum agent loop. The present runtime does not yet
  guarantee no additional provider call after an uncertain timeout.
- Use the indexed document-review store's persisted in-flight/blocked pattern
  as prior art, not as evidence it already supports curricula. Select and test
  storage/locking that matches the actual deployment; local locks alone do not
  make multiple independent replicas safe. No background queue, live progress,
  automatic resume or new API is implied by this design.
- Acceptance: crash at each boundary, unknown provider outcome, failed
  correction, concurrent tabs/workers, account switch, cancellation, stale
  deletion/recreation, storage failure, size/retention limits, and no
  duplicate paid dispatch. Reopen is model-free; saved drafts remain drafts;
  SDK and activation contracts remain unchanged.

No numerical "9.9/10" quality guarantee is made. These changes improve observable
contracts and failure honesty; the remaining reviewed evaluations are separate
deliverables. Regenerate old drafts for content improvements; existing saved
artifacts do not receive rewritten model output.

Validation includes the full Python regression suite with paid model calls
disabled, a final 148-test agent/SDK regression run, 27 browser scenarios,
production UI build, and lint on new helpers.
Bounded live-provider checks returned two excerpt-linked research findings and
a Python patch preserving the existing function name, with passing AST checks.
Live curriculum authoring produced a 462-word introductory lesson and
manifest-derived navigation. The live test exposed forward promises despite
prompt constraints; these are now removed into separate sequence diagnostics,
teaching readiness is rechecked, and the actual next lesson is appended. This
tests output contracts, not a full expert-reviewed nine-lesson nutrition course.
The revised live outline also passed structure checks with distinct nutrition
topics spanning macronutrients, micronutrients, balanced meals, assessment, and
practical dietary changes. Exported long-form documents retain the draft warning
and omit model reasoning; traces remain separate from document content.

## Repeating the workspace checks

Run from the repository root with the project Python dependencies available:

```powershell
$env:PYTHONPATH="$PWD\src;$PWD"
python -m pytest tests\test_atlas_learning_workspace.py tests\test_agent_sandbox.py tests\test_atlas_fab_sdk.py tests\test_tutor_delivery.py -q -p no:warnings
```

For browser checks, the dedicated Playwright configuration starts and stops its
own Vite server on port 5194 with test-only settings. The browser harness supplies
its own authentication and API responses, and generated results go to a unique
temporary directory rather than tracked `test-results` files. Set `ATLAS_UI_URL`
only to reuse an already running local test server:

```powershell
npx playwright test --config=tests\atlas-workspace.playwright.config.js
```

Run `npm run build` from `ui\mad-architecht-command-center` for the production
bundle. Lecture/provider and plan-routing tasks above remain unimplemented.

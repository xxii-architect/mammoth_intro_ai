# Mad Architecht Command Center

The React/Vite frontend for MammothOS. See the [ATLAS manual](../../ATLAS_MANUAL.md)
for learning workflows and [runtime operations](../../docs/shared_runtime_operations.md)
for backend, storage and deployment procedures.

## Run locally

```powershell
Set-Location ui\mad-architecht-command-center
npm ci
npm run dev
```

Open http://localhost:5173 to preview the app.

Run these commands from the repository root; the backend must also be running
for API-backed features. Use `npm run build` in the UI directory for a
production build. It regenerates design tokens before running Vite.

## Frontend behavior and troubleshooting

- Theme styles come from the existing CSS and tokens, not Tailwind. Appearance
  is Dark-only; saved legacy preferences are migrated.
- `src/design/tokens.json` is the token source. Run `npm run tokens` after
  changing it. Trace glyphs have labels so meaning does not depend on color.
- Startup, session-check and page-render failures offer retry controls. An
  authentication failure is not the same as a signed-out session.
- HTTP errors identify status and request path. A gateway error does not by
  itself prove that frontend environment variables are missing. Same-origin
  deployments can leave API-origin variables unset when `/api` is proxied.
- Do not automatically replay failed agent POSTs: billable work or side effects
  may have occurred. Inspect the saved run and server/proxy logs first.
- The chat toolbar contains the history toggle, Agent/Classic and lane selectors,
  New Chat and additional options. Attachments, saved files, prompt templates and
  Send/Stop are in the composer; `/` opens the command/template picker.
- Module and MCP states come from the backend. A configured launcher is not a
  live verified connection; listing bridges must not start them.

## Custom logos (ATLAS FAB + MammothOS header)

You can replace the default elephant fallback by adding image files to:

`public\branding\`

- `mammoth-logo.png` → sidebar/header logo next to **MammothOS**
- `atlas-logo.png` → **ATLAS FAB** and tutor panel logo

Then refresh the UI.

## Scope + low-credit execution plan

### Scope
- Keep this UI aligned to an operator-grade tutor OS: clear status, reliable actions, auditable outputs.
- Prefer incremental upgrades that improve lesson outcomes and runtime trust.

### Lessons upgrades now live
- **Adaptive UI** toggle on the Lessons page can switch the exercise surface between code/editor, open response, checklist, and scenario-oriented layouts.
- The module catalog is no longer limited to dev/AI or wilderness-adjacent topics. Current lanes span:
  - Outdoors
  - Emergency
  - Business / Finance
  - Health / Recovery
  - Technology
  - Creative
  - Life Skills
- Category filter pills let operators narrow the lessons catalog without losing access to the full track list.

### Keep in mind
- Keep changes composable: small UI surfaces now, deeper backend logic later.
- Avoid introducing fragile dependencies when the same goal can be done with existing endpoints.

### UI state normalization updates
- Appearance is **Dark-only** while the platform is being polished; the sidebar and Settings no longer offer theme toggles.
- Saved Aurora and legacy theme values (`darker`, `midnight`) migrate to **Dark** on load, and old inline theme colors are cleared.
- The top runtime status bar is collapsed by default and remembers expand/collapse preference in browser storage.

### New local operator controls
- **Health page** now persists personal operator metrics through `/api/operator/health`.
- **Log Sale** now supports personal vs business ledger tracking plus category splits.
- **Settings** and **Pricing** now expose local profile + tier controls:
  - set `explorer`, `pro`, or `enterprise`
  - toggle **Developer Full Access** for full feature entitlements without paid billing wiring

## Production route split guidance

For the real hosted product, keep the route split strict:

- **Public**: landing, pricing, compliance, trust/docs
- **Customer authenticated**: lessons, chat, workspace dashboards, usage
- **Owner/admin only**: settings that affect tenant entitlements, developer mode, billing overrides, internal diagnostics

The UI should not rely on placeholder values for production trust surfaces. If a metric is not tenant-backed yet, label it as internal/demo-only or hide it until the backend provides the real value.

## Main operator workflows

### First-run onboarding
- A first-run checklist now appears on Home to route operators through:
  1) Manual page
  2) Terminal playbook command
  3) Agent template run
- Progress is stored locally in browser storage and can be hidden after completion.

### MammothOS Chat
- A new dedicated **Chat** page now gives you a separate native MammothOS conversation surface outside the lesson tutor loop.
- Route messages through the built-in Mammoth assistant or dispatch them to agents like **Coding Agent** and **Reasoning Agent**.
- Review a visible **Thought Trail** with branded routing steps such as request intake, herd routing, and response packaging.

### Agent Console
- Select an agent and run prompts against the live backend.
- Switch to **Plan + Execute** mode to orchestrate a multi-agent plan from one objective.
- Pick a **Plan Profile**:
  - **ATLAS-First**: plant seed + research/reflection + ops/market framing
  - **ATLAS + Coding Assistant**: keep ATLAS framing while prioritizing implementation output
  - **Coding Agent Only**: skip the ATLAS pre-brief and run a direct coding pass
  - **Balanced**: neutral orchestration profile
- For coding work, choose a **Coding Intent** such as **Patch Existing Files** or
  **Generate Code** to avoid getting only a summarize-style implementation brief.
- Use prompt templates for next implementation tests:
  - **Health module split test**
  - **Finance split test**
- Review step-by-step status and progress in the **Plan + Execute** panel.
- Use **Run Smoke Test** to execute a one-click health sweep across core agents.
- Review pass/fail, runtime status, latency, and output preview in
  **Agent Smoke Test** results.
- Turn on **Preview first** to queue coding-agent file changes instead of
  applying them immediately.
- Review queued edits in **Pending Approvals**.
- Approve a change to apply it.
- Use **Rollback Snapshots** to restore approved edits.
- Use **Run History** to replay recent prompts with their original
  agent + intent selection.
- Run History now also captures `task_id`, `trace_id`, and runtime adapter/model
  so operators can tie UI runs back to backend observability records.
- When coding output is structured, the console renders a **Coding Artifact**
  panel with Overview/Code/Tests/Docs/Diff tabs and one-click patch apply.

### Artifact Library + Task Inbox
- **Artifacts** page stores generated reports (from Mammoth Mind or ATLAS FAB)
  as readable records with timestamp, source, and content summary.
- **Task Inbox** page tracks queued workflow cards so execution does not get lost
  in long chat sessions.
- Latest assistant replies in FAB can be saved as `.md` or `.txt` reports, and
  those saves are persisted into the local artifact library.

### Internet command quick paths
- In Mammoth Mind / ATLAS FAB chat:
  - `/research <query>` for concise internet research highlights
  - `/web <url>` for a direct URL summary
- These commands are surfaced as `internet-tool` runs and are included in
  chat history with evidence metadata.

### Repo content quick paths (recommended prompting style)
- You can now prompt with plain file names (`api_server.py`, `ChatPage.jsx`) and Mammoth Mind will attempt to resolve them to tracked files.
- Relative paths are still strongest for precision:
  - `src/mammoth_os/atlas_session.py`
  - `ui/mad-architecht-command-center/src/pages/DiagnosticsPage.jsx`
- Select an authorized repository by source ID or slug; filesystem paths do
  not grant access to user repositories.
- Trust badges now read dynamic metadata from backend responses (`confidence`, `trust_metadata`, `evidence_items`) so confidence and source counts update per response.

### Coding shortcuts
When `coding_agent` is selected, shortcut templates are available for:
- `/create`
- `/write`
- `/patch`
- `/insert`

These templates are meant to help you learn the command format safely.

### ATLAS Tutor
- Resume active lessons from the left sidebar.
- View **Learning Memory** for recent lessons and latest submission feedback.
- Use Recap / Quiz / Review buttons to reinforce lessons.
- Chat with ATLAS from the right-hand tutor panel.
- Lesson/module selection should change both the active track badge and the generated lesson/exercise content. If the badge changes but the prompt stays generic, run the targeted regression tests for `atlas_modules` and `exercise_generator`.

## Account page evolution direction

### What is live now
- The **Account** page is becoming the learner's progress home:
  - editable profile
  - avatar photo or prehistoric fallback icons
  - usage + credit status
  - onboarding-to-now progress story
  - goal tracking + milestone completion
  - streak calendar heatmap
  - confidence-over-time chart per concept
  - saved wins / breakthroughs timeline
  - trophy / award system foundations

### Scaling-stage direction
- Evolve the account experience into a **community / knowledge / support** layer rather than a traditional social-media feed.
- Keep it oriented around:
  - what a learner is working on
  - what they have learned
  - where they want help
  - which strengths, milestones, and breakthroughs they can share safely
- Avoid building an attention-feed product. The long-term goal is a **supportive learning network**, not an Instagram-style content loop.

### Future community surfaces
- Community-ready profile fields:
  - what I'm learning
  - what I can help with
  - preferred collaboration style
  - support circles / study groups
- Opt-in knowledge sharing:
  - saved wins
  - breakthrough moments
  - public learning milestones
- Reputation / recognition:
  - trophies
  - awards
  - consistency badges
  - mastery-path milestones

### Product guidance
- Keep learner progress language **strength-based** and motivating.
- Do not frame encouragement around medical or diagnostic assumptions.
- As this grows, prefer tenant-safe and user-consented community features over public-by-default exposure.

## Tester auth + admin behavior (important)

How sign-in currently works:
- The login page uses **Supabase email/password sign-in**.
- Entering any email/password does **not** auto-create an account.
- Tester users must already exist in Supabase Auth (or be explicitly invited/created there first).

How per-user state separation works:
- When `MAMMOTH_REQUIRE_AUTH=true`, backend state is split per authenticated user id.
- Each tester gets a separate ATLAS state file/session state from your owner account.

How admin is resolved:
- Backend admin rights come from:
  - `MAMMOTH_ADMIN_EMAILS` / `MAMMOTH_ADMIN_EMAILS_LIST`
  - `MAMMOTH_ADMIN_USER_IDS`
  - `.mammoth/auth_admin_policy.json`
- Frontend fallback admin display checks:
  - `VITE_MAMMOTH_ADMIN_EMAILS` / `VITE_MAMMOTH_ADMIN_EMAILS_LIST`
  - This is a UI fallback only; backend remains source of truth for protected operations.

Important implication:
- Adding coworker emails to admin lists can grant broad admin/operator visibility.
- If you want coworkers to help test without Terminal/Coding-Agent mutation risk, enforce a separate owner-only policy for sensitive surfaces.

Current owner-only UI lock:
- `Agent`, `Terminal`, and `Settings` are locked behind `VITE_MAMMOTH_OWNER_EMAILS`.
- Keep only your owner email in that variable during coworker testing.
- Coworker admins can still test learner/product surfaces without gaining mutation-capable tools.

Optional beta tester visibility lane:
- Set backend `MAMMOTH_BETA_TESTER_USER_IDS` to a comma-separated user-ID allowlist.
  The backend confirms beta access in `/api/entitlements`; frontend-only email lists no longer grant it.
- Beta access permits the Agent and Mammoth Mind API surfaces without granting host/admin privileges.
  Other tier-gated backend operations keep their existing checks. Explorer testers retain the free-plan
  covered-call admission ceiling; beta access is not a paid subscription.

## Recommended startup

**Local development:**

Backend:
```powershell
.\.venv\Scripts\Activate.ps1
uvicorn api_server:app --host 127.0.0.1 --port 8000 --reload
```

Frontend:
```powershell
Set-Location ui\mad-architecht-command-center
npm run dev
```

**On the configured server — use systemd:**

```bash
sudo systemctl restart mammothos   # restart backend
sudo systemctl status mammothos    # check health
sudo systemctl reload nginx        # reload frontend proxy
```

Never start uvicorn manually on the server — it will conflict with the systemd-managed process on port 8000.

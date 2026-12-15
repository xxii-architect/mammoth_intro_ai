# SDK and frontend validation

These are engineering checks, not a substitute for reviewing changes or
accepting a release. Run commands from the repository root.

## Python Paths quality gate

The `paths-sdk-quality` CI job checks the stdlib-only Python Paths package with
pinned Ruff and mypy. Its configuration and behavior probes are:

```powershell
python -m pip install -r scripts\quality\requirements.txt pytest
python -m ruff check --config scripts\quality\paths-ruff.toml src\mammoth_os\paths
python -m mypy --config-file scripts\quality\paths-mypy.ini
$env:MAMMOTH_REQUIRE_QUALITY_TESTS = '1'
python -m pytest tests\test_paths_quality_gate.py --noconftest -q
```

These checks do not replace behavioral tests, JavaScript public type checks or
browser coverage. Python and JavaScript clients share the `mammoth.paths.v1`
contract; their response-container, SSE and saved-run guards are described in
the [Paths SDK guide](../public/mammoth_paths_sdk_guide.md).

## Workspace browser gate

The shared workspace header is exercised in `workspace-reliability.spec.js`
at 320, 390, 768 and 1280px. Mammoth Mind keeps New Chat and Chat options in
that header instead of adding another toolbar. Chat options contains assistant
selection, tool mode, coding tasks, saved chats, recursive review, run details
and deletion when available. The current assistant/mode remains readable beside
the composer. Runtime state and notifications stay accessible in the header;
compact runtime icons retain an accessible status label and full details.

`WorkspaceHeaderActions` portals page-owned controls into `WorkspaceChrome`;
conversation state and handlers stay in the page. Unmounting a page removes
its controls, and the chrome resets with the authenticated owner. Standalone
page embeds retain an inline action row. Checks cover a single compact header,
44px control targets, bounded popovers, Escape/focus return, unchanged drafts,
real New Chat requests and removal of stale controls after page navigation.
The same shell now hosts Mammoth Mind's backend-backed saved chats below app
navigation, with independently scrollable/collapsible sections rather than a
second left panel. `WorkspaceSidebarContent` portals the existing history
controller without moving conversation state into App; other pages do not show
unrelated histories. Standalone ChatPage embeds retain their history panel.
Browser checks exercise create/open/rename/delete, drafts and active-thread
restoration across page navigation, explicit read retry, rejected mutations and
late list/open/create/rename/delete responses after an authenticated owner change.
Thread changes wait for successful responses; a failed open retains the previous
conversation. Read errors remain recoverable inside the mobile drawer, which
supports Escape, focus containment/return and 44px history controls. Closed
navigation is inert, and the rest of the app is inert while the mobile drawer
is open.

The final scoped shell/sidebar polish uses `useDismissable` for nonmodal header
popovers and chat disclosures: Escape restores the trigger, while outside pointer
interaction or keyboard focus leaving the surface dismisses it without stealing
the new focus. Cancelling a thread rename takes precedence over closing the mobile
drawer. Runtime and notification details receive focus when opened; quick assist
focuses its input and retains its draft on dismissal. These changes do not alter
notification mutations, provider routing or conversation ownership.

Chat uses a centered 76ch transcript and matching composer, wrapping long text
without forcing horizontal page scrolling. Composer controls, selects, header
popovers and sidebar account controls have 44px touch targets. Short viewports
shrink the conversation card instead of placing its composer below the viewport;
textarea growth is bounded by both 220px and 30dvh. Browser cases at 320/390/430px
portrait, 844x390 landscape and desktop measure reading space, keyboard scrolling,
composer visibility, focus return and retained drafts. The existing ATLAS cases
continue to require more than 55% of the available height for reading at
320/390/430px and in focused landscape. This completes the three scoped UI slices,
not the remaining platform/hosted-staging roadmap or an accessibility certification.

The UI CI workflow runs a separate `ui-interactions` job against a
fixture-configured Vite server and local Monaco assets. It covers the ATLAS,
artifact, upload and workspace-reliability suites, and rejects focused,
missing, skipped, expected-failing, retried or failed tests.

```powershell
node --test tests\workspace-browser-reporter.test.cjs
npx --no-install playwright test --config tests\workspace-ci.playwright.config.js
```

With dependencies already installed, install the Playwright Chromium browser
if needed. Leave `ATLAS_UI_URL` unset: this gate refuses an external server.
`MAMMOTH_BROWSER_REPORT_DIR` selects a report directory; otherwise reports use
a process-specific temporary directory. Review traces, screenshots and network
details before sharing. Fixture-backed Chromium tests do not prove production
authentication, proxy behavior, paid-provider behavior or other browsers.
GitHub branch protection must separately require the check.

For approval-bound, offline owner validation and host-specific container
acceptance, including image setup and its limitations, see
[ATLAS manual: owner validation](../../ATLAS_MANUAL.md#owner-isolated-validation-and-coding-measurements).

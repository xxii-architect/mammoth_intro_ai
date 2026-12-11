# MammothOS

**A self-directed AI and software-development project exploring adaptive tutoring, multi-agent workflows, repository-aware tools, evaluation, and human approval controls.**

[Live project](https://<scrubbed-url-domain>) · [Feature handbook](docs/public/mammothos_feature_handbook.md) · [Operator manual](ATLAS_MANUAL.md) · [Platform roadmap](PLATFORM_UPGRADE_ROADMAP.md)

## Why I built this

MammothOS is an independent learning project created while I teach myself Python, AI systems, software architecture, testing, deployment, and responsible automation.

I learn best by building. Instead of treating AI as a collection of isolated prompts, I have been developing a working platform where tutoring, agent workflows, repository context, document review, approvals, persistence, and evaluation have to operate together.

This repository represents ongoing hands-on learning, not a claim of formal software-engineering education or senior professional experience. AI-assisted coding tools have been part of the development process; my work includes defining product direction, designing workflows, reviewing generated changes, debugging integrations, testing behavior, operating deployments, and documenting limitations.

## Project status

**Active alpha / portfolio project.**

The repository contains working application, SDK, testing, and deployment surfaces, but it should not be read as a finished commercial product or a security certification. Some features are experimental, some operator paths are intentionally restricted, and several hosted-product capabilities remain incomplete.

## What the project demonstrates

- Building and integrating a Python application beyond isolated scripts
- Designing agent loops with explicit plans, tool calls, observations, and bounded continuation
- Connecting AI-assisted workflows to real repository and document context
- Adding human approval gates before sensitive or mutating actions
- Distinguishing configured services from observed runtime health
- Preserving partial evidence instead of automatically replaying unknown outcomes
- Testing backend, SDK, and browser behavior through CI workflows
- Deploying and operating a FastAPI and React application
- Writing technical documentation that states both capabilities and limitations

## Major surfaces

### Mammoth Mind

A chat and agent workspace that can route requests through structured agent runs, show progress and tool activity, work with selected repository context, save outputs, and recover recorded runs.

### ATLAS learning workspace

An adaptive tutoring surface with onboarding preferences, lessons, exercises, feedback, curricula, notes, learner-state handling, and progress signals. Automated structural checks support the workflow but do not certify educational or factual correctness.

### Agent Workspace

A workspace for specialist and team workflows, including coding, research, reasoning, reflection, curriculum, and other task-focused agents. Repository edits are proposal-first for ordinary user workflows, and higher-risk owner execution paths require explicit approvals and recorded validation evidence.

### Mammoth Paths

Python and JavaScript clients for embedding agent runs, approvals, repository sources, notes, artifacts, tasks, and build-log workflows. The Python package metadata identifies the project as alpha and supports Python 3.10 or newer.

### Private document workflows

Document ingestion, indexed text browsing, bounded retrieval, saved review checkpoints, and explicit synthesis steps for supported text and office-document formats. OCR and audio/video transcription are not enabled.

## Safety and trust principles

MammothOS is designed around a few rules:

1. **No selected repository means no repository context.**
2. **User-facing repository writes are proposals, not automatic pushes.**
3. **Sensitive execution requires explicit approval.**
4. **Interrupted or uncertain work is not silently replayed.**
5. **Model output is not treated as verified truth.**
6. **Missing evidence should remain missing rather than being invented.**
7. **Health, confidence, billing, and security language should not overclaim what was actually observed.**

These controls reduce risk, but they do not make the platform a security boundary or guarantee model accuracy.

## Architecture at a glance

```text
React / Vite command center
          |
          v
FastAPI application and feature routes
          |
          +--> Mammoth Mind agent loop
          |      plan -> tool -> observe -> answer
          |
          +--> ATLAS tutoring and curriculum workflows
          |
          +--> repository, document, artifact, task, and notes services
          |
          +--> provider adapters and local fallbacks
          |
          +--> SQLite / optional PostgreSQL / Supabase-backed features
```

### Repository layout

```text
api_server.py                         FastAPI application entry point
server_routes/                        HTTP routes grouped by feature
src/mammoth_os/                       Core Python package and agent runtime
src/mammoth_os/agent_loop/            Plan/tool/observe execution loop
src/mammoth_os/recursive/             Optional planner/critic/synthesizer flow
packages/mammoth-paths/                JavaScript workspace client
ui/mad-architecht-command-center/     React and Vite frontend
mcp/                                  MCP bridge configuration
scripts/                              Deployment, migration, and quality tools
tests/                                Python, contract, and browser tests
docs/                                 Public, SDK, and operational documentation
```

## Technology

**Backend and runtime**

- Python 3.10+
- FastAPI and Uvicorn
- Pydantic
- Supabase integration
- SQLite with optional PostgreSQL-backed workflows
- OpenAI, DeepSeek, Ollama, and deterministic local adapter paths

**Frontend**

- React
- Vite
- TypeScript tooling
- Supabase client
- Monaco Editor
- Zod, DOMPurify, and Marked

**Quality and operations**

- Pytest
- Ruff and mypy checks for selected package surfaces
- Playwright browser interaction tests
- GitHub Actions release, Python, UI, and deployment workflows
- Docker-based validation experiments with explicit limitations

## Local development

### Prerequisites

- Git
- Python 3.10 or newer
- Node.js and npm
- Optional provider or service credentials for integrations you choose to enable

### 1. Clone and configure

```powershell
git clone https://<scrubbed-url-domain>/xxii-architect/mammoth_intro_ai.git
cd mammoth_intro_ai
Copy-Item .env.example .env
```

Edit `.env` locally. Never commit the real file or private credentials.

### 2. Create the Python environment

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[server,dev]"
```

### 3. Install the frontend

```powershell
npm ci
cd ui\mad-architecht-command-center
npm ci
cd ..\..
```

### 4. Start the backend

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn api_server:app --host 127.0.0.1 --port 8000 --reload
```

### 5. Start the frontend in a second terminal

```powershell
cd ui\mad-architecht-command-center
npm run dev
```

The development UI normally runs at `<scrubbed-url-domain> and the API at `<scrubbed-url-domain>.

## Validation

Representative local checks include:

```powershell
# Python tests
python -m pytest -q

# Frontend production build
cd ui\mad-architecht-command-center
npm run build
cd ..\..

# Selected Mammoth Paths quality checks
python -m pip install -r scripts\quality\requirements.txt
python -m ruff check --config scripts\quality\paths-ruff.toml src\mammoth_os\paths
python -m mypy --config-file scripts\quality\paths-mypy.ini
```

The repository also contains GitHub Actions workflows for general CI, Python tests, release guardrails, UI builds, deployment, and optional container acceptance. A green check is evidence for the scope of that check, not proof of total correctness, security, availability, or production readiness.

## SDK example

```python
from mammoth_os import MammothMind, MammothMindConfig

mind = MammothMind(
    MammothMindConfig(
        user_id="local-learner",
        adapter="local",
        audience="developer",
        mode="tutor",
    )
)

lesson = mind.start_lesson(
    "FastAPI authentication basics",
    difficulty="beginner",
)

print(lesson)
```

See the [Mammoth Mind guide](docs/atlas_fab_product_guide.md) and [Mammoth Paths guide](docs/public/mammoth_paths_sdk_guide.md) for the larger SDK surfaces.

## Current limitations

- The project is alpha and under active development.
- Hosted billing-provider integration is not complete.
- Some storage paths require single-writer or shared-disk operation; the project does not claim general multi-replica readiness.
- Private-repository support requires additional integration work.
- Model output and linked excerpts still require human review.
- Structural validation does not establish factual accuracy or safe-to-apply code.
- Docker-based checks are bounded test evidence, not proof against hostile code or kernel-level attacks.
- OCR, voice, and audio/video transcription are not enabled.
- The JavaScript package remains private to this repository.

For confirmed gaps and acceptance criteria, see the [platform upgrade roadmap](PLATFORM_UPGRADE_ROADMAP.md).

## Documentation

- [MammothOS Feature Handbook](docs/public/mammothos_feature_handbook.md)
- [Mammoth Mind User Guide](docs/public/mammoth_mind_user_guide.md)
- [Mammoth Paths SDK Guide](docs/public/mammoth_paths_sdk_guide.md)
- [ATLAS Operator Manual](ATLAS_MANUAL.md)
- [Shared Runtime Operations](docs/shared_runtime_operations.md)
- [Agent Registry and Working Conventions](AGENTS.md)
- [Platform Upgrade Roadmap](PLATFORM_UPGRADE_ROADMAP.md)

## About the builder

I am a self-taught, hands-on builder learning AI and software development through sustained project work. MammothOS is the main environment where I practice system design, Python development, frontend integration, testing, debugging, deployment, documentation, and responsible use of AI-assisted coding tools.

I do not present this repository as proof that I have mastered every technology it contains. I present it as evidence that I can pursue a difficult project, learn continuously, work through failures, document tradeoffs, and keep improving a real system.

## Responsible use

Review generated research, code, safety guidance, and educational feedback before relying on it. Do not treat model output, automated checks, confidence labels, or source links as independent verification.

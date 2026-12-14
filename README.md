# MammothOS

**A self-directed AI learning and multi-agent systems project built through curiosity, experimentation, and hands-on learning.**

MammothOS began as a hobby and a question:

> **Could AI become a genuinely individualized tutor, built around the person learning rather than forcing every person through the same path?**

That question became **ATLAS**, an adaptive learning system designed around learner goals, pacing, preferences, practice, and continued growth.

Then one question kept leading to another.

How should an AI remember a learner safely?  
How should specialized agents work together?  
When should a human approve an action?  
How should AI-generated work be evaluated?  
How should evidence differ from inference?  
What should survive when a workflow fails halfway through?  
How do you give an AI useful tools without giving it unnecessary authority?

Following those questions gradually turned a learning-platform hobby into a much broader hands-on education in **AI systems, Python, software architecture, APIs, databases, frontend development, testing, deployment, evaluation, agent orchestration, security boundaries, and human-in-the-loop design**.

MammothOS is still actively evolving.

So am I.

> **Project status:** Active development and experimentation.
>
> MammothOS represents an ongoing self-directed learning project. It is not presented as finished commercial software or as evidence that every subsystem or technology represented here has been mastered.

---

## Why I Built It

I believe every person has potential to excel somewhere.

Sometimes the difficult part is discovering where that potential is, developing confidence around it, finding the right way to learn, and having access to tools and guidance that help turn interest into ability.

Traditional learning environments cannot always adapt deeply to the individual.

AI made me curious about another possibility.

What if a tutor could adapt to the learner's goals, interests, current knowledge, strengths, difficulties, pace, and preferred way of understanding information?

What if the system could help someone keep moving toward a goal without pretending that finishing a lesson is the same thing as understanding it?

That idea became the foundation for ATLAS and eventually MammothOS.

There is a recursive quality to the project that I did not anticipate:

> **I started building an AI system intended to help people learn, and building it became one of the most demanding learning experiences I have undertaken myself. I am simultaneously the builder and one of the system's earliest learners.**

---

## Principles Behind MammothOS

MammothOS reflects values that matter to me beyond software:

**Self-motivation • Self-reliance • Resilience • Endurance • Strength • Sustainability • Safety • Curiosity • Humility • Continuous improvement**

### Self-reliance

Self-reliance does not mean knowing everything yourself.

It means developing the ability to learn, adapt, seek good information, use the right tools, recognize when help is necessary, and continue moving when the first approach fails.

### Resilience

Resilience does not mean never failing.

It means learning from failure without allowing failure to become the end of the process.

Software development has provided plenty of opportunities to practice that lesson.

### Safety

Safety does not mean avoiding difficult or powerful tools.

It means understanding consequences, defining boundaries, preserving human authority where it matters, and designing systems that make capability easier to use responsibly.

### Sustainability

A useful system should be maintainable.

That includes technical sustainability, but also learning and work practices that can survive mistakes, changing requirements, limited resources, and continued growth.

### Humility

An AI system should be honest about what it knows, what it inferred, what it verified, and what failed.

A convincing answer is not automatically a correct answer.

That principle increasingly shapes how MammothOS handles evidence, validation, failures, provenance, approvals, and system status.

### Continuous improvement

MammothOS is not built around the assumption that the first solution is the final solution.

Neither is learning.

The project is an ongoing cycle of:

**learn → build → test → fail → understand → improve**

---

# What MammothOS Is Today

MammothOS has grown into an experimental AI platform composed of several connected systems.

## ATLAS

**ATLAS is the adaptive learning and tutoring system.**

The project explores learning experiences that can incorporate:

- learner onboarding
- goals and focus areas
- pacing and learning preferences
- lessons and exercises
- practice feedback
- adaptive difficulty
- curricula
- learner context
- persistent lesson state
- research support
- notes and recall tools
- privacy and deletion controls

The goal is not merely to generate lessons.

The longer-term idea is to explore how AI can support an individual learner's path while remaining honest about evidence, assessment, uncertainty, and the limits of automation.

For deeper implementation and operator documentation, see ATLAS_MANUAL.md.

---

## Mammoth Mind

**Mammoth Mind is the primary conversational and agent-facing workspace.**

It explores how conversational AI can interact with tools and project context while remaining observable and bounded.

Work in this area includes:

- conversational AI
- agent and classic interaction modes
- repository-aware assistance
- research workflows
- attachments and saved files
- structured run history
- routing and task metadata
- tool execution
- evidence and provenance
- approval-aware actions
- user-scoped state

Mammoth Mind is where many of the project's experiments in AI/tool interaction come together.

---

## Multi-Agent Workflows

MammothOS experiments with specialized agents rather than treating every problem as a single undifferentiated model request.

The project explores:

- agent registries
- routing
- planning and execution
- specialized agent responsibilities
- structured results
- review and evaluation
- tool access
- run traces
- approval gates
- failure handling
- multi-step and multi-agent workflows

The goal is not autonomy for its own sake.

The goal is to understand how useful automation can remain **observable, bounded, testable, and accountable to a human operator**.

See AGENTS.md and AGENT_WIRING_ROADMAP.md for active engineering context.

---

## Mammoth Paths

Mammoth Paths explores programmatic access to MammothOS capabilities through SDK-style interfaces.

The broader goal is to make useful platform capabilities accessible without forcing every consumer to understand the internal agent/runtime implementation.

Paths remains part of the project's ongoing exploration of clear interfaces, permissions, tier boundaries, and reusable AI workflows.

---

## Mad Architecht Command Center

The Command Center is the web interface for interacting with MammothOS systems.

It includes surfaces for areas such as:

- Mammoth Mind
- ATLAS learning
- agent workflows
- artifacts
- task/run history
- notes
- modules
- diagnostics
- operator controls
- settings and runtime status

Frontend-specific documentation lives in ui/mad-architecht-command-center/README.md.

---

# Human-in-the-Loop by Design

One of the strongest lessons I have taken from building MammothOS is that:

> **Capability should not automatically equal authority.**

An AI system may be capable of proposing a file change, using a tool, running a workflow, or producing a confident answer.

That does not mean every action should occur automatically.

MammothOS experiments with controls including:

- approval gates
- restricted tool access
- repository access boundaries
- proposal-before-write workflows
- user-scoped state
- authentication and authorization
- validation
- run traces
- explicit failures
- cancellation boundaries
- provenance
- review before consequential operations

I am particularly interested in systems where automation can become more capable without becoming unnecessarily opaque.

---

# Evidence Over Confidence

MammothOS increasingly treats verification as different from plausibility.

A model can produce an answer that sounds correct while still being wrong.

A test can prove one behavior while leaving another unverified.

Configuration can show that a capability *should* exist without proving that the capability is currently healthy.

For that reason, the project explores distinctions between:

- configured and verified
- generated and validated
- evidence and inference
- recommendation and execution
- structural correctness and factual correctness
- failure and unknown outcome

The provenance contract documents part of this philosophy in technical form:

PROVENANCE_CONTRACT.md

---

# Architecture at a Glance

```text
                     User / Operator
                            |
                            v
                 +---------------------+
                 |   Command Center    |
                 +----------+----------+
                            |
                            v
                 +---------------------+
                 |     Backend API     |
                 +----------+----------+
                            |
              +-------------+-------------+
              |                           |
              v                           v
       +-------------+             +-------------+
       | Mammoth Mind|             |    ATLAS    |
       | AI Workspace|             |   Learning  |
       +------+------+             +------+------+
              |                           |
              +-------------+-------------+
                            |
                            v
                 +---------------------+
                 | Agent / Tool Layer  |
                 +----------+----------+
                            |
           +----------------+----------------+
           |                |                |
           v                v                v
       Research          Coding         Specialized
        Tools             Tools           Agents
           \                |                /
            +---------------+---------------+
                            |
                            v
                  +-------------------+
                  | Policy / Approval |
                  | Validation / Evals|
                  +---------+---------+
                            |
                            v
                  +-------------------+
                  | State / Storage   |
                  | Runtime / History |
                  +-------------------+
```

**Conceptual overview:** This diagram shows the major relationships in
MammothOS rather than every service, storage backend, agent, or runtime path.
Individual components vary in maturity and continue to evolve.

## What I'm Learning

MammothOS has become a practical way for me to learn by building.

Through the project, I'm continuing to develop my understanding of Python,
software architecture, APIs, databases, frontend/backend integration, AI
evaluation, agent orchestration, testing, deployment, security boundaries,
observability, and human-in-the-loop system design.

I don't consider myself an expert in all of these areas. The value of the
project for me is having real problems that force me to go beyond surface-level
familiarity: understand why something failed, test assumptions, compare
approaches, document limitations, and improve the system based on what I learn.

AI-assisted development is part of that process, but so are reviewing generated
work, debugging it, testing it, rejecting bad approaches, and gradually becoming
less dependent on tools for concepts I have learned to understand myself.

## Current Status & Limitations

MammothOS is an active development and learning project.

Some systems are implemented and regularly exercised through the application
and test suite. Others remain experimental, partially implemented, dependent on
configuration, or represented by active roadmaps.

Documentation intentionally distinguishes between concepts such as configured
capability and verified health, structural validation and factual correctness,
proposal and execution, and completed versus unknown outcomes.

The repository should be read as an evolving engineering record, not as a claim
that every documented capability is production-ready.

Active gaps and future work are tracked in the project's
[roadmap and engineering documentation](docs/README.md#active-working-context).

## Explore MammothOS

Want to go deeper?

- **Live project:** [MammothOS Command Center](https://command.truexxiisupply.com)
- **Feature Handbook:** [practical feature explanations and use cases](docs/public/mammothos_feature_handbook.md)
- **ATLAS Manual:** [adaptive learning and tutor documentation](ATLAS_MANUAL.md)
- **Mammoth Mind User Guide:** [conversational and agent workspace](docs/public/mammoth_mind_user_guide.md)
- **Mammoth Paths SDK Guide:** [programmatic platform access](docs/public/mammoth_paths_sdk_guide.md)
- **Documentation Directory:** [technical, operational, public, and agent-working documentation](docs/README.md)

Engineering roadmaps and agent-working documents remain in the repository
because they are part of the project's active development workflow.

## Still Learning

MammothOS started because I was curious about what AI could become as a learning
tool.

I didn't expect that curiosity to lead me this deeply into software development,
AI systems, agents, testing, infrastructure, safety, evaluation, and
architecture. I mostly kept following the next question that seemed worth
answering.

There is still a great deal I don't know, and that's part of what keeps the
project interesting.

MammothOS isn't a monument to having figured everything out.

**It's a record of continuing to learn, build, test, adapt, and improve.**

And I'm looking forward to seeing where the next question leads.

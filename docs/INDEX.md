# Documentation

Use this page to choose the shortest guide that answers your question.

| Guide | Audience | Covers |
| --- | --- | --- |
| [Using the skills](USING-SKILLS.md) | Skill users | Install, select, update, remove, and diagnose installs |
| [Creating skills](CREATING-SKILLS.md) | Skill authors and agents | Skill structure, frontmatter, writing rules, scripts, eval definitions, and author checklist |
| [Evaluation](EVALUATION.md) | Skill authors and reviewers | Static checks, trigger and behavior runs, fixtures, judging, grading, and result inspection |
| [Architecture](ARCHITECTURE.md) | Contributors and maintainers | Source layout, CLI components, sandbox lifecycle, trust boundaries, and result flow |
| [Contributing](CONTRIBUTING.md) | Repository contributors | Environment setup, development workflow, required gates, and runtime maintenance |

## Draft proposals

| Proposal | Status | Covers |
| --- | --- | --- |
| [Architecture inspection rework](proposals/architecture-inspection-rework.md) | Superseded by the implemented rework; kept as the record of the discussion | Collected feedback, proposed maintainability focus, check structure, and open questions |
| [Development workflow as an orchestrator](proposals/development-workflow-orchestrator.md) | Implemented; its execution half was replaced on 2026-12-09 and the document is kept as a record | Orchestrator-only session agent, dedicated writer, reviewer, sizer, implementer, triager and readiness agents, and the skills folded away |
| [Development workflow orchestrator plan](proposals/development-workflow-orchestrator-plan.md) | Carried out; its execution half was replaced on 2026-12-09 and the document is kept as a record | Task-by-task edits to the skill, the agents, the manifest, the tests and the docs |
| [PR review workflow](proposals/pr-review-workflow.md) | Implemented; kept as the record of the design | Orchestrator-only PR review: gathering, optional QA, one top-tier review with a reading map, a question loop, a findings judge, owner-voice comment drafts and approved posting |

The public [Agent Skills specification](https://agentskills.io/specification)
is the portability baseline. Rules described as repository policy are
additional constraints enforced by this project.

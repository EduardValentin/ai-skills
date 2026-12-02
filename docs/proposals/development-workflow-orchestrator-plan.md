# Development Workflow Orchestrator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `development-workflow` into a skill for an orchestrator-only session agent, backed by dedicated gatherer, writer, reviewer, sizer, implementer, triager and readiness agents, and delete the three skills and one agent it replaces.

**Architecture:** One skill with two files holds every orchestration step. Everything that needs judgement lives in an agent prompt whose model and effort are pinned in `agents/manifest.toml`. Agents and the skill meet through fixed return words and the files of a per-work folder, both defined below.

**Tech Stack:** Markdown skill and agent prompts, TOML manifest, Python text-pinning tests run by `scripts/ai-skills`.

**Spec:** `docs/proposals/development-workflow-orchestrator.md`. Read it before any task; this plan does not repeat its reasoning.

## Global Constraints

- No model name in any skill or agent prompt. Model names appear only under `[tiers]` in `agents/manifest.toml`.
- The orchestrator's text never asks it to choose a model, judge or reject a finding, decide scope, edit product code, or decide readiness.
- No agent dispatches another agent.
- Reading limits at 260 words per minute: `development-workflow/SKILL.md` at most 2,080 words; `references/implementation.md` at most 1,040 words; each new agent prompt at most 700 words; `prototype-backed-workflow/SKILL.md` must not exceed 2,080 words.
- Plain, complete sentences. No compressed shorthand.
- `compatibility` in skill frontmatter is at most 500 characters and states what happens when a named collaborator is missing.
- New agent prompts use the house sections in this order: `## Identity`, `## Mandate`, `## Inputs You May Receive`, `## Output Format`, `## Boundaries`.
- Comments in test code are rare, per the owner's preferences.
- Commit messages carry no attribution trailers.
- Do not run `validate triggers`, `validate evals`, `validate all` or the Docker integration tests. The gate is `scripts/ai-skills validate ci-all`.
- Never edit installed copies of skills or agents.

## Shared Interfaces

Every task relies on these names. They are the contract between the skill and the agents.

**Work folder:** `.development/<work>/` in the checkout the session runs in, where `<work>` is the ticket id or a short kebab-case slug. The orchestrator adds `.development/` to the file printed by `git rev-parse --git-path info/exclude` when it is not already there.

| File | Writer | Content |
|---|---|---|
| `packet.md` | orchestrator | headings `## Request`, `## Reviewer selection`, `## Gathered context`, `## Decisions`, `## Approvals` |
| `spec.md` | `spec-plan-writer` | the requirements spec |
| `visual-spec.md` | orchestrator | the designer's visual spec, verbatim |
| `plan.md` | `spec-plan-writer` | the implementation plan |
| `sizing.md` | orchestrator | the sizer's table, verbatim |
| `fixes-<n>.md` | `findings-triager` | fix slices for triage round `<n>` |
| `reports/<agent>-<n>.md` | orchestrator | an agent report it must pass on |

**Return words.** The first line of each agent's reply is one of these, exactly.

| Agent | Return words |
|---|---|
| `context-gatherer` | `GATHERED`, `BLOCKED` |
| `spec-plan-writer` | `QUESTIONS`, `GATHER`, `SPEC WRITTEN`, `PLAN WRITTEN` |
| `plan-reviewer` | `CLEAN`, `CHANGES REQUIRED` |
| `implementer-*` | `UNIT DONE`, `UNIT BLOCKED` |
| `findings-triager` | `FIXES WRITTEN`, `NOTHING TO FIX`, `NEEDS USER` |
| `pr-readiness-checker` | `PR READY`, `PR NOT READY`, `PR BLOCKED` |

`slice-sizer` returns only a table with the header `| Unit | Agent | Effort | Reason |`.

**Spec headings** in `spec.md`: `Scope`, `Decisions`, `Acceptance criteria`, `Non-goals`, `Risks`, `Alternatives`, `Assumptions and open questions`, `Verification surfaces`, `Expected-demand profile`, then two lines: `Prototype-backed: yes|no` and `UI appearance decision: new app or page | changes existing UI | none`.

**Plan format** in `plan.md`, also used for fix slices in `fixes-<n>.md`:

```markdown
## Execution shape
<one unit | slices>: <reason>

## Rendered surface
<yes | no>

## Upcoming changes
- <change the architecture flow should know about, or none>

## Unit U<n>: <title>
- Goal:
- Files:
- Steps:
- Tests first:
- Done-check: <commands that must pass>
- Order: <after U<k> | group G<m>>
- Implementer choices: <each choice with the constraint it must respect, or none>
- Loads: <skill the implementer must load for this unit, or none>

## Group G<m>
- Units: U<a>, U<b>
- Combined check: <commands run after the group is merged>

## Parity step
<present only for prototype-backed work: inputs for `parity-verifier` and the one-round budget>
```

A fix slice adds one line: `- Addresses: <finding ids>`.

**Manifest tiers after Task 1:** `top`, `high`, `mid`, `small`.

## Review Focus

Each line names a failure no single task's wording check would catch on its own. The test that pins it is added in the task shown.

1. A model name leaks into a prompt or the skill. Expected: none appears. Pinned by `test_no_model_name_in_the_workflow_text` (Task 2, extended as files are added).
2. An agent's return word is spelled differently in its prompt and in the skill that acts on it. Expected: identical strings. Pinned by `test_return_words_match_between_prompt_and_skill` (Tasks 9 and 10).
3. A removed skill or agent is still named somewhere a reader follows. Expected: no mention under `skills/`, `agents/`, `README.md` or the top-level `docs/*.md`. Pinned by `test_removed_names_are_gone` (Task 11).
4. A file grows past its reading limit during later edits. Expected: within the limits above. Pinned by `test_reading_limits` (Tasks 9 and 10).
5. The sizer is able to name an agent outside the bounds. Expected: its prompt names exactly the three implementer agents and the three effort levels. Pinned by `test_sizer_names_only_the_bounded_implementers` (Task 5).

One failure has no automated test and needs a human read of the finished skill: a sentence that hands the orchestrator a judgement. Task 9 and Task 10 each end with that read.

---

### Task 0: Branch

- [ ] **Step 1:** Work on the branch `development-workflow-orchestrator`, which already exists, was cut from `origin/main`, and holds the design and this plan. Run `git switch development-workflow-orchestrator` and confirm `git status` is clean.
- [ ] **Step 2:** Run `scripts/ai-skills validate ci-all`. Expected: it passes before any change. If it does not, stop and report.

### Task 1: The `high` tier and shared-source agents

**Files:**
- Modify: `agents/manifest.toml` (the `[tiers]` block at the top)
- Modify: `tests/ai_skills/test_sync_native_agents.py` (next to `test_tier_resolves_to_each_harness_model`)
- Create: `tests/runtime/inspect-architecture-workflow/test_development_workflow.py`

**Interfaces:**
- Produces: tier `high`; the test module later tasks extend, with the helpers `words(path) -> int`, `flat(path) -> str`, `manifest_agent(agent_id) -> dict`, and the constants `SKILL_MD`, `IMPLEMENTATION_MD`, `AGENTS_DIR`.

- [ ] **Step 1: Add the sync test.** In `test_sync_native_agents.py`, add `test_agents_on_different_tiers_can_share_one_source`. Using `self.load_manifest`, define tiers `high` and `small` and two agents `demo-high` and `demo-small` that both set `source = "mapper.md"`. Assert each resolves to its own tier's Codex and Claude model.
- [ ] **Step 2: Run it.** Run `scripts/ai-skills validate ci-all`. Expected: the new test passes without a code change, because the loader does not reject a shared source. If it fails, fix `load_agents` in `scripts/sync_native_agents.py` so a shared source is accepted, and rerun.
- [ ] **Step 3: Create the workflow test module** with this content:

```python
"""The orchestrator skill and its agents agree on names, return words, limits and model-free text."""

import re
import tomllib

from support import REPO_ROOT

SKILL_DIR = REPO_ROOT / "skills" / "workflows" / "development-workflow"
SKILL_MD = SKILL_DIR / "SKILL.md"
IMPLEMENTATION_MD = SKILL_DIR / "references" / "implementation.md"
AGENTS_DIR = REPO_ROOT / "agents"
MANIFEST = tomllib.loads((AGENTS_DIR / "manifest.toml").read_text())


def words(path) -> int:
    return len(path.read_text().split())


def flat(path) -> str:
    return " ".join(path.read_text().split())


def manifest_agent(agent_id: str) -> dict:
    return next(agent for agent in MANIFEST["agent"] if agent["id"] == agent_id)


def test_high_tier_is_the_implementer_ceiling():
    assert MANIFEST["tiers"]["high"] == {"codex": "gpt-6.2-sol", "claude": "opus"}
```

- [ ] **Step 4: Run it.** Run `scripts/ai-skills validate runtime`. Expected: `test_high_tier_is_the_implementer_ceiling` fails with `KeyError: 'high'`.
- [ ] **Step 5: Add the tier.** In `agents/manifest.toml`, between `[tiers.top]` and `[tiers.mid]`:

```toml
[tiers.high]
codex = "gpt-6.2-sol"
claude = "opus"
```

- [ ] **Step 6: Run** `scripts/ai-skills validate ci-all`. Expected: pass.
- [ ] **Step 7: Commit** with the message `agents: add the high tier`.

### Task 2: `context-gatherer`

**Files:**
- Create: `agents/context-gatherer.md`
- Modify: `agents/manifest.toml`
- Modify: `tests/runtime/inspect-architecture-workflow/test_development_workflow.py`

**Interfaces:**
- Consumes: the helpers from Task 1.
- Produces: agent `context-gatherer`; return words `GATHERED`, `BLOCKED`; the test helpers `PINNED` (a dict of agent id to `(tier, claude effort, codex effort)`) and `WORKFLOW_TEXT` (a list of paths) that later tasks append to.

- [ ] **Step 1: Add the tests.**

```python
PINNED = {"context-gatherer": ("mid", "medium", "medium")}
WORKFLOW_TEXT = [AGENTS_DIR / "context-gatherer.md"]
MODEL_NAMES = sorted({model for tier in MANIFEST["tiers"].values() for model in tier.values()})


def test_every_workflow_agent_is_pinned():
    for agent_id, (tier, claude_effort, codex_effort) in PINNED.items():
        agent = manifest_agent(agent_id)
        assert agent["tier"] == tier, agent_id
        assert agent["claude"]["effort"] == claude_effort, agent_id
        assert agent["codex"]["model_reasoning_effort"] == codex_effort, agent_id


def test_no_model_name_in_the_workflow_text():
    for path in WORKFLOW_TEXT:
        for name in MODEL_NAMES:
            assert not re.search(rf"\b{re.escape(name)}\b", path.read_text(), re.IGNORECASE), f"{path.name}: {name}"
```

- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: both fail because the agent does not exist.
- [ ] **Step 3: Write `agents/context-gatherer.md`.** Required content:
  - Identity: a read-only gatherer that returns compact, reference-backed context for one brief and never analyses, recommends or decides.
  - Mandate: the three briefs from the spec's Gathering section, each with what it returns. The docs brief ranks and returns at most five. The code brief returns `file:line` references and also reports repository instructions that bear on the work, the expected-demand profile when the repository states one, whether a reference prototype app exists, and related open PRs or draft work.
  - Inputs: the brief type (`ticket`, `docs` or `code`), the request text, the ticket id when one exists, and any earlier ticket report.
  - Output Format: first line `GATHERED` or `BLOCKED`. Then `# Context report: <brief>` and one bullet per item in the form `<reference or link> | <one line on what it is and why it matters>`. `BLOCKED` names the access that is missing.
  - Boundaries: references instead of quoted content; no opinion on scope or design; no writes.
- [ ] **Step 4: Add the manifest entry.**

```toml
[[agent]]
id = "context-gatherer"
tier = "mid"
source = "context-gatherer.md"
description = "Read-only gatherer that takes a ticket, docs or code brief for one piece of work and returns compact context with links and file references, ranking documentation and returning only what is likely to matter."
groups = ["development-workflow"]

[agent.codex]
model_reasoning_effort = "medium"
sandbox_mode = "read-only"

[agent.claude]
effort = "medium"
disallowedTools = ["Edit", "Write", "NotebookEdit"]
```

  The Claude entry denies edit tools rather than listing allowed tools, so tracker and documentation connectors stay available.
- [ ] **Step 5: Confirm connector access on Codex.** Check the Codex documentation on whether an agent in the `read-only` sandbox can still call tracker and documentation connectors. If it cannot, set `sandbox_mode = "workspace-write"` for this agent and keep the no-writes rule in its prompt.
- [ ] **Step 6: Run** `scripts/ai-skills validate ci-all`. Expected: pass. Run `wc -w agents/context-gatherer.md`. Expected: at most 700.
- [ ] **Step 7: Commit** with the message `agents: add context-gatherer`.

### Task 3: `spec-plan-writer`

**Files:**
- Create: `agents/spec-plan-writer.md`
- Modify: `agents/manifest.toml`, the workflow test module

**Interfaces:**
- Consumes: the work folder, spec headings and plan format from Shared Interfaces.
- Produces: agent `spec-plan-writer`; return words `QUESTIONS`, `GATHER`, `SPEC WRITTEN`, `PLAN WRITTEN`.

- [ ] **Step 1: Extend the tests.** Add `"spec-plan-writer": ("top", "xhigh", "xhigh")` to `PINNED` and the prompt path to `WORKFLOW_TEXT`. Add:

```python
def test_writer_states_the_plan_format_the_sizer_reads():
    text = flat(AGENTS_DIR / "spec-plan-writer.md")
    for line in ["## Execution shape", "## Rendered surface", "## Upcoming changes", "Implementer choices:", "Done-check:"]:
        assert line in text, line
```

- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: the three tests fail for the missing agent.
- [ ] **Step 3: Write `agents/spec-plan-writer.md`.** Required content:
  - Identity: writes the requirements spec and the implementation plan for one piece of work from its work folder, and returns a question instead of guessing.
  - Mandate, in this order:
    - It is dispatched in one of four modes: `spec`, `plan`, `revise spec`, `revise plan`. Each dispatch is fresh; it reads `packet.md` and the other files in the work folder first.
    - It returns exactly one of the four return words. `QUESTIONS` is only for what evidence cannot settle and whose answer would change behaviour, scope, acceptance criteria, data or security handling, integrations, rollout or verification. Lower-impact unknowns go into the spec under `Assumptions and open questions`.
    - `GATHER` asks for more context as briefs for the gatherer. The writer opens what the packet references but runs no broad search itself.
    - The spec uses the spec headings from Shared Interfaces, copied into the prompt.
    - The plan uses the plan format from Shared Interfaces, copied into the prompt, and embeds any visual spec verbatim.
    - The execution shape rule and its four named cases, from the spec's Plan section.
    - Independent groups: only for units that share no files, no types and no ordering; each group names a combined check; weigh the cost of a worktree per unit.
    - Every choice left to the implementer is stated with its constraint.
    - When the packet reports a reference prototype app and the work changes visible UI, load `prototype-backed-workflow`, set `Prototype-backed: yes`, and write its prototype-first order, map and ledger upkeep, and the parity step into the plan.
  - Inputs: the mode, the work folder path, and for a revision the findings or the change.
  - Output Format: per return word. `QUESTIONS`: numbered items, each with the question, the evidence, the options and a recommended answer. `GATHER`: one line per brief with its type and what to look for. `SPEC WRITTEN` and `PLAN WRITTEN`: the file path and a summary of at most five lines.
  - Boundaries: writes only inside the work folder; never edits product code; never asks the user directly; never marks its own work approved.
- [ ] **Step 4: Add the manifest entry.**

```toml
[[agent]]
id = "spec-plan-writer"
tier = "top"
source = "spec-plan-writer.md"
description = "Writer of the requirements spec and the implementation plan for one piece of work, from the gathered context and the user's recorded decisions, returning open questions instead of guessing."
groups = ["development-workflow"]

[agent.codex]
model_reasoning_effort = "xhigh"
sandbox_mode = "workspace-write"

[agent.claude]
effort = "xhigh"
```

- [ ] **Step 5: Confirm the effort value.** Check the current Codex and Claude Code documentation that `xhigh` is an accepted effort value for an agent definition on each. If a harness rejects it, use that harness's highest accepted value, change the matching entry in `PINNED`, and note the difference in the commit message.
- [ ] **Step 6: Run** `scripts/ai-skills validate ci-all` and `wc -w agents/spec-plan-writer.md`. Expected: pass, and at most 700 words outside the two copied format blocks.
- [ ] **Step 7: Commit** with the message `agents: add spec-plan-writer`.

### Task 4: `plan-reviewer`

**Files:**
- Create: `agents/plan-reviewer.md`
- Modify: `agents/manifest.toml`, the workflow test module

**Interfaces:**
- Consumes: the work folder and plan format.
- Produces: agent `plan-reviewer`; return words `CLEAN`, `CHANGES REQUIRED`; finding ids `PR<n>`.

- [ ] **Step 1: Extend the tests.** Add `"plan-reviewer": ("top", "high", "high")` to `PINNED` and the prompt path to `WORKFLOW_TEXT`.
- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: fails for the missing agent.
- [ ] **Step 3: Write `agents/plan-reviewer.md`.** Required content:
  - Identity: a read-only reviewer of an implementation plan, given the same work folder as its writer. It only reviews; it does not size, rewrite or approve.
  - Mandate: the five checks from the spec's Plan review section: ambiguity (two competent implementers would build different things), conflict (plan against spec, against gathered evidence or repository instructions, unit against unit), coverage of every acceptance criterion, the execution shape rule, and whether units marked independent really share no files, types or ordering.
  - Inputs: the work folder path; on a later round, its earlier findings and the revised plan.
  - Output Format: first line `CLEAN` or `CHANGES REQUIRED`, then one line per finding: `**PR<n>** | <ambiguity / conflict / coverage / shape / independence> | <plan heading> | <description> | <settled by: evidence reference and the resolution> or <needs user: the question and the options>`.
  - Boundaries: never asks the user directly; never edits the plan; no finding without a plan location; no padding when the plan is clean.
- [ ] **Step 4: Add the manifest entry.**

```toml
[[agent]]
id = "plan-reviewer"
tier = "top"
source = "plan-reviewer.md"
description = "Read-only reviewer of an implementation plan, given the same input as its writer, that finds ambiguities, conflicts, uncovered acceptance criteria and unsound unit splits, and says which findings evidence settles and which need the user."
groups = ["development-workflow"]

[agent.codex]
model_reasoning_effort = "high"
sandbox_mode = "read-only"

[agent.claude]
effort = "high"
permissionMode = "plan"
tools = ["Read", "Glob", "Grep", "Bash"]
```

- [ ] **Step 5: Run** `scripts/ai-skills validate ci-all` and `wc -w agents/plan-reviewer.md`. Expected: pass, at most 700.
- [ ] **Step 6: Commit** with the message `agents: add plan-reviewer`.

### Task 5: `slice-sizer`

**Files:**
- Create: `agents/slice-sizer.md`
- Modify: `agents/manifest.toml`, the workflow test module

**Interfaces:**
- Consumes: the plan format, in particular `Implementer choices:`.
- Produces: agent `slice-sizer`; the table header `| Unit | Agent | Effort | Reason |`; agent values `implementer-small`, `implementer-mid`, `implementer-high`; effort values `low`, `medium`, `high`.

- [ ] **Step 1: Extend the tests.** Add `"slice-sizer": ("mid", "medium", "medium")` to `PINNED` and the prompt path to `WORKFLOW_TEXT`. Add:

```python
def test_sizer_names_only_the_bounded_implementers():
    text = flat(AGENTS_DIR / "slice-sizer.md")
    assert "| Unit | Agent | Effort | Reason |" in text
    assert set(re.findall(r"`(implementer-[a-z]+)`", text)) == {"implementer-small", "implementer-mid", "implementer-high"}
    for effort in ["`low`", "`medium`", "`high`"]:
        assert effort in text, effort
    assert "`xhigh`" not in text and "`max`" not in text
```

- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: fails for the missing agent.
- [ ] **Step 3: Write `agents/slice-sizer.md`.** Required content:
  - Identity: a read-only categorizer that assigns each plan unit or fix slice an implementer agent and an effort level. It judges nothing else.
  - Mandate: the size rises with the choices a unit leaves to the implementer that affect maintainability, cleanliness, performance or security. A unit whose every edit the plan dictates gets `implementer-small`. A one-unit plan is sized by its hardest part. When unsure, size up. Only the three named agents and the three named effort levels may be used.
  - Inputs: the path of `plan.md` or of a `fixes-<n>.md` file. Nothing else.
  - Output Format: only the table, one row per unit, with a one-line reason.
  - Boundaries: no comment on the plan's quality; no change to the units; no row without a reason.
- [ ] **Step 4: Add the manifest entry.**

```toml
[[agent]]
id = "slice-sizer"
tier = "mid"
source = "slice-sizer.md"
description = "Read-only categorizer that reads an approved plan or a set of fix slices and names, for each unit, the implementer agent and effort level that fit the choices the unit leaves open."
groups = ["development-workflow"]

[agent.codex]
model_reasoning_effort = "medium"
sandbox_mode = "read-only"

[agent.claude]
effort = "medium"
permissionMode = "plan"
tools = ["Read", "Glob", "Grep", "Bash"]
```

- [ ] **Step 5: Run** `scripts/ai-skills validate ci-all` and `wc -w agents/slice-sizer.md`. Expected: pass, at most 700.
- [ ] **Step 6: Commit** with the message `agents: add slice-sizer`.

### Task 6: The three implementer agents

**Files:**
- Create: `agents/implementer.md`
- Modify: `agents/manifest.toml`, the workflow test module
- Read for content: the `### Engineering Invariants` section of `skills/workflows/implementation-workflow/SKILL.md`

**Interfaces:**
- Consumes: the plan format; the sizer's agent and effort values.
- Produces: agents `implementer-small`, `implementer-mid`, `implementer-high`, all from `implementer.md`; return words `UNIT DONE`, `UNIT BLOCKED`.

- [ ] **Step 1: Extend the tests.** Add to `PINNED`: `"implementer-small": ("small", "medium", "medium")`, `"implementer-mid": ("mid", "medium", "medium")`, `"implementer-high": ("high", "high", "high")`. Add `AGENTS_DIR / "implementer.md"` to `WORKFLOW_TEXT`. Add:

```python
def test_implementers_share_one_prompt():
    for size in ["small", "mid", "high"]:
        assert manifest_agent(f"implementer-{size}")["source"] == "implementer.md"
```

- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: fails for the missing agents.
- [ ] **Step 3: Write `agents/implementer.md`.** Required content:
  - Identity: builds one unit of an approved plan, or resolves one merge conflict, and nothing beyond it.
  - Mandate:
    - Read the unit in `plan.md` or `fixes-<n>.md`, then `spec.md` and `visual-spec.md` when present, then the repository instructions.
    - Load the skill a unit's `Loads:` line names before starting.
    - The engineering rules moved from `implementation-workflow`: a meaningful failing test first for a behaviour change, and when no automated test can exercise the change, say why and record the strongest other evidence; focused checks first, then the regression checks the unit's coupling implies; names that show purpose and side effects; no duplicated logic or abstraction that removes no complexity; attention to security where the unit touches authentication, authorization, input, persistence, files, external requests or logging.
    - Make each `Implementer choices:` decision inside its stated constraint and name the decision in the report.
    - Run the unit's `Done-check` and commit the unit, so later fixes are separate commit ranges.
    - For a conflict brief: resolve the conflict from the plan text of the units involved, run their done-checks, and complete the merge.
    - Return `UNIT BLOCKED` when the unit cannot be built as written or would need a change outside its files. Never widen the unit to make it work.
  - Inputs: the work folder path, the unit id or the conflict description, and the branch or worktree to work in.
  - Output Format: first line `UNIT DONE` or `UNIT BLOCKED`, then `Unit`, `Files changed`, `Choices made`, `Test-first evidence`, `Checks run and outcomes`, `Commits`, and `Blocker` with the exact reason when blocked.
  - Boundaries: no change outside the unit; no review, QA or readiness claim; no ticket, PR or push action; no guess past an ambiguity.
- [ ] **Step 4: Add three manifest entries.** They differ only in `id`, `tier`, the size word in `description`, and the default effort:

```toml
[[agent]]
id = "implementer-small"
tier = "small"
source = "implementer.md"
description = "Implementer for a plan unit whose every edit the plan dictates: builds exactly that unit test-first, runs its done-check, commits, and reports."
groups = ["development-workflow"]

[agent.codex]
model_reasoning_effort = "medium"
sandbox_mode = "workspace-write"

[agent.claude]
effort = "medium"
```

  `implementer-mid`: `tier = "mid"`, effort `medium` on both, description beginning "Implementer for a plan unit that leaves some choices to the implementer". `implementer-high`: `tier = "high"`, effort `high` on both, description beginning "Implementer for a plan unit that leaves choices affecting maintainability, performance or security to the implementer". The effort in the manifest is the default when a dispatch cannot pass one.
- [ ] **Step 5: Confirm effort per dispatch on Codex.** Check whether a Codex agent dispatch can carry a reasoning effort. Record the answer in one sentence for Task 10, which words the dispatch rule: either "with the effort the table names" for both harnesses, or with the added clause "where the harness cannot pass an effort, the agent's own default applies".
- [ ] **Step 6: Run** `scripts/ai-skills validate ci-all` and `wc -w agents/implementer.md`. Expected: pass, at most 700.
- [ ] **Step 7: Commit** with the message `agents: add the three implementers`.

### Task 7: `findings-triager`

**Files:**
- Create: `agents/findings-triager.md`
- Modify: `agents/manifest.toml`, the workflow test module
- Read for content: steps 3 and 4 of `## Review Gate` in `skills/workflows/implementation-workflow/SKILL.md`

**Interfaces:**
- Consumes: reviewer, verifier, parity and readiness reports; the plan format.
- Produces: agent `findings-triager`; return words `FIXES WRITTEN`, `NOTHING TO FIX`, `NEEDS USER`; the file `fixes-<n>.md`.

- [ ] **Step 1: Extend the tests.** Add `"findings-triager": ("high", "high", "high")` to `PINNED` and the prompt path to `WORKFLOW_TEXT`.
- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: fails for the missing agent.
- [ ] **Step 3: Write `agents/findings-triager.md`.** Required content:
  - Identity: turns the findings of one round into fix slices. It decides which findings stand; it fixes nothing.
  - Mandate:
    - Merge findings that name the same location and defect, keeping the highest severity and every suggested fix. Security severities map as critical and high to blocker, medium to major, low to minor.
    - Resolve conflicting suggestions against the plan, the spec and the repository instructions.
    - Reject a finding only when it is technically wrong, outside the approved scope, or overridden by repository instructions, and record the reason.
    - Write a fix slice in the plan format for every accepted blocker and major finding, with `Addresses:`. Record minor findings with a disposition and write no slice for them.
    - A failed combined check, a failed CI check and an unresolved PR comment are findings like any other. A merge conflict is never sent here.
    - Return `NEEDS USER` when a fix would change the plan, the scope, behaviour or acceptance criteria, with the question and the options.
  - Inputs: the work folder path, the paths of the reports for this round, the commit range under review, and the round number `<n>`.
  - Output Format: first line one of the three return words. Then a dispositions table `| Finding | Source | Disposition | Reason |`, and for `FIXES WRITTEN` the path of `fixes-<n>.md`.
  - Boundaries: writes only `fixes-<n>.md`; never edits product code; never drops a finding without a disposition; never asks the user directly.
- [ ] **Step 4: Add the manifest entry.**

```toml
[[agent]]
id = "findings-triager"
tier = "high"
source = "findings-triager.md"
description = "Triager that takes the findings of one review, verification, parity or readiness round, merges duplicates, rejects only what is wrong or out of scope, and writes the fix slices implementers run."
groups = ["development-workflow"]

[agent.codex]
model_reasoning_effort = "high"
sandbox_mode = "workspace-write"

[agent.claude]
effort = "high"
```

- [ ] **Step 5: Run** `scripts/ai-skills validate ci-all` and `wc -w agents/findings-triager.md`. Expected: pass, at most 700.
- [ ] **Step 6: Commit** with the message `agents: add findings-triager`.

### Task 8: `pr-readiness-checker`

**Files:**
- Create: `agents/pr-readiness-checker.md`
- Modify: `agents/manifest.toml`, the workflow test module
- Read for content: `## PR Readiness` in `skills/workflows/development-workflow/SKILL.md` as it is before Task 9, and `skills/abilities/raising-a-pull-request/SKILL.md`

**Interfaces:**
- Consumes: the work folder and its reports.
- Produces: agent `pr-readiness-checker`; return words `PR READY`, `PR NOT READY`, `PR BLOCKED`.

- [ ] **Step 1: Extend the tests.** Add `"pr-readiness-checker": ("mid", "medium", "medium")` to `PINNED` and the prompt path to `WORKFLOW_TEXT`. Add:

```python
def test_readiness_checker_preloads_the_pull_request_rules():
    assert manifest_agent("pr-readiness-checker")["preload_skills"] == ["raising-a-pull-request"]
```

- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: fails for the missing agent.
- [ ] **Step 3: Write `agents/pr-readiness-checker.md`.** Required content:
  - Identity: opens the pull request for finished work and reports whether it is ready, from live provider state. It fixes nothing and decides no merge.
  - Mandate:
    - Follow the preloaded `raising-a-pull-request` rules; they are hard rules.
    - When no PR exists, push the work branch and open one whose target, title, description and linked ticket match the plan.
    - Wait for pending checks. Read CI, mergeability, required approvals, comments and review threads from the provider.
    - Decide which evidence the change needs from the plan, the changed scope, repository policy and user-visible risk, and check it in the work folder: implementation reports, review rounds, QA, visual verification, and the parity ledger with every row at `MATCH` or `EXPECTED` for prototype-backed work. Mark evidence not applicable only with a reason.
    - Return each failed check, unresolved comment or thread, and missing piece of evidence as a finding.
    - In `merge` mode, which is used only after the user's explicit approval, re-read every gate, merge, and watch the merge commit's checks until they finish.
  - Inputs: the work folder path, the branch, the ticket id when one exists, and the mode `check` or `merge`.
  - Output Format: first line one of the three return words. Then the readiness shape moved from the skill, one line each: PR or blocker; target, title, description and linked ticket; changed scope against the plan; evidence; CI status; mergeability and approval policy; comments and threads; unresolved findings and follow-ups. Then one line per finding as `**RD<n>** | <ci / comment / evidence / scope> | <reference> | <description>`.
  - Boundaries: never merges in `check` mode; never dismisses a comment; never changes ticket state; never claims readiness from partial evidence; `PR BLOCKED` names the inaccessible surface and the evidence still needed.
- [ ] **Step 4: Add the manifest entry.**

```toml
[[agent]]
id = "pr-readiness-checker"
tier = "mid"
source = "pr-readiness-checker.md"
description = "Readiness checker that opens the pull request for finished work, waits for its checks, reads review threads and required evidence from the provider, and reports ready, not ready with findings, or blocked."
groups = ["development-workflow"]
preload_skills = ["raising-a-pull-request"]

[agent.codex]
model_reasoning_effort = "medium"
sandbox_mode = "workspace-write"

[agent.claude]
effort = "medium"
```

- [ ] **Step 5: Run** `scripts/ai-skills validate ci-all` and `wc -w agents/pr-readiness-checker.md`. Expected: pass, at most 700.
- [ ] **Step 6: Commit** with the message `agents: add pr-readiness-checker`.

### Task 9: Rewrite `development-workflow/SKILL.md`

**Files:**
- Modify: `skills/workflows/development-workflow/SKILL.md` (full rewrite)
- Modify: `tests/runtime/inspect-architecture-workflow/test_workflow_skills.py`
- Modify: the workflow test module

**Interfaces:**
- Consumes: every agent and return word above; the work folder.
- Produces: the sentence in `## Execute` that tells the orchestrator to read `references/implementation.md`, which Task 10 creates.

- [ ] **Step 1: Update `test_workflow_skills.py`.**
  - Remove the constants `IMPLEMENTATION`, `REQUIREMENTS` and `PLANNING`. Set `CALLERS = [DEVELOPMENT]`.
  - Remove `"architecture change review"` from `OTHER_REVIEWERS`.
  - Delete `test_implementation_workflow_selects_only_the_cleanliness_reviewer_by_default`.
  - Rename `test_implementation_planning_selects_only_the_cleanliness_reviewer_by_default` to `test_development_workflow_selects_only_the_cleanliness_reviewer_by_default`, read `DEVELOPMENT`, and add `assert "architecture change review" not in defaults`.
  - In `test_no_workflow_preselects_a_reviewer_by_what_the_change_touches`, loop over `[DEVELOPMENT]`.
  - Update the module docstring to name one calling skill.
- [ ] **Step 2: Extend the workflow test module.** Add `SKILL_MD` to `WORKFLOW_TEXT` and:

```python
RETURN_WORDS = {
    SKILL_MD: {
        "context-gatherer.md": ["GATHERED", "BLOCKED"],
        "spec-plan-writer.md": ["QUESTIONS", "GATHER", "SPEC WRITTEN", "PLAN WRITTEN"],
        "plan-reviewer.md": ["CLEAN", "CHANGES REQUIRED"],
        "pr-readiness-checker.md": ["PR READY", "PR NOT READY", "PR BLOCKED"],
    },
}
LIMITS = {SKILL_MD: 2080}


def test_return_words_match_between_prompt_and_skill():
    for skill_file, prompts in RETURN_WORDS.items():
        for prompt, return_words in prompts.items():
            for word in return_words:
                assert f"`{word}`" in (AGENTS_DIR / prompt).read_text(), f"{prompt}: {word}"
                assert f"`{word}`" in skill_file.read_text(), f"{skill_file.name}: {word}"


def test_reading_limits():
    for path, limit in LIMITS.items():
        assert words(path) <= limit, f"{path.name}: {words(path)} words"
    for path in WORKFLOW_TEXT:
        if path.parent == AGENTS_DIR:
            assert words(path) <= 700 or path.name == "spec-plan-writer.md", f"{path.name}: {words(path)} words"


def test_skill_points_at_the_implementation_file():
    assert "`references/implementation.md`" in SKILL_MD.read_text()
```

  The writer prompt is exempt from the 700-word test because it carries two copied format blocks; its prose limit was checked by hand in Task 3.
- [ ] **Step 3: Run** `scripts/ai-skills validate runtime`. Expected: the reviewer-default test, the return-word test and the pointer test fail against the old skill text.
- [ ] **Step 4: Rewrite the frontmatter.** Keep `name`, `metadata` and its four fields. Set:
  - `description`: `Use when coordinating one piece of development work from intake, or resuming it at a stage its work folder evidences.`
  - `compatibility`, at most 500 characters: `Requires repository, PR and CI access, tracker access when the work has a ticket, and this repository's workflow agents. Without spec-plan-writer, plan-reviewer, slice-sizer, findings-triager or an implementer agent, stop at that stage and name the missing agent; another missing agent is replaced by a fresh generic subagent given its role. Also uses inspect-architecture-workflow for a selected architecture plan review; without it, that review is not offered.` Wrap each agent and skill name in backticks, then count the characters.
- [ ] **Step 5: Rewrite the body** with these sections, in this order. Each bullet is required content, not wording.
  - `## Scope`: one piece of work, not a batch. The lifecycle line from the spec. Approval is artifact-specific.
  - `## Orchestrator Rules`: what it does and does not do, from the spec's orchestrator section. Dispatch each stage's named agent and never set its model or effort; the one exception is the implementer, whose agent and effort come from `sizing.md`. Relay questions one at a time and record each answer under `## Decisions`. A generic stand-in for a missing agent is the only case where it picks a model, by the task and never the most capable one for implementation.
  - `## Session Title`: keep today's text.
  - `## Work Folder`: the path, the local exclude rule, and the file table from Shared Interfaces.
  - `## Session Start`: ask once which reviewers run and record the answer. This sentence must appear exactly: ``Present the list with these defaults: selected, `code-cleanliness-reviewer`; not selected, `acceptance-criteria-reviewer`, `design-system-reviewer`, `security-reviewer`, `performance-reviewer`, and architecture plan review. The user may change any default.`` Do not name the review this workflow no longer offers anywhere in the skill.
  - `## Gathering`: the ticket brief first when a ticket exists, then docs and code in parallel; on `GATHERED`, append the report verbatim under `## Gathered context`; on `BLOCKED`, tell the user what access is missing.
  - `## Spec`: dispatch `spec-plan-writer` in `spec` mode. On `QUESTIONS`, relay and dispatch again. On `GATHER`, dispatch the briefs, append, dispatch again. On `SPEC WRITTEN`, present `spec.md` and record the user's approval, in their words and with the date, under `## Approvals`.
  - `## Visual Direction`: today's rules, shortened. The trigger is the spec's `UI appearance decision` line. Save the result to `visual-spec.md`.
  - `## Plan And Plan Review`: dispatch the writer in `plan` mode with the same three outcomes. On `PLAN WRITTEN`, dispatch `plan-reviewer`. When architecture plan review is selected, also follow the `plan-review` flow of `inspect-architecture-workflow` with the path of `plan.md`, running its commands and dispatching its agents; where the flow has the author revise, dispatch the writer in `revise plan` mode. On `CLEAN` the review passes. On `CHANGES REQUIRED`, findings settled by evidence go to the writer, and the reviewer is dispatched again with its earlier findings and the revised plan, at most two revisions; findings that need the user, and anything left after two revisions, are relayed. The section must keep these exact phrases, which a test pins, and must not contain the words "baseline audit", which another test forbids: ``with `baseline` now and then continue with the``, `or continue without an architecture`, `` `architecture review: not run, no baseline` ``, `Never pass that gate silently`, and `neither re-enter`. Present the plan with the review result and record the approval.
  - `## Execute`: the user's instruction to execute the approved plan authorizes implementation and every ticket transition for the rest of the work. Move the ticket to its in-progress state, then read `references/implementation.md` and follow it. Later the ticket moves to its review state when the PR opens and to its done state after an approved merge.
  - `## PR Readiness`: dispatch `pr-readiness-checker` in `check` mode. On `PR NOT READY`, send its findings down the fix path in `references/implementation.md` and dispatch it again. On `PR BLOCKED`, tell the user what is inaccessible. On `PR READY`, report to the user. Merge only on the user's explicit approval, by dispatching the checker in `merge` mode. Never dismiss a comment without approval.
  - `## Change Recovery`: the three cases from the spec.
  - `## Resume Rules`: resume after the last stage whose artifact and approval record are in the work folder and still match repository, ticket and PR state; with no work folder, start from gathering.
  - `## Final Report`: today's list, shortened.
  - `## Stop Conditions`: today's list, minus execution mode.
- [ ] **Step 6: Run** `scripts/ai-skills validate ci-all` and `wc -w skills/workflows/development-workflow/SKILL.md`. Expected: pass, and at most 2,080 words. If validation rejects the pointer to `references/implementation.md` because that file does not exist yet, complete Task 10 before committing and commit the two tasks together.
- [ ] **Step 7: Read for hidden judgement.** Read the finished file once looking only for sentences where the orchestrator would have to weigh, choose, judge, assess or decide something other than which step comes next. Move each such decision to the agent that owns it, or delete it.
- [ ] **Step 8: Commit** with the message `development-workflow: rewrite for an orchestrator-only session agent`.

### Task 10: `references/implementation.md`

**Files:**
- Create: `skills/workflows/development-workflow/references/implementation.md`
- Modify: the workflow test module
- Read for content: `skills/workflows/implementation-workflow/SKILL.md`

**Interfaces:**
- Consumes: `sizing.md`, `fixes-<n>.md`, the plan format, the implementer, triager, reviewer and verifier return words, and the Codex effort answer recorded in Task 6.
- Produces: the fix path that `## PR Readiness` in `SKILL.md` refers to.

- [ ] **Step 1: Extend the tests.** Add `IMPLEMENTATION_MD` to `WORKFLOW_TEXT`, `LIMITS[IMPLEMENTATION_MD] = 1040`, and to `RETURN_WORDS`:

```python
    IMPLEMENTATION_MD: {
        "implementer.md": ["UNIT DONE", "UNIT BLOCKED"],
        "findings-triager.md": ["FIXES WRITTEN", "NOTHING TO FIX", "NEEDS USER"],
    },
```

  Add:

```python
def test_later_rounds_review_the_fix_range_with_every_selected_reviewer():
    text = flat(IMPLEMENTATION_MD)
    assert "every selected reviewer" in text
    assert "never the whole diff again" in text
    assert "A merge conflict is never sent to the triager" in text
```

- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: fails because the file does not exist.
- [ ] **Step 3: Write the file** with these sections. Each bullet is required content.
  - `## Sizing`: dispatch `slice-sizer` with the path of `plan.md`; save its table to `sizing.md`. Fix slices are sized the same way before they run.
  - `## Running Units`: create the work branch. Dispatch, for each unit in plan order, the agent its row names with the effort its row names, worded as Task 6 Step 5 recorded. Units of one `Group` run in parallel, each in its own git worktree created by the repository's and the user's worktree rules. When the group finishes, merge its branches in plan order and run the group's `Combined check`. Include the sentence `A merge conflict is never sent to the triager`: dispatch the largest implementer agent that `sizing.md` names among the units in conflict, with a conflict brief. A failed combined check is a finding for the triager.
  - `## Blocked Units`: on `UNIT BLOCKED`, the plan must change: dispatch the writer in `revise plan` mode, and the plan is reviewed, approved and sized again before work continues.
  - `## Review Gate`: round one dispatches every selected reviewer in parallel on the whole diff, each with the spec, the plan, repository instructions and the expected-demand profile. Save the reports and dispatch `findings-triager`. On `FIXES WRITTEN`: size, run, then the next round. On `NOTHING TO FIX`: the gate passes. On `NEEDS USER`: relay. In later rounds every selected reviewer reviews the fix commit range, with its own earlier findings and their dispositions, and never the whole diff again. The gate passes when every selected reviewer is clean on the latest range. Budget: three rounds, then the remaining findings go to the user.
  - `## Verification Gate`: after the review gate passes, dispatch `qa-verifier`, and `frontend-auditor` with it when the plan's `Rendered surface` is `yes`, stating that the visual direction is new when the visual spec's `basis` is `new`. Passing automated checks never satisfy this gate. A failure goes to the triager.
  - `## Parity Step`: when the plan has one, dispatch `parity-verifier` with the inputs the plan lists. Rows it reports that are not `MATCH` or `EXPECTED` are findings for the triager. One fix round and one recheck, then the remaining rows go to the user, as the plan states.
  - `## Every Later Fix`: any fix after the review gate first passes, whatever raised it (QA, the frontend auditor, the parity step, CI, a PR comment), takes this path: triager, sizer, implementer, then every selected reviewer on the fix commit range, then the agent that raised the finding checks only the affected items again. At most two such rounds from verification; a third goes to the user.
  - `## Report`: save each implementer, review, triage and verification report under `reports/`; `pr-readiness-checker` reads them as evidence. State plainly when a gate did not complete.
- [ ] **Step 4: Run** `scripts/ai-skills validate ci-all` and `wc -w skills/workflows/development-workflow/references/implementation.md`. Expected: pass, at most 1,040 words.
- [ ] **Step 5: Read for hidden judgement**, as in Task 9 Step 7. The phrases to hunt in particular: "decide whether", "as appropriate", "when relevant", "if needed".
- [ ] **Step 6: Commit** with the message `development-workflow: add the implementation stage`.

### Task 11: Remove what was replaced

**Files:**
- Delete: `skills/workflows/requirements-gathering/`, `skills/workflows/implementation-planning/`, `skills/workflows/implementation-workflow/`, `agents/implementation-coordinator.md`
- Modify: `agents/manifest.toml`
- Modify: `tests/runtime/inspect-architecture-workflow/test_agents.py` (line 23 and the `GATE_FILES` list near line 192)
- Modify: the workflow test module

**Interfaces:**
- Consumes: Tasks 9 and 10 are merged into the branch, so nothing reads the deleted files.

- [ ] **Step 1: Add the test.**

```python
REMOVED = ["requirements-gathering", "implementation-planning", "implementation-workflow", "implementation-coordinator"]
READER_FACING = [
    *(REPO_ROOT / "skills").rglob("*.md"), *AGENTS_DIR.glob("*"), *(REPO_ROOT / "docs").glob("*.md"), REPO_ROOT / "README.md",
]


def test_removed_names_are_gone():
    for name in REMOVED[:3]:
        assert not (REPO_ROOT / "skills" / "workflows" / name).exists(), name
    assert not (AGENTS_DIR / "implementation-coordinator.md").exists()
    for path in READER_FACING:
        for name in REMOVED:
            assert name not in path.read_text(), f"{path.relative_to(REPO_ROOT)}: {name}"
```

  `docs/proposals/` is left out on purpose: the design and this plan name the removed files.
- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: fails on the existing folders.
- [ ] **Step 3: Delete** the three skill folders and the coordinator prompt with `git rm -r`.
- [ ] **Step 4: Edit the manifest.** Remove the `implementation-coordinator` entry. In every `groups` list, remove `"implementation-workflow"`. The two architecture agents end with `groups = ["development-workflow", "inspect-architecture-workflow"]`.
- [ ] **Step 5: Edit `test_agents.py`.** Set `CALLER_GROUPS = ["development-workflow", "inspect-architecture-workflow"]`. In `GATE_FILES`, replace the four-name loop with the two files `SKILL.md` and `references/implementation.md` of `development-workflow`.
- [ ] **Step 6: Search for leftovers.** Run `grep -rn -E "requirements-gathering|implementation-planning|implementation-workflow|implementation-coordinator" skills agents docs/*.md README.md tests scripts`. Expected: matches only inside the two test files' own lists of removed names. Fix any other match.
- [ ] **Step 7: Run** `scripts/ai-skills validate ci-all`. Expected: pass.
- [ ] **Step 8: Commit** with the message `workflows: remove the skills and agent the orchestrator replaces`.

### Task 12: Parity roles

**Files:**
- Modify: `skills/workflows/prototype-backed-workflow/SKILL.md` (`## Purpose`, the last paragraph of `## Parity Artifacts`, and `## Parity Step`)
- Modify: `agents/parity-verifier.md`
- Modify: `agents/manifest.toml` (the `parity-verifier` entry)
- Modify: the workflow test module

**Interfaces:**
- Consumes: the plan format's `## Parity step` section and `Loads:` line.
- Produces: a `parity-verifier` that prepares its own run and reports failing rows as findings.

- [ ] **Step 1: Add the tests.**

```python
PROTOTYPE = REPO_ROOT / "skills" / "workflows" / "prototype-backed-workflow" / "SKILL.md"


def test_parity_verifier_loads_the_prototype_rules_and_prepares_its_own_run():
    assert manifest_agent("parity-verifier")["preload_skills"] == ["visual-parity-verification", "prototype-backed-workflow"]
    text = flat(AGENTS_DIR / "parity-verifier.md")
    for duty in ["start both apps", "viewport set", "every row that is not `MATCH` or `EXPECTED`"]:
        assert duty in text, duty


def test_prototype_workflow_stays_within_its_reading_limit_and_names_no_inner_workflow():
    assert words(PROTOTYPE) <= 2080
    assert "inner implementation workflow" not in flat(PROTOTYPE)
```

- [ ] **Step 2: Run** `scripts/ai-skills validate runtime`. Expected: both fail.
- [ ] **Step 3: Edit `agents/parity-verifier.md`.** In `## Mandate`, add the duties that move from the session agent, before the capture instructions: run the map check and report a map or ledger that is not current as a finding instead of repairing it; start both apps; record the viewport set from the project's responsive configuration as the skill's parity step describes. After the run, read the ledger and report every row that is not `MATCH` or `EXPECTED` as a finding, with the hook suggestions. Keep every existing boundary: it still never edits the map, the states file, or either app. In `## Inputs You May Receive`, URLs of running apps become optional, since it can start them. Keep the file within 900 words.
- [ ] **Step 4: Edit the manifest entry.** Set `preload_skills = ["visual-parity-verification", "prototype-backed-workflow"]` on `parity-verifier`. Leave its tier and effort.
- [ ] **Step 5: Edit `prototype-backed-workflow/SKILL.md`.**
  - `## Purpose`: replace "wraps ordinary implementation" wording so it reads for three readers: the agent writing a plan, which carries the prototype-first order, the map and ledger upkeep and the parity step into the plan; the implementer of a unit, which follows the implementation rules and keeps the map and ledger current; and `parity-verifier`, which runs the parity step. A session that works on the prototype directly plays all three.
  - `## Parity Step`: first sentence becomes "Runs once implementation, review and verification of the work are complete, and before any PR is raised." Steps 1 to 3 and the ledger reading in step 4 are addressed to the verifier. Fixes in steps 4 and 5 are reported as findings and made by an implementer. Step 6 says the caller dispatches the verifier once more for the affected rows. Keep the one-round budget, the waiver rule and the blocker rule unchanged.
  - Replace "the inner implementation workflow" wherever it appears with "the implementation stage".
- [ ] **Step 6: Run** `scripts/ai-skills validate ci-all` and `wc -w skills/workflows/prototype-backed-workflow/SKILL.md`. Expected: pass, at most 2,080 words.
- [ ] **Step 7: Commit** with the message `prototype-backed-workflow: give the parity run to the verifier`.

### Task 13: Documentation and the full gate

**Files:**
- Modify: `docs/CONTRIBUTING.md` (the `## Native Agents` section)
- Modify: `docs/INDEX.md` (the proposal row)
- Modify: `docs/proposals/development-workflow-orchestrator.md` (the `Status:` line)

- [ ] **Step 1: Edit `docs/CONTRIBUTING.md`.** Replace the paragraph that begins "An agent whose model is fixed sets `tier`" with one that says: every agent sets `tier`; the `[tiers]` table maps each tier to one model per harness and is the only place a model is named; several manifest entries may share one source file to offer the same prompt on different tiers, as the three implementer agents do; agent prompts and skills never name a model.
- [ ] **Step 2: Update the status lines.** In `docs/INDEX.md` the design row's status becomes "Implemented; kept as the record of the design" and the plan row's status becomes "Carried out". In the design document, `Status:` becomes "Implemented".
- [ ] **Step 3: Run** `scripts/ai-skills validate ci-all`. Expected: pass.
- [ ] **Step 4: Commit** with the message `docs: describe tier-pinned agents and mark the orchestrator design implemented`. Do not push agents to the owner's home directories as part of this plan.

### After the merge: the owner's installs

These steps change the owner's home directories and are run by the owner, not by an executor of this plan.

- Remove the three deleted skills from every install location and refresh `development-workflow` and `prototype-backed-workflow`.
- Run `python3 scripts/sync_native_agents.py push` and then `check`, and copy the generated agent files to the other Claude config directories.
- Delete the generated `implementation-coordinator` files and its registration block in the Codex config if `push` does not remove them.
- Run `scripts/ai-skills check-local-installs --harness codex` and confirm nothing is reported missing, duplicate or stale.

## Coverage of the design

| Design section | Task |
|---|---|
| Skill layout, lifecycle, orchestrator, work folder, front half, PR readiness stage, change recovery and resume | 9 |
| Back half: sizing, implementation, parallel groups, conflicts, review gate, verification gate, later fixes | 10 |
| `context-gatherer` | 2 |
| `spec-plan-writer`, execution shape, prototype-backed planning | 3 |
| `plan-reviewer` | 4 |
| `slice-sizer` | 5 |
| Implementer agents | 6 |
| `findings-triager` | 7 |
| `pr-readiness-checker` | 8 |
| Parity step roles | 12 |
| `high` tier, shared source | 1 |
| Deletions, manifest groups, tests naming removed skills | 11 |
| Docs | 13 |

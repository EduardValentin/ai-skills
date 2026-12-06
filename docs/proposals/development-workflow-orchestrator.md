# Development workflow as an orchestrator

Date: 2026-12-02
Status: Implemented
Scope: `development-workflow`, the three skills it chains, the native agents
it dispatches, the agent manifest, and the tests and docs that name them

## Why

A `development-workflow` session is expensive today. The session runs on the
most capable model because requirements and planning need its reasoning. The
same model then orchestrates implementation, where it mostly waits for other
agents and reads their reports. Orchestration routinely outlasts the prompt
cache lifetime, so each wake-up re-reads the whole context at full price.

The owner will start sessions on a mid-size model instead. That only works if
the session agent stops doing the work that needs the strongest reasoning, and
hands it to short, bounded dispatches.

## Goals

- The session agent, called the orchestrator below, only orchestrates and
  talks to the user.
- The session itself never needs the most capable model. Among the new
  agents, only the spec and plan writer and the plan reviewer use it. The
  existing reviewers keep the tiers they are pinned to today.
- Implementation never runs on the most capable model. Each unit of work runs
  on the smallest model that fits the choices the plan leaves open.
- No model name appears in a skill or an agent prompt.
- Every question that evidence cannot settle reaches the user through the
  orchestrator.

## Non-goals

- Changing what the reviewers, `qa-verifier`, `frontend-auditor`,
  `frontend-designer`, `parity-verifier` or the two architecture agents check.
- Changing `inspect-architecture-workflow`, beyond wording that names a
  removed skill.
- Supporting the removed skills as standalone entry points. The owner never
  invokes them alone.

## What would make this a failure

- The orchestrator quietly makes a judgement: picks a model, rejects a
  finding, decides a fix is in scope, or declares a PR ready.
- The orchestrator reads tickets, documentation or code to analyse them.
- A skill or prompt grows past the repository's reading-time rule, or reads as
  compressed shorthand.
- An agent guesses past an ambiguity instead of returning it.

## Constraints

- A subagent cannot talk to the user. Every question and every approval goes
  through the orchestrator.
- All dispatch comes from the orchestrator. No agent dispatches another agent.
- Model names live only in the `[tiers]` table of `agents/manifest.toml`.
- Repository rules in `AGENTS.md` apply: reading-time limits for skill
  markdown, plain prose, `compatibility` covering the present and absent
  behaviour of each required collaborator, and `scripts/ai-skills validate
  ci-all` as the gate.
- Agent prompts stay short, about a two to three minute read, and keep the
  house sections the existing prompts use.

## Approaches considered

**Where the instructions live.** Three layouts were considered.

1. Fold the upstream skills away. `development-workflow` holds the
   orchestration and the craft of writing a spec and a plan moves into the
   writer agent's prompt.
2. Keep four skills, each rewritten as a dispatch script for its stage. This
   keeps two skills only `development-workflow` calls, each carrying handoff
   and resume prose that exists only because they were once separable.
3. Turn the two upstream skills into manuals the writer agent preloads. The
   prompt stays short, but the strongest model loads both manuals on every
   dispatch, and a skill addressed to an agent is a new pattern here.

The owner picked the first. It was then extended to `implementation-workflow`
for the same reason: most of its content moves into agent prompts, the
coordinator that preloaded it is removed, and "execute an approved plan" is
covered by resuming `development-workflow` at the implementation stage.

**Who finds the open questions.** The orchestrator could derive them from the
gathered context, or the writer could. The owner picked the writer, because
spotting what is missing is the reasoning the strongest model is there for.

**Who sizes the implementation work.** The plan reviewer, the plan writer, or
a separate agent. The owner picked a separate agent so the reviewer only
reviews.

**Who decides what to do with findings.** A triager agent, no triage at all,
or the plan writer. The owner picked a triager agent.

## Skill layout after the change

| Path | Holds | Read when |
|---|---|---|
| `skills/workflows/development-workflow/SKILL.md` | lifecycle, orchestrator rules, session start, gathering, spec, visual direction, plan and plan review, resume rules, the short PR-readiness stage, final report | session start |
| `skills/workflows/development-workflow/references/implementation.md` | sizing, implementers, review gate, triage, verification gate, remediation, the implementation report | the user says to execute |

Deleted: the skills `requirements-gathering`, `implementation-planning` and
`implementation-workflow`, and the agent `implementation-coordinator`.

`SKILL.md` is 2,146 words today, above the eight-minute ceiling. The rewrite
must come in under it. The handoff validation, the execution-mode step and the
repeated architecture-evidence prose are the main cuts.

## Lifecycle

Session start -> Gathering -> Spec approval -> Visual direction -> Plan ->
Plan review -> Plan approval -> Sizing -> Implementation -> Review gate ->
Verification gate -> Parity step (prototype-backed work) -> PR readiness ->
Final report

Approval stays artifact-specific: the user approves only a written artifact
they have been shown.

## The orchestrator

It does:

- dispatch the named agents and wait for them;
- relay questions to the user one at a time, and record each answer;
- present the spec and the plan for approval and record the approval;
- run mechanical steps a flow names, such as creating the work branch and
  worktrees, merging the branches of a parallel group, the commands of the
  architecture plan-review flow, and moving the ticket.

It does not read sources to analyse them, write the spec or the plan, choose a
model, judge or reject a finding, edit product code, or decide readiness.

Every workflow agent has its model and effort pinned in the manifest, so the
orchestrator chooses neither. Implementers are the one exception: the sizer
names the agent and the effort, and the orchestrator passes them through.
Choosing a model by the task survives only as the fallback when a named agent
is missing and a generic subagent stands in.

## The work folder

Each piece of work has a folder in the checkout the session runs in, at
`.development/<ticket id or short slug>/`. It is never committed. The
orchestrator keeps it out of version control through the checkout's local git
exclude file rather than the tracked `.gitignore`, so the workflow adds no
unrelated change to a repository the owner shares with others.

The folder belongs to that checkout. A session resumed from another checkout
or machine finds no folder and starts from gathering unless the folder is
copied over.

| File | Written by | Holds |
|---|---|---|
| `packet.md` | orchestrator | the request, the reviewer selection, each gatherer report verbatim, the decisions log (question, answer), and the approval records |
| `spec.md` | writer | the requirements spec |
| `visual-spec.md` | orchestrator, from `frontend-designer` | the visual spec, when the work has one |
| `plan.md` | writer | the implementation plan |
| `sizing.md` | orchestrator, from the sizer | the unit table |
| `reports/` | orchestrator | each agent report it needs to pass on |

The writer and the plan reviewer read the same files, which is how they get
the same input. The folder also replaces the handoff objects the removed
skills passed to each other, and it is the evidence the resume rules read.

## Front half

### Session start

The orchestrator sets the session title and asks once which reviewers run.
`code-cleanliness-reviewer` is selected by default. Offered and not selected:
`acceptance-criteria-reviewer`, `design-system-reviewer`, `security-reviewer`,
`performance-reviewer`, and architecture plan review.

Architecture change review is no longer part of this workflow. It is not
offered and the review gate never runs it. It remains available through
`inspect-architecture-workflow` with `change-review`, for reviewing a PR.

### Gathering

`context-gatherer` takes one of three briefs.

- **Ticket.** Goals, acceptance criteria, constraints, dependencies, parent
  context and ambiguities, with links. It runs first when a ticket exists.
- **Docs.** It searches the repository's documentation, any connected
  knowledge base, and the documentation of libraries the work touches. It
  returns at most five documents, ranked, each with a link and one line on why
  it matters.
- **Code.** Affected areas, entry points, tests and comparable existing code
  as `file:line` references, the repository instructions that bear on the
  work, the expected-demand profile when the repository states one, whether a
  reference prototype app exists, and related open PRs or draft work.

The docs and code briefs run in parallel, with the ticket report when there is
one. Every report is compact, with references instead of quoted content.

### Spec

The orchestrator dispatches `spec-plan-writer`. It returns exactly one of:

- **Questions.** Only those evidence cannot settle and whose answer would
  change behaviour, scope, acceptance criteria, data or security handling,
  integrations, rollout or verification. Each carries the evidence, the
  options and a recommended answer.
- **A gathering request.** One or more briefs for `context-gatherer`, when the
  packet lacks an area the writer needs. The writer may open what the packet
  references but does not run broad searches itself.
- **The spec**, written to `spec.md`.

The orchestrator relays questions one at a time, appends the answers to the
packet, and continues the writer, which goes on to write the plan once the
spec is approved.

The spec holds scope, decisions, acceptance criteria, non-goals, risks,
alternatives, verification surfaces, the expected-demand profile, the
prototype-backed decision and the UI appearance decision. Lower-impact
unknowns are listed as assumptions and open questions; approving the spec
accepts them. No agent reviews the spec. The user is its reviewer.

### Visual direction

Unchanged, except that the designer's inputs come from the work folder and
its visual spec is saved there.

### Plan

The same writer agent, dispatched for the plan, returns questions, a gathering
request, or the plan in `plan.md`. The plan embeds any visual spec verbatim.

The writer decides the execution shape and states the reason:

- **Slices** when each slice can end with its own passing checks and can be
  built from the plan text without knowing how another slice was written.
- **One unit** otherwise. The named cases: slices would edit the same files or
  a shared type that evolves as the work goes; no intermediate state passes
  checks, as in a migration or a sweeping rename; later steps depend on what
  earlier steps discover; or the plan is small enough that re-reading the
  context per slice costs more than the work.

Each slice states its goal, files, steps, the tests to write first, a
done-check, and its order. The writer may mark a group of slices as
independent, meaning they share no files, no types and no ordering, and then
names the combined check to run once the group is integrated. It weighs the
cost of preparing a worktree per slice before doing so. Wherever the plan leaves a choice to the
implementer it says so explicitly and gives the constraint the choice must
respect; the sizer reads those statements. The plan also states whether the
work touches a rendered surface, and the upcoming changes the architecture
flow asks for.

### Plan review

`plan-reviewer` receives the work folder: packet, spec, visual spec and plan.
It looks for ambiguities, meaning places where two competent implementers
would build different things, and for conflicts: plan against spec, plan
against the gathered evidence or repository instructions, and slice against
slice. It also checks that every acceptance criterion is covered, that the
execution shape follows the rule above, and that slices marked independent
really are. It returns `CLEAN` or findings, each
marked as settled by evidence it cites or as needing the user.

When architecture plan review is selected it runs alongside, by the existing
`plan-review` flow, including its stop when the project has no architecture
model. The orchestrator runs the flow's commands and dispatches its agents;
where the flow says the plan's author revises, the writer is dispatched.

Findings that evidence settles go back to the writer for a revision, and the
reviewer reads the revised plan with its earlier findings. This is capped at
two revisions. Findings that need the user, and anything left after the cap,
are relayed to the user; the answers go into the packet and the writer
revises.

### Plan approval

The user approves the written plan, shown with the review result.

## Back half

### Start

The user's instruction to execute the approved plan authorizes implementation
and every ticket transition for the rest of the work. The orchestrator moves
the ticket as the work moves: to the in-progress state before the first
implementer is dispatched, to the review state when the PR opens, and to the
done state after a merge the user approved. No transition needs a separate
approval. There is no execution-mode step.

### Sizing

`slice-sizer` reads the approved plan and returns one row per unit: the
implementer agent, the effort level, and a one-line reason. The size rises
with the choices the plan leaves to the implementer that affect
maintainability, cleanliness, performance or security. A unit where the plan
dictates every edit gets the smallest. A single-unit plan is sized by its
hardest part. When the sizer is unsure it sizes up. It never names the most
capable tier, and effort stays between low and high.

### Implementation

There are three implementer agents, `implementer-small`, `implementer-mid` and
`implementer-high`, generated from one prompt and each pinned to its tier.
The orchestrator dispatches the one the sizing table names, with the effort it
names, in the plan's order.

Units run one at a time, except a group the plan marks independent. Those run
in parallel, each in its own git worktree, because implementers sharing one
working tree race on the git index and see each other's unfinished code in
their test runs. When the group finishes, the orchestrator merges the branches
in the plan's order and runs the combined check the plan names.

- A merge conflict is not a finding and never reaches the triager. The
  orchestrator dispatches an implementer to resolve it from the plan text of
  the slices in conflict. It uses the largest implementer size the sizing
  table gave those slices, so it chooses nothing.
- A failed combined check goes to the triager like any other finding.

The implementer builds only its unit from the plan, the spec and the visual
spec. It carries the engineering rules that `implementation-workflow` holds
today: a failing test first for behaviour changes, focused then regression
checks, names that show purpose, no change outside the approved boundary. It
commits its unit so that every later fix is a separate commit range. It
returns done or blocked, with files changed, checks and outcomes, test-first
evidence and commit ids.

When a unit cannot be built as planned, the implementer returns blocked with
the reason. That is a plan change: the writer revises, the plan is reviewed
and approved again, and changed units are sized again.

### Review gate

Round one: every selected reviewer reviews the whole diff, in parallel.

`findings-triager` then receives every report, the plan, the spec and the
diff. It removes duplicates, resolves conflicting suggestions, and rejects a
finding only when it is technically wrong, outside the approved scope, or
overridden by repository instructions, recording the reason. It writes fix
slices in the same shape as plan slices for every accepted blocker and major
finding, each naming the findings it addresses. Minor findings are recorded
with a disposition and not fixed. A fix that would change the plan or the
scope is returned as a question for the user.

The sizer sizes the fix slices and implementers run them.

Later rounds: every selected reviewer is dispatched again, because a fix can
introduce a problem in any reviewer's area. Each receives the fix commit range
as its review target and its own earlier findings with their dispositions. It
confirms its findings are resolved and reviews only that range, never the
whole diff again. The gate passes when every selected reviewer is clean on the
latest range. The budget is three rounds; after that the remaining findings go
to the user.

The same rule covers every fix made after the gate first passes, whatever
raised it: QA, the frontend auditor, the parity step, CI or a PR comment. The
selected reviewers review that fix's commit range before the work moves on.

### Verification gate

`qa-verifier` always runs. `frontend-auditor` runs with it when the plan says
a rendered surface changes. Failures go to the triager, the sizer and an
implementer by the same path. The selected reviewers review the fix's commit
range, and then the verifier that failed re-verifies only the affected
criteria, routes or states. The limit of two remediation rounds per piece of
work stays.

### Parity step

The orchestrator never loads `prototype-backed-workflow` and tells no agent to
load it. The plan carries everything:

- The code brief reports whether a reference prototype app exists. When it
  does and the work changes visible UI, the writer loads the skill on its own,
  records the prototype-backed decision in the spec, and writes the
  prototype-first order, the map and ledger upkeep, and the parity step into
  the plan.
- A unit that needs the ledger rules says so, and its implementer loads the
  skill for that unit.
- The parity check is a step in the plan. At that step the orchestrator
  dispatches `parity-verifier`, which loads what it needs. Its findings take
  the triager path like any other verifier's, and the plan states the skill's
  one-round budget.

The steps the skill's parity section gives to the session agent today move to
`parity-verifier`, which is the agent responsible for parity verification:
checking that the map and ledger are current, starting both apps, recording
the viewport set, reading the ledger after the run, and reporting every row
that is not `MATCH` or `EXPECTED` as a finding. Keeping the map and ledger
current while the code is written stays with the implementers, through the
plan. The verifier still never edits the map. The skill's text and the
`parity-verifier` prompt and manifest entry change to match, and "the inner
implementation workflow" becomes the implementation stage of
`development-workflow`.

### PR readiness

`pr-readiness-checker` owns this stage, so the orchestrator loads no readiness
instructions. It preloads `raising-a-pull-request`. It opens the PR when none
exists, waits for CI, reads comments and review threads, and checks the PR
against the plan and the evidence in the work folder using today's readiness
checklist. It returns ready, not ready with findings, or blocked on access.

Failed checks, unresolved comments and missing evidence go to the triager and
down the same path, including the reviewers' pass over the fix, and the
checker is dispatched again. It never merges or dismisses a comment without
the user's explicit approval, relayed by the orchestrator. An approved merge
is carried out by the checker, which also watches the checks after the merge.
The checker does not touch the ticket; the orchestrator moves it.

### Change recovery and resume

- A change to scope, behaviour or acceptance criteria: the writer revises the
  spec, and the spec, any visual spec and the plan are approved again.
- A plan-only change: the writer revises the plan, and it is reviewed and
  approved again.
- A change to the visual direction: the designer returns a new visual spec and
  the plan is revised.

The session resumes after the last stage whose artifact and approval record
are in the work folder and still match the repository, ticket and PR state.

## Agents

| Agent | Tier | Effort | Access | Status |
|---|---|---|---|---|
| `context-gatherer` | mid | medium | read-only | new |
| `spec-plan-writer` | top | high | writes only in the work folder | new |
| `spec-plan-reviser` | top | medium | writes only in the work folder | new, shares the writer's prompt |
| `plan-reviewer` | high | high | read-only | new |
| `architecture-reviewer` | high | high | read-only | existing |
| `frontend-designer` | top | low | workspace write | existing |
| `slice-sizer` | mid | medium | read-only | new |
| `implementer-small`, `-mid`, `-high` | small, mid, high | from the sizer | workspace write | new |
| `findings-triager` | high | high | writes only in the work folder | new |
| `pr-readiness-checker` | mid | medium | workspace write, source control | new |
| `implementation-coordinator` | | | | removed |

The manifest gains a `high` tier between `top` and `mid`. On Claude it maps to
the Opus model, which the owner named as the ceiling for implementers, and on
Codex to `gpt-6.2-sol`. The `mid` tier already maps to that same Codex model,
so on Codex `implementer-mid` and `implementer-high` differ only in the effort
the sizer names. The existing reviewers and verifiers keep their tiers.

The effort the sizer names is passed per dispatch. Claude Code's agent
dispatch accepts an effort level when a skill asks for one. Whether Codex does
is left to the builder to confirm.

"Writes only in the work folder" is a rule in the agent's prompt. Neither
harness can restrict writes to one path, so the manifest gives those agents
ordinary write access.

No agent prompt names a git identity. Implementers commit and the readiness
checker pushes under whatever the repository's and the user's instructions
configure, as the workflow does today.

## Affected files

- `skills/workflows/development-workflow/SKILL.md`: rewritten; new
  `references/implementation.md`.
- `skills/workflows/requirements-gathering/`,
  `skills/workflows/implementation-planning/`,
  `skills/workflows/implementation-workflow/`: deleted.
- `skills/workflows/prototype-backed-workflow/SKILL.md` and
  `agents/parity-verifier.md` with its manifest entry: the role changes
  described under the parity step.
- `agents/`: seven new prompt files, `implementation-coordinator.md` deleted.
- `agents/manifest.toml`: the `high` tier, nine new entries, one removed, and
  `implementation-workflow` dropped from every `groups` list.
- `tests/runtime/inspect-architecture-workflow/test_workflow_skills.py`: it
  pins the reviewer defaults and the no-baseline wording of the three calling
  skills; it must follow the text to `development-workflow` and stop expecting
  "architecture change review" in the offered list.
- `tests/runtime/inspect-architecture-workflow/test_agents.py`: it names the
  removed skills in `CALLER_GROUPS` and in one list near line 195.
- `tests/ai_skills/test_sync_native_agents.py`: cover the new tier and several
  agents sharing one source file, if not already covered.
- `docs/CONTRIBUTING.md`: its native-agents paragraph says an agent with no
  tier is sized by the dispatcher; that becomes the sizer and the pinned
  implementer agents.
- `docs/INDEX.md`: the row for this proposal.

After the merge the owner's local installs need the three skills and the
coordinator removed and the new agents pushed.

## Calls made by the designer, for the owner to check

1. The work folder, its location and its file list; it is never committed and
   is excluded through the local git exclude file, so the spec and the plan
   stay out of the repository.
2. Plan revisions from review are capped at two.
3. `plan-reviewer` runs on the top tier at high effort.
4. `slice-sizer` runs on the mid tier at medium effort, reads only the plan,
   and sizes up when unsure.
5. Effort for implementers stays between low and high.
6. One `context-gatherer` with three briefs; at most five documents.
7. The writer may ask for more gathering instead of searching widely itself.
8. One writer writes the spec and the plan; revisions go to a new reviser.
9. Approving the spec accepts the assumptions it lists.
10. Implementers commit per unit.
11. A merge conflict between parallel slices is resolved by an implementer of
    the largest size the sizing table gave the slices in conflict.
12. `findings-triager` runs on the high tier at high effort.
13. `pr-readiness-checker` runs on the mid tier at medium effort, opens the
    PR, and carries out an approved merge.
14. The writer and, where a unit says so, the implementer load
    `prototype-backed-workflow` themselves; the plan states the parity budget.
15. Write limits are prompt rules, and no prompt names a git identity.

## Left to the builder

- The exact wording and section layout of each skill file and agent prompt,
  within the reading-time rule.
- The compact report format of each new agent.
- The `compatibility` text of `development-workflow`, including what happens
  when each named agent is missing.
- Whether Codex accepts an effort level per dispatch. If it does not, the
  implementer agents' pinned default effort is the fallback there.
- The order of the edits and how the tests are updated.

## Planning budget

Planning keeps the top tier for the work that needs it and avoids repeated
work, without touching the stages, the approval gates, the cap on review rounds
or what reviewers look for:

- Only spec and plan writing and design direction run on the top tier. The
  writer runs at high effort, and revisions go to
  `spec-plan-reviser` at medium effort. The plan and architecture reviewers move
  to the `high` tier. The designer runs on the top tier at low effort.
- A revision changes only what its findings and the owner's answers require,
  and names the headings it changed. A plan re-review checks the earlier
  findings and looks for new problems only under those headings.
  A plan or visual change that leaves the implementation alone, such as a
  copy-text change, skips the plan re-review; the writer says so in its reply.
- When the orchestrator goes back to an agent, to pass on the owner's answers,
  to have the writer write the plan after the spec, or to have a reviewer check
  the fixes to what it reviewed, the bundled `agent_pause.py` decides from the
  recorded time of the agent's last reply whether to continue it or start a
  new one. The writer is always continued; any other agent idle past the
  prompt cache lifetime is replaced by a new one given the written findings.
- Rule-checking reviewers (code cleanliness, design system, performance) run
  on the `high` tier; the security reviewer stays on the top tier. The sizer
  sizes by what a unit leaves open, never by what depends on its result, and
  the triager gathers evidence through dictated slices before it judges.
- The spec settles behaviour edge cases before approval: several devices,
  conflicting or interrupted actions, unsaved or invalid state. A plan reviewer
  that finds one open reports a spec gap, which goes back to the spec.
- Every question of one review round reaches the owner at once, in question
  pickers of up to four, and work continues once after all are answered. A
  writer's questions are asked one at a time.
- The code report names the project's decision log, and the writer and the
  reviewers never ask about what it already accepts.

## Open questions for the owner

None. The owner confirmed that `mid` and `high` share one Codex model on
purpose.

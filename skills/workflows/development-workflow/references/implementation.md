# Implementation Stage

Follow this file once the user has told you to execute the approved plan. The orchestrator rules in `SKILL.md` still apply: you dispatch agents, merge branches, relay questions and record answers, and the agents do the work that needs judgement.

## Sizing

Dispatch `slice-sizer` with the path of `plan.md` and nothing else. Save its table verbatim to `sizing.md`. Fix slices are sized the same way before they run: dispatch the sizer with the path of the `fixes-<n>.md` file, and append its table to `sizing.md`.

## Running Units

Create the work branch. Then, for each unit in the plan's order, dispatch the agent that the unit's row in `sizing.md` names, with the effort that row names; where the harness cannot pass an effort, the agent's own default applies. Pass the work folder path, the unit id and the branch to work in. Save each report under `reports/`.

The units of one `Group` run in parallel, each in its own git worktree, created by the repository's and the user's worktree rules. When every unit of the group returns `UNIT DONE`, merge their branches into the work branch in the plan's order and run the group's `Combined check`.

A merge conflict is never sent to the triager. Dispatch the largest implementer agent that `sizing.md` names among the units in conflict, with a conflict brief naming those units and their branches, and continue once it returns `UNIT DONE`. A failed combined check is different: it is a finding, and it goes to `findings-triager` like any other.

## Blocked Units

On `UNIT BLOCKED`, the plan must change. Record the blocker under `## Decisions` and dispatch `spec-plan-writer` in `revise plan` mode with it. The revised plan is then reviewed, approved by the user and sized again, as `SKILL.md` describes, before work continues.

## Review Gate

**Round one.** Dispatch every selected reviewer in parallel on the whole diff of the work branch. Give each the work folder path, where it finds the spec, the plan and the expected-demand profile, and point it at the repository instructions. Save each report as `reports/<agent>-1.md`.

**Triage.** Dispatch `findings-triager` with the work folder path, the paths of this round's reports, the commit range under review and the round number. Act on its first line:

- `FIXES WRITTEN`: size the fix slices, run them as units, and start the next round.
- `NOTHING TO FIX`: the gate passes.
- `NEEDS USER`: relay its questions to the user one at a time and record the answers. Each question asks whether to change the plan or the scope. When the user approves a change, follow the change recovery rules in `SKILL.md`. Otherwise dispatch the triager again with the same round's reports; it reads the answers in `packet.md`.

**Later rounds.** A fix can introduce a problem in any reviewer's area, so every selected reviewer is dispatched again. Each receives the commit range of the fixes as its review target, and its own earlier findings with the triager's dispositions. It confirms its findings are resolved and reviews only that range, never the whole diff again. Triage follows each round as above, and the gate passes when the triager returns `NOTHING TO FIX` for the latest range.

**Budget.** Three rounds. When round three ends with findings still open, take the remaining findings and their dispositions to the user.

## Verification Gate

After the review gate passes, dispatch `qa-verifier` with the work folder path and the running app's details from the code report. When the plan's `Rendered surface` line is `yes`, dispatch `frontend-auditor` in the same fan-out with the affected routes and states, and state that the visual direction is new when the visual spec's `basis` is `new`.

Passing automated checks never satisfy this gate. Any verdict other than `CLEAN` from a verifier is a failure: send its report down the path under Every Later Fix.

## Parity Step

When the plan has a `Parity step` section, dispatch `parity-verifier` with the inputs that section lists, after the verification gate passes. Every row it reports that is not `MATCH` or `EXPECTED` is a finding for the triager. The parity step has one fix round and one recheck, as the plan states; rows still failing after the recheck go to the user.

## Every Later Fix

Every fix made after the review gate first passes takes the same path, whatever raised it: QA, the frontend auditor, the parity step, CI or a pull request comment.

1. Dispatch `findings-triager` with the report that raised it.
2. Dispatch `slice-sizer` on the fix slices, then the implementers its table names.
3. Dispatch every selected reviewer on the commit range of the fix, and triage their findings as in the review gate.
4. Dispatch the agent that raised the finding again, to check only the affected criteria, routes, states or rows.

From the verification gate, at most two such rounds run. When a third would be needed, take the remaining findings to the user.

## Report

Save every implementer, reviewer, triager and verifier report under `reports/`. `pr-readiness-checker` reads them as the evidence of this stage, so a missing report is missing evidence. When a gate did not complete, tell the user plainly, with the reason and the findings still open, before moving on to PR readiness.

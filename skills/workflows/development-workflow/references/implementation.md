# Implementation Stage

Follow this file once the user tells you to execute the approved plan. The orchestrator rules in `SKILL.md` still apply.

## Sizing

Dispatch `slice-sizer` with the path of `plan.md` and nothing else. Save its table verbatim to `sizing.md`. Fix slices are sized the same way before they run: dispatch the sizer with the path of `fixes-<n>.md`, and append its table to `sizing.md`.

## Running Units

Create the work branch. Then, for each unit in the plan's order, dispatch the agent the unit's row in `sizing.md` names, with the effort that row names; where the harness cannot pass an effort, the agent's own default applies. Pass the work folder path, the unit id, the file that holds the unit (`plan.md` or a `fixes-<n>.md` file) and the branch to work in. Save each report as `reports/<agent>-<unit id>.md`.

The units of one `Group` run in parallel, each in its own git worktree, created by the repository's and the user's worktree rules. When every unit of the group returns `UNIT DONE`, merge their branches into the work branch in the plan's order and run the group's `Combined check`.

A merge conflict is never sent to the triager. Dispatch the largest implementer agent `sizing.md` names among the units in conflict, with the highest effort named among them, and a conflict brief naming those units and their branches. Continue once it returns `UNIT DONE`. A failed combined check is different: save its output as `reports/combined-check-<group>.md`, and send it to `findings-triager` like any other finding.

## Blocked Units

On `UNIT BLOCKED`, the plan must change. Record the blocker under `## Decisions` and send a `revise plan` with it. The revised plan is reviewed, approved by the user and sized again, as `SKILL.md` describes, before work continues.

## Review Gate

**Round one.** Dispatch every selected reviewer in parallel on the whole diff of the work branch against its base. Give each that diff, the paths of `spec.md` and `plan.md` as the task, acceptance criteria, approved plan and expected-demand profile, and the repository instructions. Save each report as `reports/<agent>-<n>.md` with the round number.

**Triage.** Dispatch `findings-triager` with the work folder path, the paths of this round's reports, the commit range under review and the round number. Number triage rounds across the whole work, so each round writes its own `fixes-<n>.md`. Act on its first line:

- `FIXES WRITTEN`: size the fix slices, run them as units, and start the next round.
- `NOTHING TO FIX`: the gate passes.
- `NEEDS USER`: ask the user all its questions together, as a review round's questions, and record the answers. Each question asks whether to change the plan or the scope. When the user approves a change, follow the change recovery rules in `SKILL.md`. Otherwise dispatch the triager again with the same round's reports; it reads the answers in `packet.md`.

**Later rounds.** A fix can introduce a problem in any reviewer's area, so every selected reviewer is dispatched again. Each receives the diff of the fixes' commit range as its review target, and its own earlier findings with the triager's dispositions. It confirms its findings are resolved and reviews only that range, never the whole diff again. Triage follows each round as above, and the gate passes when the triager returns `NOTHING TO FIX` for the latest range.

**Budget.** Three rounds. When round three ends with findings open, take them and their dispositions to the user.

## Verification Gate

After the review gate passes, dispatch `qa-verifier` with the paths of `spec.md` and `plan.md`, the diff of the work branch, and the app's start command and local URL. Send it only with all of them, getting any the code report lacks as below, and never narrow its job, such as to test where it can. When the plan's `Rendered surface` line starts with `yes`, dispatch `frontend-auditor` in the same fan-out with the same inputs and the routes and states that line lists, and state that the visual direction is new when the visual spec's `basis` is `new`.

Passing automated checks never satisfy this gate. A `CLEAN` verdict passes. `BUGS FOUND` or `FINDINGS` sends the report down the path under Every Later Fix. `QA cannot proceed` or `BLOCKED` names a missing input: get it from `context-gatherer` with the `code` brief. Ask the user when the gatherer does not find it, or when it is access only the user holds. Then dispatch the verifier again.

## Parity Step

When the plan has a `Parity step` section, dispatch `parity-verifier` with the inputs that section lists, after the verification gate passes. Every row its report lists as not `MATCH` or `EXPECTED`, `BLOCKED` included, is a finding for the triager. The parity step has one fix round and one recheck, as the plan states; rows still failing after the recheck go to the user.

## Every Later Fix

Every fix made after the review gate first passes takes the same path, whatever raised it: a finding from QA, the frontend auditor or the parity step, or a readiness item from `pr-readiness-checker`, such as a failed CI check.

1. Save the report that raised the fix under `reports/`, and dispatch `findings-triager` with the work folder path, that report's path, the commit range it covers and the next round number.
2. Dispatch `slice-sizer` on the fix slices, then the implementers its table names.
3. Dispatch every selected reviewer on the fix's commit range, and triage their findings as in the review gate.
4. When a reviewer or tester raised the finding, dispatch it again with its prior report and the fix's commit range; it rechecks the items it failed and anything that range changes. A slice marked `evidence in F<k>` commits nothing: skip steps 3 and 4, return its report to the triager with the original report and the next round number, and do not count it as a round.

From the verification gate, at most two such rounds run. When a third would be needed, take the remaining findings to the user.

## Report

Save every implementer, reviewer, triager and verifier report under `reports/`. `pr-readiness-checker` reads them as this stage's evidence, so a missing report is missing evidence. When a gate did not complete, tell the user why, with the findings still open, before PR readiness.

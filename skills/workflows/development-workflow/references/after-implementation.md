# After Implementation

The stages from verification to the final report. The rest of `SKILL.md` still applies, including Execute's rules for rulings and the adviser.

## Verification

Dispatch `qa-verifier` with the spec and plan paths, the work branch's diff, the path of the checkout holding it, the app's start command, run in that checkout, and its local URL: always all of them, never narrowing its job. When the work changes a rendered surface and the spec's `Prototype-backed` line says `no`, add `frontend-auditor` with the same inputs, the changed routes and states, and, when the visual spec's `basis` is `new`, a note that the visual direction is new. When the plan records inputs for the parity step, add `parity-verifier` with them.

Dispatch them on the same commit, and start no fix until all have reported, so their findings are fixed together. Run them in parallel only when the repository's instructions give each verifier its own app and data; otherwise run them one after another. Tell each to use an app that is already serving at its URL instead of starting a second copy on the same port.

Passing automated checks never satisfies this stage. Get any missing input, including one a `QA cannot proceed` or `BLOCKED` reply names, from `context-gatherer` with the `code` brief, or from the user when only they hold it or the gatherer cannot find it, then dispatch the verifier again. A report calling its open items tooling faults is not missing an input: do not dispatch that verifier again for them. `BUGS FOUND`, `FINDINGS` and every parity row not at `MATCH` or `EXPECTED`, except tooling faults, are findings.

## Findings

Have the round's findings fixed the way the plan's execution approach fixes its final review's findings. Then each verifier that raised findings, or verified something the fix changed, is dispatched once more as a fresh agent for a recheck, with its earlier report and the fix's commit range. What is still open after the recheck goes to the adviser as a deferral.

## Finishing The Branch

When the Findings stage is done, use `superpowers:finishing-a-development-branch` as written. When `Integration:` reads `pull request` or `keep the branch`, answer the menu with that; when it reads `not stated`, put the menu to the owner. Never choose the merge option on the owner's behalf.

## PR Readiness

When finishing opened a pull request, move the ticket to its review state and dispatch `pr-readiness-checker` in `check` mode with the work branch, the ticket id and the evidence this work requires, each piece with its path and its condition. Otherwise skip this stage. A deferral is one recorded in `reports/implementation-decisions.md`, whose path the checker also gets.

| Evidence | When | Condition |
|---|---|---|
| each selected review's report, except architecture plan review | always | present |
| the latest QA report | always | `CLEAN`, or `BUGS FOUND` with every open bug a deferral |
| the auditor's latest report | a rendered change without a prototype | `CLEAN`, or `FINDINGS` with every open finding a deferral |
| the parity report and ledger | a changed production surface with a prototype | every row is `MATCH`, `EXPECTED`, under `## Harness faults`, a deferral, or waived in the ledger's design-changes table |
| the checkpoint audit's last report | the plan had one | present |

Act on the checker's first line:

- `PR READY`: report the readiness result to the user.
- `PR NOT READY`: have its findings fixed the way the plan's execution approach fixes its final review's findings, then dispatch the checker again. Never defer a failing check or an unresolved review thread.
- `PR BLOCKED`: tell the user which surface is inaccessible and which evidence is still needed.

Merge a pull request only on the user's explicit approval, by dispatching the checker in `merge` mode with the same evidence. Its `PR READY` means the merge is done and the checks on the merge commit passed: then move the ticket to its done state. `PR NOT READY` is handled as above. Never dismiss a comment or review thread without the user's explicit approval.

## Final Report

End with a summary of the request and ticket, the approved spec and plan, the implementation status, the pull request link or its blocker, the readiness result, the ticket state, the assumptions the spec lists, the rulings and open findings in `reports/implementation-decisions.md`, tooling faults any stage reported and what they left unverified, architecture model disputes recorded in `packet.md`, the paths of pages written for the owner to look at, the open findings and follow-ups in the readiness checker's last report, and, when no pull request was opened, how the branch was left. Do not copy the rulings into the pull request description.

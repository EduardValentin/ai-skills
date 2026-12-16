# Replacing An Agent

Read this file when a continuation is refused or fails, or when no hook runs `agent_resume_guard.py` and an agent other than the writer would be continued. The hook refuses an agent that finished its turn and then sat idle past its prompt cache lifetime. It allows one that was cut off mid-work, so where the hook runs, continue that agent first. Where no hook runs, replace it.

## What Every Replacement Gets

Dispatch a new agent of the same type with:

- the stage's inputs, as the first dispatch had them, except the report path;
- what the continuation would have carried, such as the owner's answer, newly gathered paths or a missing input;
- the earlier agent's report or notes file, with the instruction to read its handoff first; pass a report without a handoff as it is;
- the statement that it continues the earlier agent's work and does not start it;
- the instruction to look for uncommitted changes the earlier agent left before doing anything else;
- its own report path at the next number, `reports/<agent>-<n+1>.md`, so the earlier report and its screenshots are never overwritten.

## What Each Kind Also Gets

- The writer: the mode, the findings or changes, the paths of the spec, the plan and `packet.md`, and `writer-notes.md`.
- The designer: `designer-notes.md`, the mockups and the owner's pick.
- A reviewer or verifier on a recheck: its earlier report, the fix's commit range, and the statement that the dispatch is a recheck.

## A Cut-Off Agent That Cannot Be Continued

A cut-off agent wrote no handoff for the work it was cut off in; a notes file from an earlier return is older than that work. When such an agent cannot be continued:

1. Run this skill's `scripts/agent_transcript_digest.py` with `--agent-id <id> --out <work folder>/reports/<agent>-<n>-digest.md`.
2. Dispatch a generic subagent on a mid-size model to write the handoff from the digest, with file references, at the end of the agent's report or notes file, creating it when missing, under a line saying it was reconstructed from the transcript and is unverified.
3. Dispatch the replacement as above.

The script reads Claude Code transcripts only. Elsewhere, or when it finds no transcript, the replacement gets the stage's inputs and the instruction about uncommitted changes.

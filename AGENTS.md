# Agent Instructions

Apply these rules when maintaining the ai-skills repository. When working in a
managed project checkout, follow that project's rules and its workspace guidance.

This repository is the tracked source for personal AI skills and reusable
specialized agents. Every skill and agent has one canonical source here.

## Repository rules

- Never edit installed skills, generated artifacts or caches. Change the source
  and sync.
- Before creating a branch or worktree from `main`, fetch the remote and base it
  on the current `origin/main`.
- Skills live at `skills/<group>/<skill>/SKILL.md` and are self-contained:
  anything a skill needs at run time sits inside its folder.
- Agent prompts live under `agents/`, with their delivery settings in
  `agents/manifest.yml`. Do not create per-harness copies. After changing
  them, run:

  ```bash
  python3 scripts/sync_native_agents.py push
  python3 scripts/sync_native_agents.py check
  ```

- A fixed sequence of agents belongs in a T3 Code workflow under `workflows/`,
  not in skill prose. After changing one, copy it to `~/.t3/workflows/`, and
  raise its `version` when a run of it is unfinished.
- `scripts/check` is the only gate before a pull request. It validates every
  skill against the Agent Skills specification with `skills-ref` and runs the
  tests under `tests/`.
- Tests cover scripts only. Never write a test that reads a `SKILL.md`, a
  reference page, an agent prompt or the agent manifest: prose and agent
  settings are reviewed, not tested.
- Keep `README.md` and the two pages under `docs/` accurate when the layout,
  the gate or installation changes.

## Writing skills

1. A skill must be quick to read. At 260 words per minute, a simple skill
   reads in 1 to 2 minutes, a medium one in 2 to 4, and a complex one in 6 to 8.
2. Write clear, natural prose that reads well to a person. Never write tersely.
3. Split a skill into reference files only when reading that part at the moment
   it applies has real value, such as a stage reached long after the skill was
   first read. Never split a skill to meet a word count.

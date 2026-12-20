# Creating Skills

This guide is the authoring contract for skills in this repository. Start with
the public [Agent Skills specification](https://agentskills.io/specification),
then apply the repository policies below.

## Start With A Coherent Capability

A skill should teach a reusable procedure that adds knowledge or behavior the
agent would not reliably supply on its own. Base it on real tasks, corrections,
domain constraints, and failure cases. Keep related work together, but avoid a
scope so broad that the skill activates for unrelated requests.

Choose a lowercase, hyphenated name and place the skill under the most useful
subject group:

```text
skills/<group>/<skill>/
├── SKILL.md
├── scripts/                 optional executable runtime code
├── references/              optional on-demand instructions
└── assets/                  optional templates and resources
```

The skill root may contain only these entries. An `evals/` directory is not
supported, and the validator reports it as an unsupported entry. Do not add
empty directories, placeholder files, generated output, or test infrastructure. Tests for
non-trivial bundled scripts belong under `tests/runtime/<suite>/`.
Do not use installer-omitted names anywhere in a skill tree:
`metadata.json`, `.git/`, `__pycache__/`, or `__pypackages__/`.
This applies to contained directory symlinks as well as physical directories.
Group and skill directory names must also avoid the public discovery exclusions
`node_modules`, `.git`, `dist`, `build`, and `__pycache__`.

`workflows` holds skills that coordinate several steps or agents end to end.
A skill that does one job belongs in `abilities`, `integrations`, or `ui-ux`.

To retire a skill without deleting it, `git mv` its folder to
`archive/<skill>/`. The skills CLI does not search there, so the skill drops out
of every install, and validation no longer checks it. Remove the existing
installs by hand with `npx skills remove <skill> -g`.
Agents used only by that skill move with it: take their prompts out of
`agents/` and their entries out of `agents/manifest.toml` so the sync script
skips them, and keep both inside the archived folder. Its runtime test suite
moves there too, because the gate would fail without the skill.

## Write The Frontmatter

Every `SKILL.md` starts with strict YAML frontmatter:

```yaml
---
name: example-skill
description: >-
  Use when a user needs a specific outcome, including the important intents
  and near-neighbor wording that should activate this skill.
compatibility: >-
  Requires EXAMPLE_CONFIG_PATH. Uses the `related-skill` skill when available;
  otherwise returns a standalone draft.
metadata:
  status: config-required
  allows_tool_references: "true"
---
```

The public specification requires `name` and `description`. It also defines
optional `license`, `compatibility`, `metadata`, and experimental
`allowed-tools` fields. The repository additionally requires
`metadata.status`, using one of:

| Status | Meaning |
| --- | --- |
| `public-ready` | Portable without special local configuration |
| `config-required` | Requires a named environment or config-path variable |
| `local-required` | Requires documented local collaborators or capabilities |
| `experimental` | Installable but still being refined |

Set `metadata.allows_tool_references: "true"` when the skill names tools,
harnesses, native agents, or other skills. In that case, `compatibility` must
state what is required and what happens when the collaborator is unavailable.
Use only `"true"` or `"false"` because metadata values are strings.
Do not define `metadata.internal`; the public installer reserves it for
excluding skills from normal discovery, so repository skills reject it.

## Write For Progressive Disclosure

The agent initially sees only a skill's name and description. Write the
description around user intent: what the skill does and when it should be used.
Include important near-neighbor phrases without making the scope universal.

When selected, the complete `SKILL.md` enters context. Keep it concise and
procedural:

1. State the scope and boundaries.
2. Give the normal workflow in execution order.
3. Make fragile operations and approval points explicit.
4. Include concrete fallbacks and non-obvious failure handling.
5. Define outputs only as tightly as the task requires.

Move conditional or detailed material into focused files under `references/`
and say exactly when to read each file. Keep references shallow and use paths
relative to the skill root, such as `references/api-errors.md`. Local links and
symlinks must remain inside the skill. Contained directory aliases are allowed
only when their directory graph is acyclic. Do not prefix bundled paths with a
checkout, home, drive, or other absolute location. A bare `path:line` token is
a local reference too, including inside backticks; describe a citation format in
words instead of writing an example one.

The upstream guides provide useful additional advice:

- [Best practices](https://agentskills.io/skill-creation/best-practices)
- [Optimizing descriptions](https://agentskills.io/skill-creation/optimizing-descriptions)
- [Using scripts](https://agentskills.io/skill-creation/using-scripts)

## Bundle Runtime Material

Place reusable executable logic in `scripts/`. A script should be
self-contained or document its dependencies, support non-interactive use,
provide useful `--help` and errors, and emit structured output when another
program will consume it. Make executable files executable in Git.

Keep every script and configuration helper needed by a skill inside that skill
folder, even when another skill needs similar logic. This preserves portable,
independent installation. Never hardcode personal filesystem paths or real
credentials. Authored credential-shaped test values begin with `FAKE_`.

Use `assets/` for templates or resources used as inputs or outputs. Use
`references/` for material an agent reads.

## Machine-Enforced Reference

The prose above explains how to author a skill. These checked-in modules are
the exact source of truth for limits and accepted shapes:

- [`frontmatter.py`](../scripts/ai_skills_lib/frontmatter.py)
- [repository policy checks](../scripts/ai_skills_lib/static_checks/policy.py)
- [topology checks](../scripts/ai_skills_lib/static_checks/topology.py)
- [content checks](../scripts/ai_skills_lib/static_checks/content.py)

The main enforced bounds are:

| Contract | Bound |
| --- | --- |
| Skill name | 1-64 lowercase letters, numbers, and single hyphens; unique and equal to the folder name |
| Description | Non-empty, at most 1,024 characters |
| Compatibility | Optional unless required by status; at most 500 characters |

Unknown skill-root entries, broken, escaping, or cyclic directory symlinks,
empty directories, `.gitkeep` placeholders, non-executable files under
`scripts/`, personal paths, private-key blocks, and high-confidence credential
literals fail validation.

## Validate The Skill

Run the static checks while authoring, and the full gate once when the skill
is finished:

```bash
scripts/ai-skills validate static
scripts/ai-skills validate ci-all
```

Before submitting a skill, confirm:

- The name, directory, description, frontmatter, and relative references pass.
- Installable references and assets contain no credential literals; fake
  credential values use the `FAKE_` prefix.
- Runtime material is self-contained and its dependencies are documented.
- Collaborators have an explicit availability and fallback contract.
- `validate ci-all` passes.

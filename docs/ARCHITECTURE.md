# Architecture

The repository has three products that share one source tree:

1. Portable Agent Skills installed by an external package manager.
2. Native-agent prompts synchronized by a repository tool.
3. A repository CLI that validates skills.

## Repository Map

```text
skills/                         canonical installable skills
archive/                        retired skills, never installed or validated
agents/                         canonical native-agent prompts and manifest
hooks/                          Claude Code hooks, registered by hand
scripts/ai_skills.py            repository CLI entry point
scripts/ai_skills_lib/          validation implementation
tests/ai_skills/                generic deterministic harness tests
tests/runtime/                  bundled-script behavior tests
docs/                           user, author, and architecture guides
```

The source of every skill is exactly one folder under
`skills/<group>/<skill>/`. Group folders aid navigation; skill folders are the
installable units. A retired skill moves to `archive/<skill>/`, outside every
folder the skills CLI searches, so installs skip it and the repository CLI
ignores it.

```mermaid
flowchart LR
    S["skills/<group>/<skill>"] --> C["External skills CLI"]
    C --> X["Selected compatible agent"]
    A["agents/*.md + manifest.toml"] --> N["sync_native_agents.py"]
    N --> I["Native agent install locations"]
    V["ai_skills.py"] --> S
    V --> T["Validation results"]
```

Installed copies are delivery artifacts. Repository code never treats them as
source and never repairs them automatically.

## CLI Layers

The Python CLI is deterministic. It never calls a model, and it follows a small
set of boundaries:

```mermaid
flowchart TD
    CLI["ai_skills.py commands"] --> D["Discovery"]
    CLI --> V["Static validators"]
    CLI --> K["skills-ref conformance"]
    CLI --> U["Unit and runtime test suites"]
    V --> D
    K --> D
```

- Discovery finds every skill from the canonical layout.
- Static validators are filesystem-oriented. They check repository topology,
  strict frontmatter, local policy, relative references, and high-confidence
  secret patterns. One shared entry-and-byte budget bounds all authored-tree
  discovery, validation, and stable file reads in a validation run.
- Conformance runs the pinned `skills-ref` implementation of the Agent Skills
  specification against each skill. The reviewed source is loaded only after
  its Git provenance and digest are verified.
- The unit suites under `tests/ai_skills/` exercise the CLI itself, and the
  runtime suites under `tests/runtime/` exercise the scripts that skills
  bundle. Both run from temporary snapshots of the repository with a filtered
  environment, captured and scanned output, and one aggregate deadline.

`scripts/ai-skills validate ci-all` runs all of these layers and is the gate
before a pull request. `validate static`, `validate conformance`, and
`validate runtime` run one layer each while iterating. A separate read-only
command, `check-local-installs --harness codex`, compares the repository with
the skills installed for Codex.

Code that more than one validator needs belongs in a shared library module,
and each validator keeps only its own rules.

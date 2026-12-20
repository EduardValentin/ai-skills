# Contributing

Contributions should leave skills portable, independently installable, and
compatible with the repository's generic validation framework.

## Set Up The Repository

Use Python 3.11 or newer. Install the pinned development dependencies:

```bash
python3 -m pip install -r requirements-test.txt
```

Before starting a branch or worktree from `main`, fetch the remote and base the
work on the current `origin/main`.

## Choose The Change Surface

- Skill instructions and runtime files belong in
  `skills/<group>/<skill>/`.
- Generic validation behavior belongs in `scripts/ai_skills_lib/`.
- Shared behavior used by more than one validator belongs in a shared library
  module.
- Non-trivial bundled-script tests belong in a named suite under
  `tests/runtime/`.
- Generic harness tests belong under `tests/ai_skills/` and automatically
  discover skills where appropriate.
- Native-agent prompts and delivery metadata belong under `agents/`.

Do not add per-harness skill sources, generated install copies, or
skill-specific test harness modules.

## Develop A Skill

Follow [Creating skills](CREATING-SKILLS.md). In particular:

1. Keep the Agent Skills contract and repository policy distinct.
2. Keep runtime dependencies inside the skill.

## Run Deterministic Checks

The routine pull-request gate is:

```bash
scripts/ai-skills validate ci-all
```

It runs:

- repository and skill topology checks;
- bounded, stable `SKILL.md` discovery plus strict frontmatter and local policy
  checks under one shared repository entry-and-byte budget;
- pinned `skills-ref` conformance with Git provenance and source digest
  verification before the reviewed source is loaded;
- reference, asset, and secret validation;
- generic unit tests under `tests/ai_skills/`;
- deterministic bundled-script suites under `tests/runtime/`.

Topology and authored-file checks consume descriptor-backed snapshots for each
validated tree. Cached `SKILL.md` bytes and file identity are reverified after
static checks and again after official conformance.
The isolated CLI binds its own `scripts/` package directly without exposing the
repository root to dependency imports. Generic unit discovery uses the same
explicit `test*.py` pattern for package-marker preflight and pinned pytest
execution. The validated files are passed to pytest explicitly, including
files in otherwise skipped directory names, so both `unittest.TestCase` and
module-level pytest tests run.
Strict JSON rejects duplicate object keys and scans decoded strings so escapes
cannot hide credential patterns. Installable runtime files receive
high-confidence secret scanning, including non-Markdown, binary, and non-UTF-8 files. Python multiline
assignment recovery is invoked only for relevant credential assignments and
must pass byte and token limits before AST parsing. Binary encoding views are
decoded and scanned one at a time under one shared finding and decoder budget.
Authored path components receive the same high-confidence credential checks;
diagnostics identify the pattern while keeping the component value redacted.
The curated assignment family includes common snake_case, environment-style,
camelCase, kebab-case, service-prefixed, and quoted inline-object credential
keys while retaining the documented fake-value exemptions. Local-install and
deterministic-test diagnostics apply the same redaction policy to failures,
paths, names, labels, and grouped issues.

It does not call a model, inspect local skill installs, or use personal
credentials.

While iterating, `scripts/ai-skills validate conformance` runs only the pinned
`skills-ref` conformance phase, and `scripts/ai-skills validate static` runs
only repository policy. Neither replaces the `validate ci-all` gate.

Unit and bundled-script tests run from descriptor-copied temporary repository
snapshots that hold the `agents`, `hooks`, `scripts`, `skills` and `tests`
folders. Every runtime suite receives a fresh snapshot, while all suites still
share one aggregate deadline. Runtime suites likewise execute their exact
validated `test*.py` file lists. Supported contained symlinks inside
installable skills are materialized as ordinary snapshot entries; directory
symlink cycles, test suites, executable inputs, escapes, and special files
remain rejected. Public-installer discovery exclusions are rejected at group
and skill boundaries, and installer-omitted entry names are rejected
recursively. Entry, byte, and depth limits apply, and nested unit-test
directories require package markers so discovery cannot silently skip them. An
empty unit suite or empty declared runtime suite fails instead of passing
vacuously. Generated Python and pytest caches remain ignored unless they
contain a `test*.py` module, which fails discovery instead of silently hiding
the test.

Test subprocesses receive an allowlisted environment with isolated home and
temporary directories. Stdout and stderr are captured as raw bytes with a
4 MiB limit per stream, scanned for high-confidence secrets, and emitted only
when safe. Each subprocess has its own process group so inherited descendants
are cleaned before validation continues. Exceeding the limit or producing
unsafe output fails the gate without printing the quarantined content.
These suites are reviewed repository code executed on the host. The snapshots,
environment filtering, limits, and process groups provide deterministic test
hygiene; they are not an adversarial sandbox and do not claim to contain code
that deliberately creates a new process session.

Use narrower commands while iterating:

```bash
scripts/ai-skills validate static
scripts/ai-skills validate runtime
```

## Pull Requests And Local Installs

Before opening or updating a pull request, run the `validate ci-all` gate.

After the user explicitly approves pull-request creation, run the read-only
Codex install diagnostic:

```bash
scripts/ai-skills check-local-installs --harness codex
```

Report missing, duplicate, or stale repository skills. Do not sync or repair
the user's install automatically.

## Native Agents

After changing canonical native-agent prompts or their manifest, update and
verify installed definitions with:

```bash
python3 scripts/sync_native_agents.py push
python3 scripts/sync_native_agents.py check
```

Every agent sets `tier` in the manifest. The `[tiers]` table maps each tier to
one model per harness, and it is the only place a model is named. Several
manifest entries may share one source file to offer the same prompt on
different tiers or at different effort levels. Agent prompts and skills never name a model.

A manifest entry may set `experimental = { cacheTtl = "1h" }` under
`[agent.claude]` (`"5m"` is the other accepted value) to keep the agent's prompt
cache warm for an hour, which suits agents that wait on the owner. It applies
to Claude output only, Codex ignores it, and it needs Claude Code 2.1.248 or
later.

Skills and native agents have separate source and delivery paths.

## Keep Documentation Current

Update the relevant guide whenever behavior changes:

- installation and consumption: `USING-SKILLS.md`;
- skill authoring rules: `CREATING-SKILLS.md`;
- repository layout or validation layers: `ARCHITECTURE.md`;
- contributor workflow or gates: this guide.

Keep `README.md` concise and point readers to these guides instead of repeating
their content.

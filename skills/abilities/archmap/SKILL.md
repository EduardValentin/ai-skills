---
name: archmap
description: >-
  Use when the user wants to understand, map or monitor the architecture of a
  codebase from collected facts: its components and domains, the dependencies
  and cycles between them, the tables and procedures the code uses, its entry
  points, repeated code, or files that change together. Also use when asked to
  run archmap, set up its project file or take an architecture snapshot.
compatibility: >-
  Requires the `archmap` CLI on Node 24.2 or newer. Without the CLI, give the
  install command and stop.
---

# Archmap

archmap is a command line tool that parses a codebase and writes the facts
about its architecture into one JSON snapshot. The facts are read from the
code, not judged by a model, so the same code gives the same facts. Only the
git history section and the collection time depend on the day you collect. Answer architecture
questions from a snapshot, never from reading a few source files and
estimating.

## Check the tool

Run `archmap --version`. If the command is missing, tell the user to install it
with `npm install -g --install-links github:EduardValentin/archmap#v0.1.0`, and
stop there.

`archmap --help` ends with the folder that holds the documentation. Read a
page from that folder when a step below names it.

archmap reads only some languages and build tools, and `limits.md` names them.
Check the project against that page before you collect. When archmap does not
read the project's language, say so and stop. When it reads the language but
not the build tool, it still runs, so name the sections that page says stay
empty instead of reporting that the project has none.

## Set up a project once

archmap needs a project file named `architecture.yml` in the project root. It
holds everything that belongs to this one project, including the rules for its
own libraries. Some owners commit the file and the snapshots, and others keep
them local, so ask before you create either. To keep them local, list them in
`.git/info/exclude`, which leaves the shared `.gitignore` unchanged.

When there is none, draft it with `archmap init <root> --rule <name>`. Choose `package` when the
folders follow capabilities, such as `orders` and `billing`. Choose `name-stem`
when they follow layers, such as `controller` and `service`, because it groups
`UserService` and `UserController` into one component named `user`.

A project can also bring code of its own for one job, such as reading its
database schema. That code is an adapter: a small module in the project that
the project file names. Read `adapters.md` before you write or change one, and
run `archmap adapter check <root>` to try it before you collect. archmap runs
an adapter with the user's rights, so read one you did not write before you
run it.

Read `project-file.md` before you change the file. Which components form a
domain, and which domain owns a table, are the owner's decisions. Propose a
grouping and wait for approval before you write it.

## Collect

Run `archmap collect <root>`, with `--project-file <path>` when the file is
elsewhere. It reads the files on disk and labels the snapshot with the current
commit, so in a git repository check that the working tree is clean first. It
prints the path of the snapshot, then counts of what it found and of what it
could not place or read.

Snapshots go to `.architecture/snapshots` in the project unless `--out` names
another folder.

## Answer from the snapshot

A snapshot can be several megabytes, so query it with `jq` or a short script
and do not read it whole. `archmap schema` prints its exact shape, and
`snapshot.md` says what each section means. For example, this lists the cycles
between components:

```bash
jq '.cycles.component' <snapshot>
```

To see how an architecture changed, collect each commit and compare the
sections you need. Never switch the branch of the user's checkout for this.
Add a temporary git worktree for the other commit, and pass `--project-file`
and an `--out` folder outside that worktree. A relative `schema.path` in the project file is read from the
root you pass, so if the schema is not found, use a copy of the project file
with an absolute path.

## Show the report

When the user wants to look at the architecture themselves, open the report
for a snapshot:

```bash
archmap report serve <snapshot>
```

It prints a local address and opens the browser. It keeps running until it is
stopped, so start it in the background and stop it when the user is done. To
keep a copy that opens from the disk, run `archmap report build <snapshot>`,
which prints the path of its `index.html`. The report shows one snapshot, so
collect again to see new code. `report.md` says what each page answers.

## Say what is missing

The `gaps` section lists what archmap could not place, parse, resolve or read.
When a gap could change your answer, say so next to the answer and say how
much is affected. Read `limits.md` before you answer, so you know what the tool
does not see, and never fill a gap with a guess. A data reference whose access
is `unknown` may be a read or a write, so count it as neither. You may check a
gap in the source, as long as you say which part of the answer came from there.

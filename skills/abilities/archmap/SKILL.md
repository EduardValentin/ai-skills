---
name: archmap
description: >-
  Use when the user wants to understand, map or monitor the architecture of a
  codebase from collected facts: its components and domains, the dependencies
  and cycles between them, the tables and procedures the code uses, its entry
  points, repeated code, or files that change together. Also use when asked to
  run archmap, set up its project file or take an architecture snapshot.
compatibility: >-
  Requires the `archmap` CLI on Node 24.2 or newer. It reads Java projects
  built with Maven. Without the CLI, give the install command and stop.
---

# Archmap

archmap is a command line tool that parses a codebase and writes the facts
about its architecture into one JSON snapshot. The same commit always gives the
same snapshot. Answer architecture questions from a snapshot, never from
reading a few source files and estimating.

## Check the tool

Run `archmap --version`. If the command is missing, tell the user to install it
with `npm install -g --install-links github:EduardValentin/archmap#v0.1.0`, and stop there.

`archmap --help` lists the commands and ends with the folder that holds the
documentation. Read a page from that folder when a step below names it.

## Set up a project once

archmap needs a project file named `architecture.yml`. It sits in the project
root by default, but some owners keep it outside the repository, so ask where
it is before you create one.

When there is none, draft it with `archmap init <root> --rule <name>`. Choose
`package` when the folders follow capabilities, such as `orders` and
`billing`. Choose `name-stem` when they follow layers, such as `controller` and
`service`, because it groups `UserService` and `UserController` into one
component named "user".

Read `project-file.md` before you change the file. Which components form a
domain, and which domain owns a table, are the owner's decisions. Propose a
grouping and wait for approval before you write it.

## Collect

Run `archmap collect <root>`, with `--project-file <path>` when the file is
elsewhere. It prints the path of the snapshot, then how many things it could
not place or read. Collect at the commit you want to describe, because the
snapshot records that commit.

Snapshots go to `.architecture/snapshots` in the project. Ask the owner whether
that folder is committed or ignored before you touch git.

## Answer from the snapshot

A snapshot is several megabytes, so query it with `jq` or a short script and do
not read it whole. `archmap schema` prints its exact shape, and `snapshot.md`
says what each section means. For example, this lists the cycles between
components:

```bash
jq '.cycles.component' <snapshot>
```

To see how an architecture changed, collect at both commits and compare the
two files.

## Say what is missing

The `gaps` section lists what archmap could not place, parse, resolve or read.
When a gap could change your answer, say so next to the answer and give the
count. Read `limits.md` once per project so you know what the tool does not
see, and never fill a gap with a guess.

# Report format

## Evidence standard

The snapshot is the evidence. It covers font, color, effective background,
box, layout, flex and grid placement, geometry relative to the root,
transform, role, accessible name, focusability, ARIA state and contrast.
Evidence status labels: `complete DOM evidence` when every row has diff
files for every viewport, `partial DOM evidence` when some rows do,
`degraded manual evidence` when a row's verdict rests on anything other than
a diff file, `no comparison evidence` otherwise. Degraded evidence may
support a provisional `DRIFT` for a clearly visible defect with the missing
diff stated; it can never support `MATCH` or `CLEAN`. `EXPECTED` rows pass
on their own and always carry the reason the difference is intended.

## Ledger evidence cell

`write_ledger.py --row <id> --diff <file> ...` writes the row's worst
verdict into `Verdict` and one part per diff file into `Evidence`, joined by
` // `:

```
<WxH>: <VERDICT>[ <blocked reason>][ style=<n> geometry=<n> missing=<n>[ accessibility=<n>]][; <finding>]...; <diff path>
```

`<WxH>` is the diff's viewport. The blocked reason follows a `BLOCKED`
verdict. The counts appear when the verdict is not `MATCH` or the diff has
accessibility findings. Up to three findings follow, style and geometry as
`<path> <property>: <prototype> vs <real>` and missing as
`missing <side> <path>`. `<diff path>` is relative to the ledger's
directory. Pipes inside a part are escaped as `\|` and runs of whitespace
collapse to one space.

`--row <id> --blocked <reason>` and `--row <id> --expected <reason>` write
`BLOCKED` or `EXPECTED` into `Verdict` and only the reason into `Evidence`;
those cells carry no viewport part.

The recheck rule reads this cell: rerun every viewport whose part does not
read `<WxH>: MATCH`; a `BLOCKED` row written with `--blocked` has no parts
and reruns every viewport. A row whose `--blocked` reason is a harness fault
is rerun only when the caller says the fault has been repaired.

## Report template

Return the ledger path with the updated rows, then this report:

```markdown
# Visual parity verification — <surface>

## Verdict
- <CLEAN | FINDINGS | BLOCKED>

## Evidence status
- <complete DOM evidence | partial DOM evidence | degraded manual evidence | no comparison evidence>

## Basis
- <prototype URL and routes>

## Matched conditions
- viewport set: <widths x heights> | zoom: <percent> | device scale: <factor> | theme: <theme>

## Ledger rows written
- <count MATCH> MATCH | <count EXPECTED> EXPECTED | <count DRIFT> DRIFT | <count MISSING> MISSING | <count BLOCKED> BLOCKED

## Findings
- **P1** | severity: <blocker / major / minor> | ledger row <id> | <path property> | evidence: <prototype value vs real value> | diff: <relative diff path>

## Structure and content notes
- <moved nodes, collapsed-count differences, content mismatches, or None>

## Accessibility findings
- **A1** | severity: <blocker / major / minor> | ledger row <id> | <check> | WCAG criterion | suggested fix
- Shared unmeasurable contrast: <total `contrastShared` across rows, or None>; measured by the project's Lighthouse gate

## Pairings confirmed
- <map id: prototype path to real path, or None>

## Hook suggestions
- <prototype path> <-> <real path> (<matchedBy>), one per `hook suggest` line, or None

## Expected
- <row id — reason, one per EXPECTED row, or None>

## Ledger provenance gaps
- <ledger row appended for a visible in-scope surface the map omitted, with the proposed map row: Id, prototype component, real app root, routes; or None>

## Proposed ignore entries
- <map id: proto: or real: entry and why the one-sided subtree is legitimate, or None>

## Harness faults
- <None, or the fault, the command or step that failed with its output, and the ledger rows left uncaptured because of it>

## Blockers
- <None, or blocked row and minimum next input>

## Rerun delta
- <None, or resolved, remaining and new rows>
```

Write explicit `None` in every empty section. A row blocked by a harness
fault appears under `## Harness faults` and not under `## Blockers`.

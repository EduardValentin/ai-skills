# Capture command

`scripts/capture-snapshots.mjs` drives headless Chromium through Playwright,
injects the two bundled browser scripts by file path, and writes snapshot
files itself. The agent reads one summary line per file, never the snapshot
JSON or the script text.

## Requirements

Playwright is not bundled with the skill. The command takes `chromium` from
the first of these that resolves, trying `playwright` and then
`@playwright/test` (which re-exports it) in each:

1. `--playwright-from DIR` or `PARITY_PLAYWRIGHT_FROM`, resolving from that
   folder upward, such as the monorepo package that pins Playwright.
2. The command's own file (`createRequire(import.meta.url)`), which finds a
   project's Playwright only when the skill is installed inside that tree.
3. Each `NODE_PATH` entry, in order.
4. The manifest's setup folder (the one holding `parity-setup`), then the
   current directory, each resolving upward through `node_modules`.

When none resolves, the command exits 2 and prints
`playwright is not installed: tried <list>; ...` naming every location. When
Playwright resolves but its Chromium revision is not installed, the command
exits 1 with `chromium is not installed for playwright <version> (<path>)`;
point `--playwright-from` at the project whose version matches the installed
browsers, or install Chromium for that version.

## Flags

Two modes, chosen by `--manifest`:

```
capture-snapshots.mjs --out <dir> --manifest <file> [--only-viewports WxH,...]
  [--timeout MS] [--step-timeout MS] [--playwright-from DIR] [--color-scheme light|dark] [--wait-for SELECTOR] [--headed]

capture-snapshots.mjs --out <dir> --viewport WxH [--viewport WxH ...]
  [--prototype-url URL (--prototype-component Name | --prototype-root SELECTOR)
    [--prototype-actions FILE] [--prototype-storage-state FILE] [--prototype-header "Name: value" ...]]
  [--real-url URL --real-root SELECTOR-OR-ATTR-VALUE
    [--real-actions FILE] [--real-storage-state FILE] [--real-header "Name: value" ...]]
  [--timeout MS] [--step-timeout MS] [--playwright-from DIR] [--color-scheme light|dark] [--wait-for SELECTOR] [--headed]
```

| Flag | Meaning |
|---|---|
| `--out <dir>` | Required. Output folder, created if missing. |
| `--manifest <file>` | Manifest mode (see below). Excludes `--viewport` and every `--prototype-*` / `--real-*` flag. Runs the project setup the manifest names. |
| `--only-viewports WxH,...` | Manifest mode only. Keep only these viewports in every row. |
| `--viewport WxH` | Per-side mode, required, repeatable. One capture pass per viewport, e.g. `1440x900`. |
| `--prototype-url URL` | Prototype page to open. Requires exactly one of `--prototype-component` or `--prototype-root`. |
| `--prototype-component Name` | Resolve the root through `parityFindReactRoots` and use the single matching root's selector. |
| `--prototype-root SELECTOR` | Use this selector or `data-parity-root` value directly; skips root resolution. |
| `--real-url URL` | Real app page to open. Requires `--real-root`. |
| `--real-root SELECTOR-OR-ATTR-VALUE` | Selector or `data-parity-root` value passed straight to `paritySnapshot`. |
| `--prototype-actions FILE`, `--real-actions FILE` | Recipe file of steps run on that side after load (see Steps). |
| `--prototype-storage-state FILE`, `--real-storage-state FILE` | Playwright storage state for that side's browser context (see Authentication). |
| `--prototype-header "Name: value"`, `--real-header "Name: value"` | Repeatable. Extra HTTP header on every request of that side. The separator is `: `. |
| `--timeout MS` | Default `30000`. Applies to `goto`, `--wait-for`, every network-idle wait and each readiness wait. Positive integer. |
| `--step-timeout MS` | Default `5000` (never above `--timeout`). Applies to each `click`, `hover`, `fill` and `waitFor` step. Raise it for a step that waits on slow data. |
| `--playwright-from DIR` | Folder to resolve Playwright from first; also `PARITY_PLAYWRIGHT_FROM`. |
| `--color-scheme light\|dark` | Sets the browser context's `colorScheme`. Omit to use Playwright's default. |
| `--wait-for SELECTOR` | `page.waitForSelector` after `goto`, before the settle or readiness wait. |
| `--headed` | Launch Chromium with a visible window instead of headless. |

Per-side mode needs at least one of `--prototype-url` or `--real-url`; a
side's sub-flags require that side's URL flag. Usage errors — missing
`--out`, no `--viewport`, neither side given, a malformed viewport, a header
without `: `, a bad `--timeout`, an unrecognized flag, a malformed manifest
or recipe — exit 2 with a one-line message on stderr before the browser
launches.

## What it does

One browser for the whole run. Browser contexts are created lazily and
cached per `(side, viewport, storage state, color scheme, headers)`, so the
prototype and the real app never share cookies or storage; every capture
opens its own page in the matching context and closes it afterwards.

Per capture: register the side's `route` answers and fixed `clock` (see
Steps), `goto` the URL with `waitUntil: "load"`, run `--wait-for` if given,
let the page settle and run the side's other steps when it has any, wait for
readiness, which also resolves the root (component name on the prototype
side, or the given selector/attribute value otherwise), inject the snapshot
script and evaluate `paritySnapshot(root)`, then write the result as compact
JSON.

Settling means the page reaches `networkidle`, `document.fonts.ready`
settles and two animation frames pass; it never waits for the root, so a
root a step creates is still found. Readiness, which runs once after the
last step (or straight after load when there are no steps), means, in
order: the page reaches `networkidle`; the root is
present — a selector root (or `data-parity-root` value) is attached to the
DOM, or a component name has at least one root through
`parityFindReactRoots`, both polled every 100 ms, so a page without React
fibers yet or a component that mounts late is retried until `--timeout`;
every finite CSS animation and transition on the page has finished
(`document.getAnimations()` polled each frame; infinite ones such as
spinners are ignored, and the pointer is already parked at the top-left
corner after the last step); the root resolves, and every element box in
its subtree stays still for 200 ms, read each frame with
`getBoundingClientRect`, which catches motion that script drives, such as a
JavaScript spring that is still settling (elements running an infinite
animation, and their descendants, are left out);
`document.fonts.ready` settles (skipped when the page has no
`document.fonts`); and two animation frames pass. Each wait has the
`--timeout` budget. A wait that runs out fails the capture with one of:

```
<side> <WxH>: root "<selector>" did not appear within <timeout> ms
<side> <WxH>: no roots found for component "<name>" within <timeout> ms
<side> <WxH>: animations did not finish within <timeout> ms
<side> <WxH>: layout did not settle within <timeout> ms: "<path>" still moves
<side> <WxH>: fonts and paint did not settle within <timeout> ms
```

`<path>` is the moving element's snapshot path, such as
`section > div:nth-of-type(2)`, or the root or one of its ancestors followed
by `opacity` or `transform` when that changed between samples.

Root resolution errors — more than one root for the named component (every
candidate selector is printed) — a readiness timeout, any other readiness
failure (such as a root that is not a valid selector, printed as the
browser reported it), a `paritySnapshot`
error result, a load timeout or a failed step are reported as one line on
stderr per failed capture; the command keeps going with the rest and exits
1 at the end.

## Manifest mode

`--manifest <file>` consumes the JSON that `parity_map.py manifest` writes
(see `map.md`): `prototypeUrl`, `realUrl`, `viewports` and `rows`, each row
with `id`, `protoRoute`, `realRoute`, `protoComponent` or `protoRoot`,
`realRoot`, `viewports` (`"WxH"` strings), `protoSteps`, `realSteps`
(arrays of inline step objects, already resolved — never a `use` step; a
missing key means no steps) and `shareProto` (a row id). The base URLs are
treated as directories (a missing trailing `/` is added) and routes are
joined onto them with `new URL(route, base)`, so a relative route resolves
under the base and a route with a leading `/` replaces the base's path. The
top-level `viewports` list is informational; each row's own `viewports`
drive the capture. A row whose `shareProto` names a row with a different
prototype route, root or steps is a usage error, as is a `protoSteps` or
`realSteps` value that is not an array or holds a malformed step (the
message names the row index, the key and the step index). `ignore` is for
the diff step and is not read here.

Three optional top-level keys prepare the session. `setup` is the path of
the project's setup command, which `parity_map.py manifest` writes when
`.parity/parity-setup` exists (see Authentication and project setup). `prototype` and `real`
each carry a fixed `storageState` and `headers` for that side, written by
hand when a project has no setup command:

```json
"prototype": {"storageState": "auth/proto-state.json", "headers": {"X-Debug": "1"}},
"real": {"storageState": "auth/real-state.json", "headers": {"X-Tenant": "acme"}}
```

A route may hold `{name}` placeholders. They are filled from the setup's
`params`, URL-encoded, before the browser launches. A placeholder with no
value fails the run before any capture, with one line per gap, such as:

```
row <rowId>: <side> route "<route>" needs parameter "<name>", which the setup did not print
```

A step that times out on a selector matching no element does not depend on the
viewport, so the command reports it once and skips that row's remaining
viewports on that side:

```
real 320x700 step 0 click: <selector> matched no element after 5000 ms; skipped 9 more viewports (row L10)
```

The line is an ordinary capture error, so the row is `BLOCKED` as before. A
selector that matches a hidden or unclickable element keeps failing per
viewport.

Rows run in manifest order; each row runs its viewports, intersected with
`--only-viewports` when given. A row left with no viewports prints
`skip <rowId>: no viewports` on stderr and does not fail the run.

Files land in `<out>/<rowId>/<side>-<WxH>.json`:

- The prototype is captured once per `shareProto` group and viewport, into
  the source row's folder (`<out>/<shareProto>/prototype-<WxH>.json`), the
  first time any row of the group needs it. Every other row of the group
  gets `<out>/<rowId>/prototype-<WxH>.json` as a hard link to that file
  (a copy when linking fails), with its own summary line marked
  `(shared from <rowId>)`.
- The real side is captured per row into `<out>/<rowId>/real-<WxH>.json`.

Recheck rule: after a round, rerun only the viewports whose last verdict was
not `MATCH`, read from the ledger's evidence cell, through
`parity_map.py manifest --only-viewports` or this command's
`--only-viewports`.

## Steps

A side's steps come from the manifest row's `protoSteps` / `realSteps` in
manifest mode, or from a recipe file (`--prototype-actions FILE` /
`--real-actions FILE`, a JSON array of steps) in per-side mode. `route` and
`clock` steps apply before navigation, wherever they sit in the list; the
others run in order after the page settles, each with the `--step-timeout`
budget:

| Step | Runs |
|---|---|
| `{"route": {"url": "**/api/items", "status": 200, "json": []}}` | `page.route` answering every matching request with `route.fulfill`; `status` defaults to 200, and exactly one of `json` or `body` (text) is given |
| `{"clock": "2026-01-15T10:00:00Z"}` | `page.clock.setFixedTime` with an ISO date-time or epoch milliseconds; the capture gets its own browser context so the fixed time never leaks into another capture |
| `{"click": "selector"}` | `page.click` |
| `{"hover": "selector"}` | `page.hover` |
| `{"press": "Key"}` | `page.keyboard.press` |
| `{"fill": ["selector", "text"]}` | `page.fill` |
| `{"wait": 250}` | `page.waitForTimeout` (milliseconds) |
| `{"waitFor": "selector"}` | `page.waitForSelector` |

Each step is an object with exactly one key. A malformed file, an unknown
kind or a value of the wrong shape is a usage error naming the file (or the
manifest row and key) and the step index, raised before the browser
launches. `use` steps never reach this command: `parity_map.py manifest`
expands them from `parity-states.json` (`map.md`, "States file"). Because
the page settles before the steps and the readiness wait runs after them,
steps never wait for the root or sleep for the page to settle.

After the last step — and also when the side has no steps — the pointer is
parked at `0,0` and the page waits for `networkidle`, so hover styling from
the pointer's resting place never leaks into a capture and a hover state
must move the pointer onto its target itself. A failing step prints
`<side> <WxH> step <i> <kind>: <error>` and counts as a failed capture.

## Authentication and project setup

`--<side>-storage-state FILE` goes to `browser.newContext({ storageState })`;
`--<side>-header "Name: value"` goes to `context.setExtraHTTPHeaders`. In a
manifest, the `prototype` and `real` objects carry the same two values.

A project whose captures need sign-in, seeded data or real ids commits that
work once as `.parity/parity-setup`, an executable it owns. The skill fixes
only the contract; how the command signs in or seeds data is the project's
business. In manifest mode the capture command runs it, so sessions are
created right before the browser starts and stay fresh for the whole run:

1. `parity-setup start` runs from the folder that holds `.parity/`, with
   `PARITY_PROTOTYPE_URL`, `PARITY_REAL_URL` and `PARITY_OUT` (the absolute
   `--out` folder, a good place for state files) added to the environment.
2. It prints one JSON object on stdout and nothing else (logs belong on
   stderr); every key is optional:

   ```json
   {
     "prototype": {"storageState": ".parity/sessions/s1/proto.json", "headers": {}},
     "real": {"storageState": ".parity/sessions/s1/real.json", "headers": {"X-Tenant": "t1"}},
     "params": {"programId": "42"},
     "teardown": true
   }
   ```

   A relative `storageState` resolves against the folder the setup runs
   from. Setup headers are added to the manifest's headers, and a setup
   storage state replaces the manifest's. `params` values are strings or
   numbers.
3. When `teardown` is `true`, `parity-setup stop` runs after the browser
   closes, even when captures failed, with the start output on stdin, so a
   project that deletes its test users at teardown deletes them only once
   the capture is done. A failing `stop` prints a `warning:` line and leaves
   the exit code alone.

A `start` that fails or prints anything other than that object stops the
run with exit 1 and one line on stderr, such as
`setup <path> start exited 3: <last stderr line>`, before the browser
launches; `stop` still runs when the output was JSON with `teardown: true`.
`start` and `stop` each have five minutes. Keep state files out of Git;
they hold session cookies and local storage.

One capture run has one setup run, so a state that needs a different fixture
(a map note naming an environment variable such as
`PARITY_ARCHIVED_EXERCISES=...` or a fixture value) is captured in a run of
its own: set the variable in the shell for that run (the setup inherits the
environment) and select the rows with `parity_map.py manifest --rows`. Split
a session into one run per fixture; the command warns when a selected row's
map note names an environment variable value (`NAME=value`) the run does not have.

## Output files and summary line

Each successful capture writes compact JSON — the same shape
`scripts/diff_snapshots.py` reads directly, no decoding needed — to
`<out>/<side>-<W>x<H>.json` in per-side mode or
`<out>/<rowId>/<side>-<W>x<H>.json` in manifest mode (`side` is `prototype`
or `real`, `<W>x<H>` is the viewport value verbatim). One line goes to
stdout per written or linked file:

```
<side> <WxH> <nodes> nodes children=<n> [steps=<s> ]root=<tag> <role> "<name>" <w>x<h> -> <path>
<side> <WxH> <nodes> nodes children=<n> [steps=<s> ]root=<tag> <role> "<name>" <w>x<h> (shared from <rowId>) -> <path>
```

`steps=<s>` is the number of steps the capture ran and appears only when
`<s>` is above zero; a shared prototype line repeats its source's count.

`<nodes>` counts the root plus every descendant in the written tree.
`children=<n>` counts the root's direct children after collapsing wrapper
children: a child flagged `wrapper` contributes its own non-wrapper
descendants instead of itself, so the number matches the child signature
the diff's root preflight compares. It is counted before any `Ignore` entry
applies, so it can exceed the count the diff sees by the number of ignored
direct children. `<tag>`, `<role>`, `<name>`, `<w>x<h>`
come from the captured root node. Error lines on stderr start with
`<side> <WxH>` and, in manifest mode, end with `(row <rowId>)`.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Every requested capture wrote its file. |
| `1` | At least one capture errored, and the rest still ran; or the setup failed or left a route parameter unfilled, and nothing was captured. Errors go to stderr. |
| `2` | A usage error, or Playwright could not be resolved. |

The browser and every cached context are always closed, including after a
mid-run failure.

## Prototype reuse without a manifest

Manifest mode shares prototype captures by itself. In per-side mode, capture
the prototype once per shared route and state into its own folder, then
capture only `--real-url`/`--real-root` for each row that shares it:

```bash
capture-snapshots.mjs --prototype-url http://localhost:5173/orders \
  --prototype-component OrderSummary --viewport 1440x900 --viewport 375x800 \
  --out session/snapshots/shared-orders-route

capture-snapshots.mjs --real-url http://localhost:3000/orders --real-root OrderSummary \
  --viewport 1440x900 --viewport 375x800 --out session/snapshots/L1
```

Point the diff at the shared prototype file and each row's own real file:

```bash
diff_snapshots.py --prototype session/snapshots/shared-orders-route/prototype-1440x900.json \
  --real session/snapshots/L1/real-1440x900.json --out session/diffs/L1-1440x900.json
```

#!/usr/bin/env python3
"""Check the durable parity map, print one of its rows, or build a capture manifest.

`check` validates parity-map.md and the parity-states.json beside it against
the contract in references/map.md and prints one line per problem and one summary line per advisory warning
kind (--verbose lists every warning);
with --ledger it also joins the ledger to the map the way `manifest` does.
`row` prints one map row as JSON. `manifest` joins the ledger's Elements rows
with the map and writes the capture manifest the capture command consumes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import parity_states

MAP_HEADER = "| Id | Prototype component | Real app root | Routes (real → prototype) | States | Viewports | Ignore | Confidence | Notes |"
ELEMENTS_HEADER = "| Id | Map id | Route | State | Prototype root | Real app root | Change | Verdict | Evidence |"
ELEMENTS_SECTION = "## Elements"
LEDGER_CELLS = 9
COLUMNS = ("Id", "Prototype component", "Real app root", "Routes", "States", "Viewports", "Ignore", "Confidence", "Notes")
CONFIDENCES = ("obvious", "confirmed")
PROTO_ROOT_PREFIX = "root:"
SETUP_FILE = "parity-setup"

ID_PATTERN = re.compile(r"^C(\d+)$")
ROUTES_ARROW = re.compile(r" (?:→|->) ")
STATE_PATTERN = re.compile(r"^(?P<name>[^()]+?)\s*(?:\((?P<reference>[^()]+)\))?$")
VIEWPORT_PATTERN = re.compile(r"^\d+x\d+$")
IGNORE_PATTERN = re.compile(r"^(?P<side>proto|real):(?P<entry>(?:hook|path):.+)$")
SEPARATOR_PATTERN = re.compile(r"^\|(?:\s*:?-+:?\s*\|)+$")
PLACEHOLDER_PATTERN = re.compile(r"\{([^{}]*)\}")
ELLIPSIS_PATTERN = re.compile(r"…|\.\.\.")
UNFILLED_HEADER_PATTERN = re.compile(r"<[^<>]*>")
ENV_ASSIGNMENT_PATTERN = re.compile(r"\b([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)=(\"[^\"]*\"|'[^']*'|[^\s,;]*)")
ENV_UNSET_VALUES = {"", "unset", "none"}


def env_entries(notes: str) -> list[str]:
    entries = set()
    for name, raw in ENV_ASSIGNMENT_PATTERN.findall(notes):
        value = raw.strip("\"'") if raw[:1] in "\"'" else raw.rstrip(".")
        entries.add(name if value.lower() in ENV_UNSET_VALUES else f"{name}={value}")
    return sorted(entries)


class MapError(Exception):
    pass


class CheckFailed(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def split_row(line: str) -> list[str]:
    cells: list[str] = []
    current = ""
    escaped = False
    for char in line.strip().strip("|"):
        if escaped:
            current += char if char == "|" else "\\" + char
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "|":
            cells.append(current.strip())
            current = ""
        else:
            current += char
    cells.append(current.strip())
    return cells


def split_list(text: str, separator: str) -> list[str]:
    return [item.strip() for item in text.split(separator) if item.strip()]


def read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise MapError(f"{path}: cannot read: {error.strerror}") from error


def is_pipe_row(line: str) -> bool:
    return line.lstrip().startswith("|")


def read_table(path: Path, lines: list[str], expected_header: str, start: int = 0) -> tuple[list[list[str]], int]:
    header = next((i for i in range(start, len(lines)) if is_pipe_row(lines[i])), None)
    if header is None:
        raise MapError(f"{path}: has no table; expected header {expected_header}")
    if lines[header].strip() != expected_header:
        raise MapError(f'{path}: header is "{lines[header].strip()}", expected "{expected_header}"')
    if header + 1 >= len(lines) or not SEPARATOR_PATTERN.match(lines[header + 1].strip()):
        raise MapError(f"{path}: expected a separator row after the header at line {header + 2}")
    rows: list[list[str]] = []
    end = header + 2
    while end < len(lines) and (is_pipe_row(lines[end]) or not lines[end].strip()):
        if is_pipe_row(lines[end]):
            rows.append(split_row(lines[end]))
        end += 1
    return rows, end


def read_map_table(path: Path) -> list[list[str]]:
    lines = read_lines(path)
    rows, end = read_table(path, lines, MAP_HEADER)
    stray = next((i for i in range(end, len(lines)) if is_pipe_row(lines[i])), None)
    if stray is not None:
        raise MapError(f"{path}: row outside the table at line {stray + 1}")
    return rows


def read_ledger_table(path: Path) -> list[list[str]]:
    lines = read_lines(path)
    if ELEMENTS_SECTION not in lines:
        raise MapError(f"{path}: has no '{ELEMENTS_SECTION}' section")
    rows, _ = read_table(path, lines, ELEMENTS_HEADER, lines.index(ELEMENTS_SECTION))
    return rows


def parse_routes(text: str) -> tuple[str, str]:
    parts = [part.strip() for part in ROUTES_ARROW.split(text)]
    if len(parts) > 2:
        raise MapError(f'Routes "{text}" has more than one arrow')
    if len(parts) != 2 or not all(parts):
        raise MapError(f'Routes "{text}" is not <real> → <prototype>')
    for route in parts:
        check_placeholders(route)
    return parts[0], parts[1]


def check_placeholders(route: str) -> None:
    for name in PLACEHOLDER_PATTERN.findall(route):
        if not parity_states.NAME_PATTERN.match(name):
            raise MapError(f'Routes placeholder "{{{name}}}" must be letters, digits, dash or underscore')
    rest = PLACEHOLDER_PATTERN.sub("", route)
    if "{" in rest or "}" in rest:
        raise MapError(f'Routes "{route}" has an unmatched brace; a placeholder is {{name}}')


def route_matches(ledger_route: str, map_route: str) -> bool:
    pattern = "".join(
        "[^/?#]+" if index % 2 else re.escape(part)
        for index, part in enumerate(PLACEHOLDER_PATTERN.split(map_route))
    )
    return re.fullmatch(pattern, ledger_route) is not None


def parse_route_fields(text: str) -> dict[str, str]:
    real_route, proto_route = parse_routes(text)
    return {"realRoute": real_route, "protoRoute": proto_route}


def parse_states(text: str) -> list[dict[str, str | None]]:
    entries = split_list(text, ",")
    if not entries:
        raise MapError("States is empty")
    states: list[dict[str, str | None]] = []
    for entry in entries:
        match = STATE_PATTERN.match(entry)
        if match is None:
            raise MapError(f'States "{entry}" is not name or name (state)')
        name = match.group("name").strip()
        reference = match.group("reference")
        if reference is not None:
            reference = reference.strip()
            if reference.endswith(".json"):
                raise MapError(f'States "{entry}" looks like a recipe file; run parity_map.py migrate-actions to convert parity-actions/ into parity-states.json')
            if not parity_states.NAME_PATTERN.match(reference):
                raise MapError(f'States "{entry}" reference must match letters, digits, dash or underscore')
        if any(state["name"] == name for state in states):
            raise MapError(f'States name "{name}" is listed twice')
        states.append({"name": name, "reference": reference})
    return states


def parse_viewports(text: str) -> list[str]:
    viewports = split_list(text, ",")
    for viewport in viewports:
        if not VIEWPORT_PATTERN.match(viewport):
            raise MapError(f'Viewports "{viewport}" is not WxH')
    return viewports


def parse_ignore(text: str) -> dict[str, list[str]]:
    ignore: dict[str, list[str]] = {"prototype": [], "real": []}
    for entry in split_list(text, ";"):
        match = IGNORE_PATTERN.match(entry)
        if match is None:
            raise MapError(f'Ignore "{entry}" is not proto:|real: followed by hook:<value>|path:<prefix>')
        side = "prototype" if match.group("side") == "proto" else "real"
        ignore[side].append(match.group("entry"))
    return ignore


def parse_confidence(text: str) -> str:
    if text not in CONFIDENCES:
        raise MapError(f'Confidence "{text}" is not {" or ".join(CONFIDENCES)}')
    return text


def parse_component(text: str) -> dict[str, str]:
    if not text:
        raise MapError("Prototype component is empty")
    if text.startswith(PROTO_ROOT_PREFIX):
        selector = text[len(PROTO_ROOT_PREFIX):].strip()
        if not selector:
            raise MapError(f'Prototype component "{PROTO_ROOT_PREFIX}" has no selector after the prefix')
        return {"protoRoot": selector}
    return {"protoComponent": text}


def parse_real_root(text: str) -> str:
    if not text:
        raise MapError("Real app root is empty")
    return text


def parse_id(text: str) -> str:
    if not ID_PATTERN.match(text):
        raise MapError(f'Id "{text}" is not C<n>')
    return text


def parse_row(cells: list[str]) -> tuple[dict[str, Any], list[str]]:
    if len(cells) != len(COLUMNS):
        return {}, [f"expected {len(COLUMNS)} cells, found {len(cells)}"]
    row_id, component, real_root, routes, states, viewports, ignore, confidence, notes = cells
    row: dict[str, Any] = {}
    problems: list[str] = []

    def collect(key: str | None, parser, text: str) -> None:
        try:
            value = parser(text)
        except MapError as error:
            problems.append(str(error))
            return
        row.update(value if key is None else {key: value})

    collect("id", parse_id, row_id)
    collect(None, parse_component, component)
    collect("realRoot", parse_real_root, real_root)
    collect(None, parse_route_fields, routes)
    collect("states", parse_states, states)
    collect("viewports", parse_viewports, viewports)
    collect("ignore", parse_ignore, ignore)
    collect("confidence", parse_confidence, confidence)
    row["notes"] = notes
    return row, problems


def id_number(row_id: str) -> int:
    return int(ID_PATTERN.match(row_id).group(1))


def states_path_for(map_path: Path) -> Path:
    return map_path.parent / parity_states.STATES_FILE


def setup_path_for(map_path: Path) -> Path:
    return map_path.parent / SETUP_FILE


def setup_problems(map_path: Path) -> list[str]:
    setup = setup_path_for(map_path)
    if setup.exists() and not (setup.is_file() and os.access(setup, os.X_OK)):
        return [f"{map_path}: {setup} is not an executable file"]
    return []


def missing_references(row: dict[str, Any], states: dict[str, Any]) -> list[str]:
    problems = []
    for state in row["states"]:
        reference = state["reference"]
        if reference and reference not in states:
            problems.append(f'States "{state["name"]} ({reference})" names a state that is not in {parity_states.STATES_FILE}')
    return problems


def check_map(path: Path) -> tuple[list[str], list[str], dict[str, dict[str, Any]], dict[str, Any]]:
    try:
        table = read_map_table(path)
        states = parity_states.load_states(states_path_for(path))
    except (MapError, parity_states.StatesError) as error:
        return [str(error)], [], {}, {}
    state_problems, state_warnings = parity_states.validate_states(states)
    problems = [f"{path}: states: {problem}" for problem in state_problems] + setup_problems(path)
    warnings = [f"warning: {path}: states: {warning}" for warning in state_warnings]
    rows: dict[str, dict[str, Any]] = {}
    highest = ""
    for cells in table:
        row_id = cells[0] if cells else ""
        row, row_problems = parse_row(cells)
        problems.extend(f"{path}: row {row_id}: {problem}" for problem in row_problems)
        if row_problems:
            continue
        if row_id in rows:
            problems.append(f'{path}: row {row_id}: Id "{row_id}" is already used')
        elif highest and id_number(row_id) <= id_number(highest):
            problems.append(f'{path}: row {row_id}: Id "{row_id}" must be greater than "{highest}"')
        else:
            highest = row_id
        problems.extend(f"{path}: row {row_id}: {problem}" for problem in missing_references(row, states))
        rows.setdefault(row_id, row)
    return problems, warnings, rows, states


def load_checked_map(path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    problems, warnings, rows, states = check_map(path)
    for warning in warnings:
        print(warning, file=sys.stderr)
    if problems:
        raise CheckFailed(problems)
    return rows, states


def unfilled_header_lines(ledger: Path) -> list[str]:
    lines = read_lines(ledger)
    limit = lines.index(ELEMENTS_SECTION) if ELEMENTS_SECTION in lines else len(lines)
    return [
        f'ledger header line {number}: "{line}" still has a <…> placeholder; fill it (write_ledger.py --set-header)'
        for number, line in enumerate(lines[:limit], start=1)
        if UNFILLED_HEADER_PATTERN.search(line)
    ]


def read_ledger_rows(ledger: Path) -> list[dict[str, str]]:
    rows = []
    for cells in read_ledger_table(ledger):
        if len(cells) != LEDGER_CELLS:
            raise MapError(f"ledger row {cells[0]}: expected {LEDGER_CELLS} cells, found {len(cells)}")
        rows.append({"id": cells[0], "mapId": cells[1], "route": cells[2], "state": cells[3]})
    return rows


def resolved_sides(states: dict[str, Any], state: dict[str, str | None]) -> dict[str, list[dict[str, Any]]]:
    if not state["reference"]:
        return {"prototype": [], "real": []}
    try:
        return parity_states.state_sides(states, state["reference"])
    except parity_states.StatesError as error:
        raise MapError(f'States "{state["name"]} ({state["reference"]})": {error}') from error


def row_viewports(map_row: dict[str, Any], viewports: list[str], only: list[str] | None) -> list[str]:
    chosen = map_row["viewports"] or viewports
    return [v for v in chosen if v in only] if only is not None else list(chosen)


def ledger_state(ledger_row: dict[str, str], map_row: dict[str, Any]) -> dict[str, str | None]:
    state = next((s for s in map_row["states"] if s["name"] == ledger_row["state"]), None)
    if state is not None:
        return state
    message = f'ledger row {ledger_row["id"]}: state "{ledger_row["state"]}" is not in map row {map_row["id"]} States'
    referenced = next((s for s in map_row["states"] if s["reference"] == ledger_row["state"]), None)
    if referenced is not None:
        message += f'; "{ledger_row["state"]}" is the states-file reference of "{referenced["name"]} ({referenced["reference"]})", so write "{referenced["name"]}"'
    raise MapError(message)


JoinedRow = tuple[dict[str, str], dict[str, Any], dict[str, str | None]]


def join_ledger(ledger: Path, map_path: Path, map_rows: dict[str, dict[str, Any]], states: dict[str, Any], only: list[str] | None = None) -> tuple[list[JoinedRow], list[str], list[str]]:
    joined: list[JoinedRow] = []
    problems: list[str] = []
    warnings: list[str] = []
    ledger_rows = read_ledger_rows(ledger)
    unknown = [row_id for row_id in only or [] if row_id not in {row["id"] for row in ledger_rows}]
    if unknown:
        raise MapError(f"--rows names no ledger row: {', '.join(unknown)}")
    for ledger_row in ledger_rows:
        if only is not None and ledger_row["id"] not in only:
            continue
        map_row = map_rows.get(ledger_row["mapId"])
        if map_row is None:
            problems.append(f'ledger row {ledger_row["id"]}: map id {ledger_row["mapId"]} is not in {map_path}')
            continue
        try:
            state = ledger_state(ledger_row, map_row)
            resolved_sides(states, state)
        except MapError as error:
            problems.append(str(error))
            continue
        if ELLIPSIS_PATTERN.search(map_row["realRoute"]):
            problems.append(f'ledger row {ledger_row["id"]}: map row {map_row["id"]} real route "{map_row["realRoute"]}" has a literal ellipsis; use a {{param}} placeholder')
            continue
        if not route_matches(ledger_row["route"], map_row["realRoute"]):
            warnings.append(f'warning: ledger row {ledger_row["id"]}: route {ledger_row["route"]} differs from map row {map_row["id"]} real route {map_row["realRoute"]}')
        joined.append((ledger_row, map_row, state))
    return joined, problems, warnings


def manifest_row(ledger_row: dict[str, str], map_row: dict[str, Any], state: dict[str, str | None], arguments: argparse.Namespace, states: dict[str, Any]) -> dict[str, Any]:
    viewports = row_viewports(map_row, arguments.viewports, arguments.only_viewports)
    if not viewports:
        print(f'warning: ledger row {ledger_row["id"]}: no viewports left after --only-viewports', file=sys.stderr)
    sides = resolved_sides(states, state)
    row: dict[str, Any] = {"id": ledger_row["id"], "mapId": map_row["id"], "protoRoute": map_row["protoRoute"], "realRoute": map_row["realRoute"]}
    if "protoRoot" in map_row:
        row["protoRoot"] = map_row["protoRoot"]
    else:
        row["protoComponent"] = map_row["protoComponent"]
    row.update({"realRoot": map_row["realRoot"], "viewports": viewports, "ignore": map_row["ignore"], "protoSteps": sides["prototype"], "realSteps": sides["real"]})
    env = env_entries(map_row["notes"])
    if env:
        row["env"] = env
    return row


def share_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return row["protoRoute"], row.get("protoComponent", PROTO_ROOT_PREFIX + row.get("protoRoot", "")), json.dumps(row["protoSteps"], sort_keys=True)


def assign_shared_prototypes(rows: list[dict[str, Any]]) -> None:
    first_by_key: dict[tuple[str, str, str], str] = {}
    for row in rows:
        row["shareProto"] = first_by_key.setdefault(share_key(row), row["id"])


def build_manifest(arguments: argparse.Namespace) -> dict[str, Any]:
    map_rows, states = load_checked_map(arguments.map)
    joined, problems, warnings = join_ledger(arguments.ledger, arguments.map, map_rows, states, arguments.rows)
    for warning in warnings:
        print(warning, file=sys.stderr)
    if problems:
        raise MapError("\n".join(problems))
    rows = [manifest_row(ledger_row, map_row, state, arguments, states) for ledger_row, map_row, state in joined]
    assign_shared_prototypes(rows)
    manifest: dict[str, Any] = {"prototypeUrl": arguments.prototype_url, "realUrl": arguments.real_url, "viewports": arguments.viewports, "rows": rows}
    setup = setup_path_for(arguments.map)
    if setup.exists():
        manifest["setup"] = str(setup.resolve())
    return manifest


def viewport_list(text: str) -> list[str]:
    try:
        return parse_viewports(text)
    except MapError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="validate the map; one line per problem")
    check.add_argument("map", type=Path)
    check.add_argument("--ledger", type=Path, help="also join this ledger's Elements rows to the map, as manifest does")
    check.add_argument("--verbose", action="store_true", help="list every advisory warning instead of one summary line per kind")

    row = commands.add_parser("row", help="print one map row as JSON")
    row.add_argument("map", type=Path)
    row.add_argument("id")

    manifest = commands.add_parser("manifest", help="build the capture manifest from the ledger and the map")
    manifest.add_argument("map", type=Path)
    manifest.add_argument("--ledger", required=True, type=Path)
    manifest.add_argument("--prototype-url", required=True)
    manifest.add_argument("--real-url", required=True)
    manifest.add_argument("--viewports", required=True, type=viewport_list, help="full set, comma-separated WxH")
    manifest.add_argument("--only-viewports", type=viewport_list, help="restrict every row to these viewports")
    manifest.add_argument("--rows", type=lambda text: [item.strip() for item in text.split(",") if item.strip()], help="only these ledger row ids, comma-separated")
    manifest.add_argument("--out", required=True, type=Path)

    migrate = commands.add_parser("migrate-actions", help="convert parity-actions/*.json into parity-states.json once")
    migrate.add_argument("map", type=Path)
    return parser.parse_args(argv)


ADVISORY_KINDS = (
    ("is a fixed wait", "fixed waits; prefer waitFor or the capture tool's readiness wait"),
    ("resolves to", "state sides resolving to too many steps; split or shorten them"),
)


def summarize_warnings(warnings: list[str]) -> list[str]:
    counts = {fragment: 0 for fragment, _ in ADVISORY_KINDS}
    others: list[str] = []
    for warning in warnings:
        fragment = next((fragment for fragment, _ in ADVISORY_KINDS if fragment in warning), None)
        if fragment:
            counts[fragment] += 1
        else:
            others.append(warning)
    summaries = [f"warning: {counts[fragment]} {label} (--verbose lists them)" for fragment, label in ADVISORY_KINDS if counts[fragment]]
    return summaries + others


def run_check(arguments: argparse.Namespace) -> int:
    problems, warnings, rows, states = check_map(arguments.map)
    if arguments.ledger and not problems:
        try:
            _, ledger_problems, ledger_warnings = join_ledger(arguments.ledger, arguments.map, rows, states)
        except MapError as error:
            ledger_problems, ledger_warnings = [str(error)], []
        problems += ledger_problems + unfilled_header_lines(arguments.ledger)
        warnings += ledger_warnings
    for line in (warnings if arguments.verbose else summarize_warnings(warnings)) + problems:
        print(line)
    return 1 if problems else 0


def run_row(arguments: argparse.Namespace) -> int:
    rows, states = load_checked_map(arguments.map)
    if arguments.id not in rows:
        raise MapError(f"{arguments.map}: has no row {arguments.id}")
    row = rows[arguments.id]
    row["states"] = [{**state, **resolved_sides(states, state)} for state in row["states"]]
    print(json.dumps(row, indent=2, ensure_ascii=False))
    return 0


def run_manifest(arguments: argparse.Namespace) -> int:
    manifest = build_manifest(arguments)
    arguments.out.parent.mkdir(parents=True, exist_ok=True)
    arguments.out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


def run_migrate(arguments: argparse.Namespace) -> int:
    try:
        for line in parity_states.migrate_actions(arguments.map):
            print(line)
    except parity_states.StatesError as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


def main(argv: list[str]) -> int:
    arguments = parse_arguments(argv)
    runner = {"check": run_check, "row": run_row, "manifest": run_manifest, "migrate-actions": run_migrate}[arguments.command]
    try:
        return runner(arguments)
    except CheckFailed as failure:
        print("\n".join(failure.problems))
        return 1
    except MapError as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

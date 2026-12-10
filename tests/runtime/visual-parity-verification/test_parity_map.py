from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import support  # noqa: E402

MAP_SCRIPT = support.SCRIPTS_DIR / "parity_map.py"

MAP_HEADER = "| Id | Prototype component | Real app root | Routes (real → prototype) | States | Viewports | Ignore | Confidence | Notes |"
SEPARATOR = "|---|---|---|---|---|---|---|---|---|"

ROW_C1 = '| C1 | OrderSummary | [data-parity-root="OrderSummary"] | /orders → /orders | default, empty, hover (order-hover) | | proto:hook:beta; real:path:section > div:nth-of-type(2) | confirmed | Two roots share the summary |'
ROW_C2 = "| C2 | root:main.checkout | main.checkout | /checkout -> /proto/checkout | default | 375x667, 1440x900 | | obvious | none |"
ROW_C3 = "| C3 | OrderSummary | aside.legacy-summary | /orders-legacy → /orders | default | | | confirmed | none |"

LEDGER_HEAD = """# Parity ledger

Session: GEN-123
Parity map: .parity/parity-map.md
Viewport set: 375, 1440
Theme: light

## Elements

| Id | Map id | Route | State | Prototype root | Real app root | Change | Verdict | Evidence |
|---|---|---|---|---|---|---|---|---|
"""

LEDGER_TAIL = """
## Design changes

| Id | What changed | Changed first in | Prototype updated | Production updated | Ledger rows |
|---|---|---|---|---|---|
"""


def map_text(*rows: str, header: str = MAP_HEADER) -> str:
    return "# Parity map\n\nOne row per root pair.\n\n" + "\n".join([header, SEPARATOR, *rows]) + "\n"


def ledger_text(*rows: str) -> str:
    return LEDGER_HEAD + "\n".join(rows) + "\n" + LEDGER_TAIL


def ledger_row(row_id: str, map_id: str, route: str, state: str) -> str:
    return f"| {row_id} | {map_id} | {route} | {state} | OrderSummary | [data-parity-root=\"OrderSummary\"] | modified | PENDING | |"


def run_map(*arguments: str):
    return support._run(MAP_SCRIPT, *arguments)


class ParityMapCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.map_path = self.root / "parity-map.md"
        self.write_states({"order-hover": [{"hover": "button"}]})

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_map(self, *rows: str, header: str = MAP_HEADER) -> Path:
        self.map_path.write_text(map_text(*rows, header=header), encoding="utf-8")
        return self.map_path

    def write_ledger(self, *rows: str) -> Path:
        ledger = self.root / "ledger.md"
        ledger.write_text(ledger_text(*rows), encoding="utf-8")
        return ledger

    def write_states(self, states: dict) -> Path:
        return support.write_json(self.root / "parity-states.json", states)


class CheckTests(ParityMapCase):
    def test_valid_map_passes_silently(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1, ROW_C2, ROW_C3)))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(completed.stdout, "")

    def test_header_mismatch_prints_expected_and_found(self) -> None:
        old_header = "| Id | Prototype component | Real app root | Routes (real → prototype) | States | Pairing confidence | Notes |"
        completed = run_map("check", str(self.write_map(ROW_C1, header=old_header)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn(MAP_HEADER, completed.stdout)
        self.assertIn(old_header, completed.stdout)

    def test_duplicate_id_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1, ROW_C1)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Id "C1" is already used', completed.stdout)

    def test_ids_must_increase_down_the_table(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C2, ROW_C1)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Id "C1" must be greater than "C2"', completed.stdout)

    def test_id_must_be_c_number(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("| C1 |", "| X1 |"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row X1: Id "X1" is not C<n>', completed.stdout)

    def test_missing_routes_arrow_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("/orders → /orders", "/orders /orders"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Routes "/orders /orders" is not <real> → <prototype>', completed.stdout)

    def test_bad_viewport_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C2.replace("375x667, 1440x900", "800x"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C2: Viewports "800x" is not WxH', completed.stdout)

    def test_bad_ignore_entry_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("proto:hook:beta", "hook:beta"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Ignore "hook:beta" is not proto:|real: followed by hook:<value>|path:<prefix>', completed.stdout)

    def test_unknown_confidence_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("| confirmed |", "| maybe |"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Confidence "maybe" is not obvious or confirmed', completed.stdout)

    def test_duplicate_state_name_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("default, empty", "default, default"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: States name "default" is listed twice', completed.stdout)

    def test_empty_states_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C2.replace("| default |", "|  |"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("row C2: States is empty", completed.stdout)

    def test_wrong_cell_count_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C2[:-len(" none |")] + "|")))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("row C2: expected 9 cells, found 8", completed.stdout)

    def test_every_problem_is_listed_on_its_own_line(self) -> None:
        broken = ROW_C1.replace("| confirmed |", "| maybe |").replace("proto:hook:beta", "hook:beta")
        completed = run_map("check", str(self.write_map(broken)))
        lines = completed.stdout.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(line.startswith(f"{self.map_path}: row C1: ") for line in lines), lines)

    def test_empty_prototype_component_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("| OrderSummary |", "|  |"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("row C1: Prototype component is empty", completed.stdout)

    def test_root_prefix_without_selector_fails(self) -> None:
        for cell in ("root:", "root:   "):
            with self.subTest(cell=repr(cell)):
                completed = run_map("check", str(self.write_map(ROW_C2.replace("| root:main.checkout |", f"| {cell} |"))))
                self.assertEqual(completed.returncode, 1)
                self.assertIn('row C2: Prototype component "root:" has no selector after the prefix', completed.stdout)

    def test_header_without_separator_row_reads_nothing(self) -> None:
        self.map_path.write_text("# Parity map\n\nOne row per root pair.\n\n" + "\n".join([MAP_HEADER, ROW_C1]) + "\n", encoding="utf-8")
        completed = run_map("check", str(self.map_path))
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stdout.splitlines(), [f"{self.map_path}: expected a separator row after the header at line 6"])

    def test_header_as_the_last_line_reads_nothing(self) -> None:
        self.map_path.write_text("# Parity map\n\n" + MAP_HEADER + "\n", encoding="utf-8")
        completed = run_map("check", str(self.map_path))
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stdout.splitlines(), [f"{self.map_path}: expected a separator row after the header at line 4"])

    def test_separator_row_with_alignment_colons_is_accepted(self) -> None:
        aligned = "|:--|:-:|--:|---|---|---|---|---|---|"
        self.map_path.write_text("\n".join([MAP_HEADER, aligned, ROW_C1]) + "\n", encoding="utf-8")
        completed = run_map("check", str(self.map_path))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_empty_real_root_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C3.replace("| aside.legacy-summary |", "|  |"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("row C3: Real app root is empty", completed.stdout)

    def test_unbalanced_state_parenthesis_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("hover (order-hover)", "hover (order-hover"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: States "hover (order-hover" is not name or name (state)', completed.stdout)

    def test_arrow_without_surrounding_spaces_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("/orders → /orders", "/orders→/orders"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Routes "/orders→/orders" is not <real> → <prototype>', completed.stdout)

    def test_more_than_one_arrow_is_ambiguous(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("/orders → /orders", "/orders → /a -> /b"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Routes "/orders → /a -> /b" has more than one arrow', completed.stdout)

    def test_blank_lines_inside_the_table_are_skipped(self) -> None:
        self.map_path.write_text(map_text(ROW_C1, "", ROW_C2.replace("| C2 |", "| X2 |")), encoding="utf-8")
        completed = run_map("check", str(self.map_path))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row X2: Id "X2" is not C<n>', completed.stdout)

    def test_pipe_row_after_prose_is_reported_not_read(self) -> None:
        self.map_path.write_text(map_text(ROW_C1) + "\nSome prose.\n\n" + ROW_C2.replace("| C2 |", "| X2 |") + "\n", encoding="utf-8")
        completed = run_map("check", str(self.map_path))
        self.assertEqual(completed.returncode, 1)
        self.assertNotIn("X2", completed.stdout)
        self.assertIn(f"{self.map_path}: row outside the table at line 11", completed.stdout)

    def test_missing_map_file_fails(self) -> None:
        completed = run_map("check", str(self.root / "absent.md"))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("absent.md", completed.stdout + completed.stderr)


class RowTests(ParityMapCase):
    def test_row_parses_states_viewports_and_both_ignore_sides(self) -> None:
        completed = run_map("row", str(self.write_map(ROW_C1, ROW_C2)), "C1")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        row = json.loads(completed.stdout)
        self.assertEqual(row, {
            "id": "C1",
            "protoComponent": "OrderSummary",
            "realRoot": '[data-parity-root="OrderSummary"]',
            "protoRoute": "/orders",
            "realRoute": "/orders",
            "states": [
                {"name": "default", "reference": None, "prototype": [], "real": []},
                {"name": "empty", "reference": None, "prototype": [], "real": []},
                {"name": "hover", "reference": "order-hover", "prototype": [{"hover": "button"}], "real": [{"hover": "button"}]},
            ],
            "viewports": [],
            "ignore": {"prototype": ["hook:beta"], "real": ["path:section > div:nth-of-type(2)"]},
            "confidence": "confirmed",
            "notes": "Two roots share the summary",
        })

    def test_row_with_selector_prototype_emits_proto_root_and_viewport_subset(self) -> None:
        completed = run_map("row", str(self.write_map(ROW_C1, ROW_C2)), "C2")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        row = json.loads(completed.stdout)
        self.assertNotIn("protoComponent", row)
        self.assertEqual(row["protoRoot"], "main.checkout")
        self.assertEqual(row["realRoot"], "main.checkout")
        self.assertEqual((row["realRoute"], row["protoRoute"]), ("/checkout", "/proto/checkout"))
        self.assertEqual(row["viewports"], ["375x667", "1440x900"])
        self.assertEqual(row["ignore"], {"prototype": [], "real": []})
        self.assertEqual(row["confidence"], "obvious")

    def test_row_works_across_a_blank_line_inside_the_table(self) -> None:
        self.map_path.write_text(map_text(ROW_C1, "", ROW_C2), encoding="utf-8")
        check = run_map("check", str(self.map_path))
        self.assertEqual(check.returncode, 0, check.stdout)
        completed = run_map("row", str(self.map_path), "C2")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["protoRoot"], "main.checkout")

    def test_escaped_pipe_in_a_cell_is_unescaped(self) -> None:
        escaped = ROW_C1.replace('[data-parity-root="OrderSummary"]', '[data-parity-root="a\\|b"]')
        completed = run_map("row", str(self.write_map(escaped)), "C1")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["realRoot"], '[data-parity-root="a|b"]')

    def test_unknown_id_exits_one(self) -> None:
        completed = run_map("row", str(self.write_map(ROW_C1)), "C9")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("C9", completed.stderr)
        self.assertEqual(completed.stdout, "")

    def test_row_on_an_invalid_map_reports_the_check_problems(self) -> None:
        completed = run_map("row", str(self.write_map(ROW_C1.replace("| confirmed |", "| maybe |"))), "C1")
        self.assertEqual(completed.returncode, 1)
        self.assertIn('Confidence "maybe"', completed.stdout + completed.stderr)


class StatesReferenceTests(ParityMapCase):
    def test_unknown_reference_fails_check(self) -> None:
        self.write_states({})
        completed = run_map("check", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: States "hover (order-hover)" names a state that is not in parity-states.json', completed.stdout)

    def test_old_file_reference_points_at_migrate(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("(order-hover)", "(order-hover.json)"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("looks like a recipe file; run parity_map.py migrate-actions", completed.stdout)

    def test_states_problems_and_warnings_print(self) -> None:
        self.write_states({"order-hover": [{"hover": "button"}, {"wait": 300}], "loop": [{"use": "loop"}]})
        completed = run_map("check", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('states: state "loop": use cycle: loop -> loop', completed.stdout)
        self.assertIn('warning: ', completed.stdout)
        self.assertIn('1 fixed waits', completed.stdout)

    def write_noisy_states(self) -> None:
        long_state = [{"click": f"#b{index}"} for index in range(13)]
        self.write_states({"order-hover": [{"wait": 1}, {"wait": 2}, {"wait": 3}], "long": long_state})

    def test_advisory_warnings_collapse_to_one_line_per_kind(self) -> None:
        self.write_noisy_states()
        completed = run_map("check", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 0, completed.stdout)
        lines = completed.stdout.splitlines()
        self.assertEqual(len(lines), 2, completed.stdout)
        self.assertIn("3 fixed waits", lines[0])
        self.assertIn("1 state sides resolving", lines[1])
        self.assertNotIn('state "order-hover"', completed.stdout)

    def test_verbose_lists_every_advisory_warning(self) -> None:
        self.write_noisy_states()
        completed = run_map("check", "--verbose", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 0, completed.stdout)
        self.assertEqual(completed.stdout.count("is a fixed wait"), 3)
        self.assertEqual(completed.stdout.count("resolves to 13 steps"), 1)

    def test_summary_keeps_errors_fully_printed_and_exit_code(self) -> None:
        self.write_states({"order-hover": [{"wait": 1}, {"wait": 2}], "loop": [{"use": "loop"}], "bad": [{"nope": 1}]})
        completed = run_map("check", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("2 fixed waits", completed.stdout)
        self.assertIn('state "loop": use cycle: loop -> loop', completed.stdout)
        self.assertIn('state "bad"', completed.stdout)

    def test_warnings_alone_keep_exit_zero(self) -> None:
        self.write_states({"order-hover": [{"hover": "button"}, {"wait": 300}]})
        completed = run_map("check", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 0, completed.stdout)
        self.assertIn("warning:", completed.stdout)

    def test_row_prints_resolved_steps_per_side(self) -> None:
        self.write_states({"frag": [{"click": "#dev"}], "order-hover": {"prototype": [{"use": "frag"}, {"hover": "button"}]}})
        completed = run_map("row", str(self.write_map(ROW_C1)), "C1")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        hover = next(s for s in json.loads(completed.stdout)["states"] if s["name"] == "hover")
        self.assertEqual(hover["reference"], "order-hover")
        self.assertEqual(hover["prototype"], [{"click": "#dev"}, {"hover": "button"}])
        self.assertEqual(hover["real"], [])

    def test_row_prints_states_warnings_on_stderr(self) -> None:
        self.write_states({"order-hover": [{"hover": "button"}, {"wait": 300}]})
        completed = run_map("row", str(self.write_map(ROW_C1)), "C1")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("warning: ", completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["id"], "C1")

    def test_unreadable_states_file_fails_check(self) -> None:
        (self.root / "parity-states.json").write_text("{not json", encoding="utf-8")
        completed = run_map("check", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("cannot read states file", completed.stdout)


class CheckLedgerTests(ParityMapCase):
    def test_ledger_that_joins_passes_silently(self) -> None:
        self.write_map(ROW_C1, ROW_C2)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "hover"), ledger_row("L2", "C2", "/checkout", "default"))
        completed = run_map("check", str(self.map_path), "--ledger", str(ledger))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(completed.stdout, "")

    def test_ledger_state_spelled_as_its_reference_names_the_correct_spelling(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "order-hover"))
        completed = run_map("check", str(self.map_path), "--ledger", str(ledger))
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(
            completed.stdout,
            'ledger row L1: state "order-hover" is not in map row C1 States; "order-hover" is the states-file reference of "hover (order-hover)", so write "hover"\n',
        )

    def test_ledger_join_reports_unknown_map_ids_and_states_like_manifest(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C7", "/orders", "default"), ledger_row("L2", "C1", "/orders", "focused"))
        completed = run_map("check", str(self.map_path), "--ledger", str(ledger))
        self.assertEqual(completed.returncode, 1)
        lines = completed.stdout.splitlines()
        self.assertEqual(len(lines), 2, completed.stdout)
        self.assertTrue(lines[0].startswith("ledger row L1: map id C7 is not in "), lines[0])
        self.assertEqual(lines[1], 'ledger row L2: state "focused" is not in map row C1 States')

    def test_ledger_route_mismatch_is_a_warning(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders?tab=open", "default"))
        completed = run_map("check", str(self.map_path), "--ledger", str(ledger))
        self.assertEqual(completed.returncode, 0)
        self.assertEqual(completed.stdout, "warning: ledger row L1: route /orders?tab=open differs from map row C1 real route /orders\n")

    def test_ledger_route_with_a_filled_placeholder_matches_silently(self) -> None:
        self.write_map(ROW_C1.replace("/orders → /orders", "/orders/{orderId} → /orders/1"))
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders/42", "default"))
        completed = run_map("check", str(self.map_path), "--ledger", str(ledger))
        self.assertEqual(completed.returncode, 0, completed.stdout)
        self.assertEqual(completed.stdout, "")

    def test_bad_route_placeholder_fails(self) -> None:
        completed = run_map("check", str(self.write_map(ROW_C1.replace("/orders → /orders", "/orders/{order id} → /orders/{x"))))
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Routes placeholder "{order id}" must be letters, digits, dash or underscore', completed.stdout)

    def test_setup_that_is_not_executable_fails(self) -> None:
        (self.root / "parity-setup").write_text("#!/bin/sh\n", encoding="utf-8")
        completed = run_map("check", str(self.write_map(ROW_C1)))
        self.assertEqual(completed.returncode, 1)
        self.assertIn("parity-setup is not an executable file", completed.stdout)


class ManifestTests(ParityMapCase):
    def manifest(self, ledger: Path, *extra: str, map_path: Path | None = None):
        out = self.root / "manifest.json"
        completed = run_map(
            "manifest", str(map_path or self.map_path),
            "--ledger", str(ledger),
            "--prototype-url", "http://localhost:5173",
            "--real-url", "http://localhost:8000",
            "--viewports", "375x667,1024x768,1440x900",
            "--out", str(out),
            *extra,
        )
        return completed, out

    def test_manifest_top_level_and_row_shape(self) -> None:
        self.write_map(ROW_C1, ROW_C2, ROW_C3)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "default"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        manifest = support.read_json(out)
        self.assertEqual(manifest["prototypeUrl"], "http://localhost:5173")
        self.assertEqual(manifest["realUrl"], "http://localhost:8000")
        self.assertEqual(manifest["viewports"], ["375x667", "1024x768", "1440x900"])
        self.assertEqual(manifest["rows"], [{
            "id": "L1",
            "mapId": "C1",
            "protoRoute": "/orders",
            "realRoute": "/orders",
            "protoComponent": "OrderSummary",
            "realRoot": '[data-parity-root="OrderSummary"]',
            "viewports": ["375x667", "1024x768", "1440x900"],
            "ignore": {"prototype": ["hook:beta"], "real": ["path:section > div:nth-of-type(2)"]},
            "protoSteps": [],
            "realSteps": [],
            "shareProto": "L1",
        }])

    def test_prototype_is_shared_by_route_and_component(self) -> None:
        self.write_map(ROW_C1, ROW_C2, ROW_C3)
        ledger = self.write_ledger(
            ledger_row("L1", "C1", "/orders", "default"),
            ledger_row("L2", "C3", "/orders-legacy", "default"),
            ledger_row("L3", "C1", "/orders", "hover"),
            ledger_row("L4", "C2", "/checkout", "default"),
            ledger_row("L5", "C1", "/orders", "empty"),
        )
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        rows = {row["id"]: row for row in support.read_json(out)["rows"]}
        self.assertEqual(rows["L1"]["shareProto"], "L1")
        self.assertEqual(rows["L2"]["shareProto"], "L1")
        self.assertEqual(rows["L3"]["shareProto"], "L3")
        self.assertEqual(rows["L4"]["shareProto"], "L4")
        self.assertEqual(rows["L5"]["shareProto"], "L1")
        self.assertEqual(rows["L2"]["realRoot"], "aside.legacy-summary")

    def test_manifest_rows_carry_resolved_steps(self) -> None:
        self.write_states({"order-hover": {"prototype": [{"hover": "button"}], "real": [{"hover": "li"}]}})
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "hover"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        row = json.loads(out.read_text())["rows"][0]
        self.assertEqual(row["protoSteps"], [{"hover": "button"}])
        self.assertEqual(row["realSteps"], [{"hover": "li"}])
        self.assertNotIn("protoActions", row)

    def test_prototype_is_shared_by_resolved_prototype_steps(self) -> None:
        self.write_states({
            "order-hover": {"prototype": [{"click": "#seed"}], "real": [{"hover": "li"}]},
            "order-focus": {"prototype": [{"click": "#seed"}], "real": [{"press": "Tab"}]},
            "order-other": {"prototype": [{"click": "#other"}]},
        })
        self.write_map(ROW_C1.replace("hover (order-hover)", "hover (order-hover), focus (order-focus), other (order-other)"))
        ledger = self.write_ledger(
            ledger_row("L1", "C1", "/orders", "hover"),
            ledger_row("L2", "C1", "/orders", "focus"),
            ledger_row("L3", "C1", "/orders", "other"),
        )
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        rows = {r["id"]: r for r in json.loads(out.read_text())["rows"]}
        self.assertEqual(rows["L2"]["shareProto"], "L1")
        self.assertEqual(rows["L3"]["shareProto"], "L3")

    def test_rows_with_no_prototype_steps_share_the_default_capture(self) -> None:
        self.write_states({"order-hover": {"real": [{"hover": "li"}]}})
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "default"), ledger_row("L2", "C1", "/orders", "hover"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        rows = {r["id"]: r for r in json.loads(out.read_text())["rows"]}
        self.assertEqual(rows["L2"]["shareProto"], "L1")
        self.assertEqual(rows["L2"]["protoSteps"], [])

    def test_selector_prototype_row_emits_proto_root_and_its_viewport_subset(self) -> None:
        self.write_map(ROW_C1, ROW_C2)
        ledger = self.write_ledger(ledger_row("L1", "C2", "/checkout", "default"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        row = support.read_json(out)["rows"][0]
        self.assertNotIn("protoComponent", row)
        self.assertEqual(row["protoRoot"], "main.checkout")
        self.assertEqual(row["viewports"], ["375x667", "1440x900"])

    def test_only_viewports_intersects_each_row(self) -> None:
        self.write_map(ROW_C1, ROW_C2)
        ledger = self.write_ledger(
            ledger_row("L1", "C1", "/orders", "default"),
            ledger_row("L2", "C2", "/checkout", "default"),
        )
        completed, out = self.manifest(ledger, "--only-viewports", "1024x768,1440x900")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        rows = {row["id"]: row for row in support.read_json(out)["rows"]}
        self.assertEqual(rows["L1"]["viewports"], ["1024x768", "1440x900"])
        self.assertEqual(rows["L2"]["viewports"], ["1440x900"])
        self.assertEqual(support.read_json(out)["viewports"], ["375x667", "1024x768", "1440x900"])

    def test_row_left_without_viewports_is_kept_and_warned(self) -> None:
        self.write_map(ROW_C1, ROW_C2)
        ledger = self.write_ledger(ledger_row("L1", "C2", "/checkout", "default"))
        completed, out = self.manifest(ledger, "--only-viewports", "1024x768")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(support.read_json(out)["rows"][0]["viewports"], [])
        self.assertIn("L1", completed.stderr)
        self.assertIn("no viewports", completed.stderr)

    def test_missing_map_id_exits_one(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C7", "/orders", "default"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("ledger row L1: map id C7 is not in", completed.stderr)
        self.assertFalse(out.exists())

    def test_unknown_state_exits_one(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "focused"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 1)
        self.assertIn('ledger row L1: state "focused" is not in map row C1 States', completed.stderr)
        self.assertFalse(out.exists())

    def test_route_mismatch_warns_but_uses_the_map_route(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders?tab=open", "default"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("ledger row L1: route /orders?tab=open differs from map row C1 real route /orders", completed.stderr)
        self.assertEqual(support.read_json(out)["rows"][0]["realRoute"], "/orders")

    def test_non_pending_rows_are_included(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "default").replace("| PENDING |", "| MATCH |"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual([row["id"] for row in support.read_json(out)["rows"]], ["L1"])

    def test_manifest_runs_check_first(self) -> None:
        self.write_map(ROW_C1.replace("| confirmed |", "| maybe |"))
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "default"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 1)
        self.assertIn('row C1: Confidence "maybe" is not obvious or confirmed', completed.stdout)
        self.assertFalse(out.exists())

    def test_unknown_state_reference_fails_manifest(self) -> None:
        self.write_states({})
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "default"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("names a state that is not in parity-states.json", completed.stdout)
        self.assertFalse(out.exists())

    def test_short_ledger_row_exits_one(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger("| L1 | C1 | /orders | default | OrderSummary | x | modified | PENDING |")
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("ledger row L1: expected 9 cells, found 8", completed.stderr)
        self.assertFalse(out.exists())

    def test_manifest_and_ledger_writer_agree_across_an_interior_blank_line(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "default"), "", ledger_row("L2", "C1", "/orders", "empty"))
        completed, out = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual([row["id"] for row in support.read_json(out)["rows"]], ["L1", "L2"])
        written = support.run_ledger("--ledger", str(ledger), "--row", "L2", "--expected", "D1: approved")
        self.assertEqual(written.returncode, 0, written.stderr)
        self.assertIn("| L2 | C1 | /orders | empty | OrderSummary | [data-parity-root=\"OrderSummary\"] | modified | EXPECTED | D1: approved |", ledger.read_text(encoding="utf-8"))

    def test_manifest_records_the_setup_beside_the_map(self) -> None:
        setup = self.root / "parity-setup"
        setup.write_text("#!/bin/sh\necho '{}'\n", encoding="utf-8")
        os.chmod(setup, 0o755)
        self.write_map(ROW_C1)
        completed, out = self.manifest(self.write_ledger(ledger_row("L1", "C1", "/orders", "default")))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(support.read_json(out)["setup"], str(setup.resolve()))

    def test_manifest_without_setup_has_no_setup_key(self) -> None:
        self.write_map(ROW_C1)
        completed, out = self.manifest(self.write_ledger(ledger_row("L1", "C1", "/orders", "default")))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertNotIn("setup", support.read_json(out))

    def test_manifest_keeps_route_placeholders_for_the_capture(self) -> None:
        self.write_map(ROW_C1.replace("/orders → /orders", "/orders/{orderId} → /orders/{orderId}"))
        completed, out = self.manifest(self.write_ledger(ledger_row("L1", "C1", "/orders/{orderId}", "default")))
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(completed.stderr, "")
        row = support.read_json(out)["rows"][0]
        self.assertEqual((row["realRoute"], row["protoRoute"]), ("/orders/{orderId}", "/orders/{orderId}"))

    def test_bad_viewports_flag_exits_two(self) -> None:
        self.write_map(ROW_C1)
        ledger = self.write_ledger(ledger_row("L1", "C1", "/orders", "default"))
        completed, _ = self.manifest(ledger, "--only-viewports", "wide")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("wide", completed.stderr)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "skills" / "ui-ux" / "visual-parity-verification" / "scripts"))

import support  # noqa: E402
import diff_snapshots  # noqa: E402
import test_capture_command as capture_tests  # noqa: E402
import test_parity_map as map_tests  # noqa: E402
import test_write_ledger as ledger_tests  # noqa: E402
from test_diff_findings import GOOD_CONTRAST, compare  # noqa: E402

UNMEASURABLE = {"ratio": None, "needsAnalyzer": True, "largeText": False}
DARK_TEXT = {"color": "rgb(255, 255, 255)", "effectiveBackground": "rgb(0, 0, 0)"}
OTHER_TEXT = {"color": "rgb(250, 250, 250)", "effectiveBackground": "rgb(0, 0, 0)"}


def hero(text: str, style: dict, contrast: dict = UNMEASURABLE, **kwargs):
    return support.node("p", own_text=text, style=style, contrast=contrast, **kwargs)


class SharedContrastTests(unittest.TestCase):
    def test_identical_unmeasurable_pairs_collapse_into_one_shared_finding(self) -> None:
        proto = [hero("One", DARK_TEXT, y=0), hero("Two", DARK_TEXT, y=30)]
        real = [hero("One", DARK_TEXT, y=0), hero("Two", DARK_TEXT, y=30)]
        result = compare(proto, real)
        accessibility = result["findings"]["accessibility"]
        self.assertEqual(len(accessibility), 1, accessibility)
        self.assertEqual(accessibility[0]["check"], "contrast-unmeasurable")
        self.assertTrue(accessibility[0]["shared"])
        self.assertEqual(accessibility[0]["count"], 2)
        self.assertEqual(result["verdict"], "MATCH")

    def test_summary_counts_shared_apart_from_own_accessibility_findings(self) -> None:
        result = compare([hero("One", DARK_TEXT)], [hero("One", DARK_TEXT)])
        line = diff_snapshots.summary_line(result)
        self.assertIn("accessibility=0", line)
        self.assertIn("contrastShared=1", line)

    def test_summary_has_no_shared_count_without_shared_findings(self) -> None:
        result = compare([hero("One", DARK_TEXT, contrast=GOOD_CONTRAST)], [hero("One", DARK_TEXT, contrast=GOOD_CONTRAST)])
        self.assertNotIn("contrastShared", diff_snapshots.summary_line(result))

    def test_one_sided_unmeasurable_still_reports_per_side(self) -> None:
        result = compare([hero("One", DARK_TEXT)], [hero("One", DARK_TEXT, contrast=GOOD_CONTRAST)])
        accessibility = result["findings"]["accessibility"]
        self.assertEqual([(item["side"], item["check"]) for item in accessibility], [("prototype", "contrast-unmeasurable")])
        self.assertFalse(accessibility[0].get("shared"))

    def test_differing_colors_still_report_per_side(self) -> None:
        result = compare([hero("One", DARK_TEXT)], [hero("One", OTHER_TEXT)])
        accessibility = result["findings"]["accessibility"]
        self.assertEqual(sorted(item["side"] for item in accessibility), ["prototype", "real"])
        self.assertTrue(all(not item.get("shared") for item in accessibility))

    def test_ledger_evidence_leaves_shared_findings_out_of_the_accessibility_count(self) -> None:
        shared = {"side": "both", "path": "section > p:nth-of-type(1)", "check": "contrast-unmeasurable", "shared": True, "count": 4}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            ledger = root / "ledger.md"
            ledger.write_text(ledger_tests.LEDGER, encoding="utf-8")
            diff = support.write_json(root / "diffs" / "d.json", ledger_tests.diff_result("MATCH", accessibility=[shared]))
            completed = support.run_ledger("--ledger", str(ledger), "--row", "L1", "--diff", str(diff))
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertNotIn("accessibility=", ledger.read_text(encoding="utf-8"))


class SetHeaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = Path(self.temp.name) / "ledger.md"
        self.ledger.write_text(ledger_tests.LEDGER.replace("GEN-123", "<ticket id or branch>"), encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_sets_only_the_named_lines(self) -> None:
        completed = support.run_ledger("--ledger", str(self.ledger), "--set-header", "--session", "GEN-9", "--theme", "dark")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        lines = self.ledger.read_text(encoding="utf-8").splitlines()
        self.assertIn("Session: GEN-9", lines)
        self.assertIn("Theme: dark", lines)
        self.assertIn("Viewport set: 375, 767, 768, 1023, 1024, 1440", lines)

    def test_sets_viewports(self) -> None:
        support.run_ledger("--ledger", str(self.ledger), "--set-header", "--viewports", "320, 768")
        self.assertIn("Viewport set: 320, 768", self.ledger.read_text(encoding="utf-8").splitlines())

    def test_needs_a_value(self) -> None:
        completed = support.run_ledger("--ledger", str(self.ledger), "--set-header")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("--set-header needs", completed.stderr)

    def test_cannot_combine_with_row_modes(self) -> None:
        completed = support.run_ledger("--ledger", str(self.ledger), "--set-header", "--session", "x", "--row", "L1", "--blocked", "why")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("cannot be combined", completed.stderr)

    def test_missing_header_line_fails(self) -> None:
        self.ledger.write_text(ledger_tests.LEDGER.replace("Theme: light\n", ""), encoding="utf-8")
        completed = support.run_ledger("--ledger", str(self.ledger), "--set-header", "--theme", "dark")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("'Theme:'", completed.stderr)

    def test_never_touches_table_rows(self) -> None:
        before = [line for line in self.ledger.read_text(encoding="utf-8").splitlines() if line.startswith("| L")]
        support.run_ledger("--ledger", str(self.ledger), "--set-header", "--session", "GEN-9")
        after = [line for line in self.ledger.read_text(encoding="utf-8").splitlines() if line.startswith("| L")]
        self.assertEqual(before, after)


class LedgerHeaderCheckTests(map_tests.ParityMapCase):
    def check(self, ledger: Path):
        return map_tests.run_map("check", str(self.map_path), "--ledger", str(ledger))

    def test_placeholder_header_lines_fail_check(self) -> None:
        self.write_map(map_tests.ROW_C1)
        text = map_tests.ledger_text(map_tests.ledger_row("L1", "C1", "/orders", "default"))
        text = text.replace("Session: GEN-123", "Session: <ticket id or branch>").replace("Theme: light", "Theme: <theme or light>")
        ledger = self.root / "ledger.md"
        ledger.write_text(text, encoding="utf-8")
        completed = self.check(ledger)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("ledger header line 3", completed.stdout)
        self.assertIn("ledger header line 6", completed.stdout)
        self.assertNotIn("line 5", completed.stdout)

    def test_filled_header_passes_check(self) -> None:
        self.write_map(map_tests.ROW_C1)
        ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", "/orders", "default"))
        completed = self.check(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout)

    def test_placeholders_in_table_rows_do_not_trip_the_header_check(self) -> None:
        self.write_map(map_tests.ROW_C1)
        ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", "/orders", "default").replace("modified", "<added / modified>"))
        self.assertEqual(self.check(ledger).returncode, 0)


class ManifestRowsTests(map_tests.ParityMapCase):
    manifest = map_tests.ManifestTests.manifest

    def two_row_ledger(self) -> Path:
        self.write_map(map_tests.ROW_C1, map_tests.ROW_C2)
        return self.write_ledger(
            map_tests.ledger_row("L1", "C1", "/orders", "default"),
            map_tests.ledger_row("L2", "C2", "/checkout", "default"),
            map_tests.ledger_row("L3", "C1", "/orders", "empty"),
        )

    def test_rows_filter_keeps_only_the_named_ledger_rows(self) -> None:
        ledger = self.two_row_ledger()
        completed, out = self.manifest(ledger, "--rows", "L3, L2")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual([row["id"] for row in support.read_json(out)["rows"]], ["L2", "L3"])

    def test_rows_filter_reshares_prototypes_among_the_kept_rows(self) -> None:
        ledger = self.two_row_ledger()
        _, out = self.manifest(ledger, "--rows", "L3")
        self.assertEqual(support.read_json(out)["rows"][0]["shareProto"], "L3")

    def test_unknown_row_exits_one(self) -> None:
        ledger = self.two_row_ledger()
        completed, out = self.manifest(ledger, "--rows", "L1,L9")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("--rows names no ledger row: L9", completed.stderr)
        self.assertFalse(out.exists())

    def test_real_route_with_a_literal_ellipsis_is_rejected(self) -> None:
        for route in ("/select#…", "/select#..."):
            with self.subTest(route=route):
                self.write_map(map_tests.ROW_C1.replace("/orders → /orders", f"{route} → /orders"))
                ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", route, "default"))
                completed, out = self.manifest(ledger)
                self.assertEqual(completed.returncode, 1)
                self.assertIn("literal ellipsis; use a {param} placeholder", completed.stderr)
                self.assertFalse(out.exists())
                check = map_tests.run_map("check", str(self.map_path), "--ledger", str(ledger))
                self.assertEqual(check.returncode, 1)
                self.assertIn("{param} placeholder", check.stdout)

    def test_ellipsis_in_a_row_the_ledger_does_not_use_is_ignored(self) -> None:
        self.write_map(map_tests.ROW_C1, map_tests.ROW_C2.replace("/checkout ->", "/checkout#… ->"))
        ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", "/orders", "default"))
        completed, _ = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_rows_filter_scopes_validation_to_the_chosen_rows(self) -> None:
        self.write_map(map_tests.ROW_C1, map_tests.ROW_C2.replace("/checkout ->", "/checkout#… ->"))
        ledger = self.write_ledger(
            map_tests.ledger_row("L1", "C1", "/orders", "default"),
            map_tests.ledger_row("L2", "C2", "/checkout#…", "default"),
        )
        self.assertEqual(self.manifest(ledger, "--rows", "L1")[0].returncode, 0)
        self.assertEqual(self.manifest(ledger)[0].returncode, 1)

    def test_prototype_route_may_keep_an_ellipsis(self) -> None:
        self.write_map(map_tests.ROW_C1.replace("→ /orders", "→ /orders#…"))
        ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", "/orders", "default"))
        completed, _ = self.manifest(ledger)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_env_variables_named_in_a_note_travel_with_the_row(self) -> None:
        note = 'Run alone with PARITY_ARCHIVED_EXERCISES="A,B" and PARITY_WAITLIST_FIXTURE=closed; see C330.'
        self.write_map(map_tests.ROW_C1.replace("Two roots share the summary", note))
        ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", "/orders", "default"))
        _, out = self.manifest(ledger)
        self.assertEqual(support.read_json(out)["rows"][0]["env"], ["PARITY_ARCHIVED_EXERCISES=A,B", "PARITY_WAITLIST_FIXTURE=closed"])

    def test_env_entries_drop_unset_values_and_trailing_punctuation(self) -> None:
        note = "Default run leaves PARITY_WAITLIST_FIXTURE= unset; PARITY_OTHER_FLAG=unset; PARITY_REDUCED=reduced-entries:2."
        self.write_map(map_tests.ROW_C1.replace("Two roots share the summary", note))
        ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", "/orders", "default"))
        _, out = self.manifest(ledger)
        self.assertEqual(
            support.read_json(out)["rows"][0]["env"],
            ["PARITY_OTHER_FLAG", "PARITY_REDUCED=reduced-entries:2", "PARITY_WAITLIST_FIXTURE"],
        )

    def test_rows_without_env_notes_carry_no_env_key(self) -> None:
        self.write_map(map_tests.ROW_C1)
        ledger = self.write_ledger(map_tests.ledger_row("L1", "C1", "/orders", "default"))
        _, out = self.manifest(ledger)
        self.assertNotIn("env", support.read_json(out)["rows"][0])




RAMP_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Ramp</title></head>
<body><section aria-label="Ramp" data-parity-root="Ramp" style="opacity:0.1"><p>Hover card</p></section>
<script>
  const root = document.querySelector("section");
  const start = performance.now();
  const step = (now) => {
    const progress = Math.min((now - start) / 900, 1);
    root.style.opacity = String(0.1 + 0.9 * progress);
    if (progress < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
</script></body></html>
"""


class HarnessBrowserCase(capture_tests.CaptureBrowserTests):
    """Runs only with NODE_PATH set; the inherited tests are not re-run here."""

    def run_manifest(self, work: str, rows: list[dict], viewports: list[str], extra: list[str] | None = None, env: dict[str, str] | None = None):
        manifest_path = capture_tests.write_json(Path(work) / "manifest.json", capture_tests.manifest(rows, viewports))
        out = Path(work) / "out"
        previous = self.env
        self.env = {**previous, **(env or {})}
        try:
            return self.capture(["--manifest", str(manifest_path), "--out", str(out), *(extra or [])]), out
        finally:
            self.env = previous


for _name in [name for name in dir(capture_tests.CaptureBrowserTests) if name.startswith("test_")]:
    setattr(HarnessBrowserCase, _name, None)


class DeadStepTests(HarnessBrowserCase):
    VIEWPORTS = ["800x600", "900x600", "1000x600"]

    def test_step_that_matches_nothing_is_reported_once_and_skips_the_remaining_viewports(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            row = capture_tests.manifest_row("R1", "R1", self.VIEWPORTS, realSteps=[{"click": "#no-such-element"}])
            started = time.monotonic()
            completed, out = self.run_manifest(work, [row], self.VIEWPORTS, ["--step-timeout", "300"])
            elapsed = time.monotonic() - started
            self.assertEqual(completed.returncode, 1, completed.stderr)
            errors = completed.stderr.strip().splitlines()
            self.assertEqual(len(errors), 1, completed.stderr)
            self.assertEqual(
                errors[0],
                "real 800x600 step 0 click: #no-such-element matched no element after 300 ms; skipped 2 more viewports (row R1)",
            )
            self.assertLess(elapsed, 12)
            self.assertFalse((out / "R1" / "real-900x600.json").exists())
            self.assertEqual(len(capture_tests.summary_lines(completed.stdout, "prototype")), 3)

    def test_element_present_but_not_clickable_keeps_trying_every_viewport(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            row = capture_tests.manifest_row("R1", "R1", self.VIEWPORTS, realSteps=[{"click": "div[hidden]"}])
            completed, _ = self.run_manifest(work, [row], self.VIEWPORTS, ["--step-timeout", "300"])
            errors = completed.stderr.strip().splitlines()
            self.assertEqual(len(errors), 3, completed.stderr)
            self.assertNotIn("matched no element", completed.stderr)

    def test_dead_prototype_step_is_reported_once_for_all_sharing_rows(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            steps = [{"click": "#no-such-element"}]
            rows = [
                capture_tests.manifest_row("R1", "R1", self.VIEWPORTS, protoSteps=steps),
                capture_tests.manifest_row("R2", "R1", self.VIEWPORTS, protoSteps=steps),
            ]
            completed, _ = self.run_manifest(work, rows, self.VIEWPORTS, ["--step-timeout", "300"])
            errors = completed.stderr.strip().splitlines()
            self.assertEqual(len(errors), 2, completed.stderr)
            self.assertIn("prototype 800x600 step 0 click: #no-such-element matched no element after 300 ms; skipped 2 more viewports (row R1)", errors[0])
            self.assertIn("shared prototype from R1 was not captured (row R2)", errors[1])

    def test_step_timeout_defaults_to_five_seconds_but_never_exceeds_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            row = capture_tests.manifest_row("R1", "R1", ["800x600"], realSteps=[{"click": "#no-such-element"}])
            completed, _ = self.run_manifest(work, [row], ["800x600"], ["--timeout", "3000"])
            self.assertIn("matched no element after 3000 ms", completed.stderr)

    def test_step_timeout_must_be_a_positive_integer(self) -> None:
        completed = capture_tests.run_capture(["--out", "x", "--step-timeout", "0", "--real-url", "file:///dev/null", "--real-root", "x", "--viewport", "800x600"], cwd=support.REPO_ROOT, env=self.env)
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--step-timeout must be a positive integer", completed.stderr)


class StillLayoutPaintTests(HarnessBrowserCase):
    def test_capture_waits_for_a_script_driven_opacity_ramp_on_the_root(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            page = Path(work) / "ramp.html"
            page.write_text(RAMP_PAGE, encoding="utf-8")
            completed = self.capture([
                "--real-url", page.as_uri(), "--real-root", '[data-parity-root="Ramp"]',
                "--viewport", "800x600", "--out", work,
            ])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            snapshot = json.loads((Path(work) / "real-800x600.json").read_text(encoding="utf-8"))
            self.assertEqual(snapshot["root"]["style"]["opacity"], "1")


class PlaywrightResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        if capture_tests.node_path() is None:
            self.skipTest("node is not on PATH")
        node_path_env = os.environ.get("NODE_PATH")
        if not node_path_env:
            self.skipTest("NODE_PATH is not set; there is no Playwright to resolve")
        self.playwright_dir = next((Path(entry) / "playwright" for entry in node_path_env.split(os.pathsep) if (Path(entry) / "playwright").is_dir()), None)
        if self.playwright_dir is None:
            self.skipTest("no playwright package on NODE_PATH")

    def run_one_row(self, work: str, env: dict[str, str], cwd: Path | None = None):
        page = Path(work) / "page.html"
        page.write_text("<!doctype html><html lang=en><title>x</title><section aria-label=x data-parity-root=x>hi</section>", encoding="utf-8")
        completed = capture_tests.run_capture(
            ["--out", str(Path(work) / "out"), "--viewport", "800x600", "--real-url", page.as_uri(), "--real-root", "[data-parity-root=x]"],
            cwd=cwd or Path(work), env={**capture_tests.base_env(), **env},
        )
        return completed

    def test_playwright_from_flag_and_env_resolve_without_node_path(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            project = Path(work) / "project"
            (project / "node_modules").mkdir(parents=True)
            (project / "node_modules" / "playwright").symlink_to(self.playwright_dir)
            via_env = self.run_one_row(work, {"PARITY_PLAYWRIGHT_FROM": str(project)})
            self.assertEqual(via_env.returncode, 0, via_env.stderr)

    def test_at_playwright_test_resolves_from_the_working_directory(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            project = Path(work) / "project"
            package = project / "node_modules" / "@playwright" / "test"
            package.mkdir(parents=True)
            (package / "package.json").write_text(json.dumps({"name": "@playwright/test", "version": "9.9.9", "main": "index.js"}), encoding="utf-8")
            (package / "index.js").write_text(f"module.exports = require({json.dumps(str(self.playwright_dir))});", encoding="utf-8")
            completed = self.run_one_row(work, {}, cwd=project)
            self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_missing_chromium_names_the_playwright_version_and_path(self) -> None:
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as empty_browsers:
            completed = self.run_one_row(work, {"NODE_PATH": os.environ["NODE_PATH"], "PLAYWRIGHT_BROWSERS_PATH": empty_browsers})
            self.assertEqual(completed.returncode, 1, completed.stderr)
            version = json.loads((self.playwright_dir / "package.json").read_text(encoding="utf-8"))["version"]
            self.assertIn(f"chromium is not installed for playwright {version}", completed.stderr)
            self.assertIn(str(self.playwright_dir.resolve()), completed.stderr)

    def test_unresolvable_playwright_lists_what_was_tried_and_the_flag(self) -> None:
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as empty:
            completed = self.run_one_row(work, {"NODE_PATH": empty})
            self.assertEqual(completed.returncode, 2, completed.stderr)
            self.assertIn("@playwright/test", completed.stderr)
            self.assertIn("--playwright-from", completed.stderr)


class UnsetEnvWarningTests(HarnessBrowserCase):
    def row(self, *env: str) -> dict:
        return capture_tests.manifest_row("R1", "R1", ["800x600"], env=list(env))

    def run_row(self, env_entries: tuple[str, ...], env: dict[str, str] | None = None):
        with tempfile.TemporaryDirectory() as work:
            completed, _ = self.run_manifest(work, [self.row(*env_entries)], ["800x600"], env=env or {})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed

    def test_warns_when_a_named_value_is_not_set(self) -> None:
        completed = self.run_row(("PARITY_FIXTURE_UNDER_TEST=reduced-entries:2",))
        self.assertEqual(
            completed.stderr.strip(),
            "warning: row R1: its map note names PARITY_FIXTURE_UNDER_TEST=reduced-entries:2, which this run does not have",
        )

    def test_warns_when_the_variable_has_a_different_value(self) -> None:
        completed = self.run_row(("PARITY_FIXTURE_UNDER_TEST=reduced-entries:2",), {"PARITY_FIXTURE_UNDER_TEST": "closed"})
        self.assertIn("PARITY_FIXTURE_UNDER_TEST=reduced-entries:2", completed.stderr)

    def test_stays_quiet_when_the_value_matches(self) -> None:
        completed = self.run_row(("PARITY_FIXTURE_UNDER_TEST=reduced-entries:2",), {"PARITY_FIXTURE_UNDER_TEST": "reduced-entries:2"})
        self.assertEqual(completed.stderr, "")

    def test_a_bare_name_never_warns(self) -> None:
        self.assertEqual(self.run_row(("PARITY_FIXTURE_UNDER_TEST",)).stderr, "")


if __name__ == "__main__":
    unittest.main()

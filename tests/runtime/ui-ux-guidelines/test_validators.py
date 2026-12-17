from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SKILL_DIR = REPO_ROOT / "skills" / "ui-ux" / "ui-ux-guidelines"
SCRIPTS_DIR = SKILL_DIR / "scripts"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
NODE = shutil.which("node")


def run_script(name: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [NODE, str(SCRIPTS_DIR / name), *arguments], capture_output=True, text=True, check=False, timeout=180
    )


def browser_available() -> bool:
    probe = "import('./lib/browser.mjs').then(m => m.findBrowser()).catch(() => process.exit(1))"
    return subprocess.run([NODE, "-e", probe], cwd=SCRIPTS_DIR, capture_output=True, check=False).returncode == 0


@unittest.skipIf(NODE is None, "node is not on PATH")
class ContrastTokenTests(unittest.TestCase):
    def test_reference_apca_vectors(self) -> None:
        cases = {("#888888", "#FFFFFF"): 63.1, ("#FFFFFF", "#888888"): 68.5, ("#000000", "#FFFFFF"): 106.0, ("#FFFFFF", "#000000"): 107.9}
        for (foreground, background), expected in cases.items():
            completed = run_script(
                "contrast-audit.mjs", "tokens", "--method", "apca", "--apca-lookup", "none",
                "--pair", f"{foreground}:{background}:discernible", "--verbose",
            )
            report = json.loads(completed.stdout)
            self.assertEqual(report["passes"][0]["measured"]["value"], expected)

    def test_high_contrast_pairs_pass_in_every_color_syntax(self) -> None:
        completed = run_script("contrast-audit.mjs", "tokens", "--input", str(FIXTURES / "pairs-pass.json"))
        self.assertEqual(completed.returncode, 0, completed.stdout)
        self.assertEqual(json.loads(completed.stdout)["summary"]["result"], "pass")

    def test_low_contrast_pairs_fail_with_corrective_values(self) -> None:
        completed = run_script("contrast-audit.mjs", "tokens", "--input", str(FIXTURES / "pairs-fail.json"))
        self.assertEqual(completed.returncode, 1)
        violations = json.loads(completed.stdout)["violations"]
        failed = {(violation["tokenId"], violation["ruleId"]) for violation in violations}
        self.assertIn(("text.muted.light", "CT-WCAG-TEXT-NORMAL"), failed)
        self.assertIn(("icon.close", "CT-APCA-ICON-FINE"), failed)
        for violation in violations:
            self.assertRegex(violation["correctiveValue"], r"^#[0-9A-F]{6}$")
            self.assertGreaterEqual(violation["correctiveMeasured"], violation["expected"]["value"])

    def test_dark_mode_pair_passes_wcag_but_fails_apca(self) -> None:
        completed = run_script("contrast-audit.mjs", "tokens", "--pair", "#8b8b8b:#000000:text:16:400")
        self.assertEqual(completed.returncode, 1)
        violations = json.loads(completed.stdout)["violations"]
        self.assertEqual([violation["ruleId"] for violation in violations], ["CT-APCA-TEXT"])
        self.assertEqual(violations[0]["correctiveTarget"], "foreground")

    def test_unparsable_color_is_a_usage_error(self) -> None:
        completed = run_script("contrast-audit.mjs", "tokens", "--pair", "nope:#ffffff")
        self.assertEqual(completed.returncode, 2)


@unittest.skipIf(NODE is None, "node is not on PATH")
class RenderedPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not browser_available():
            raise unittest.SkipTest("no Chromium-based browser is installed")

    def test_compliant_page_passes_geometry(self) -> None:
        completed = run_script("geometry-audit.mjs", str(FIXTURES / "compliant.html"))
        self.assertEqual(completed.returncode, 0, completed.stdout)
        page = json.loads(completed.stdout)["pages"][0]
        for rule in ("TARGET-SIZE", "REFLOW-OVERFLOW", "LINE-LENGTH", "SPACING-RATIO", "LABEL-ASSOC", "TEXT-RESIZE-200"):
            self.assertIn(rule, page["passedRules"])

    def test_defects_page_fails_geometry(self) -> None:
        completed = run_script("geometry-audit.mjs", str(FIXTURES / "defects.html"))
        self.assertEqual(completed.returncode, 1)
        results = json.loads(completed.stdout)["pages"][0]["results"]
        found = {(result["ruleId"], result["viewport"]) for result in results}
        self.assertIn(("REFLOW-OVERFLOW", "320x800"), found)
        self.assertIn(("TARGET-SIZE", "375x800"), found)
        self.assertIn(("TARGET-GAP", "375x800"), found)
        self.assertIn(("LINE-LENGTH", "1440x900"), found)
        self.assertIn(("BODY-FONT-SIZE", "320x800"), found)
        self.assertIn(("SPACING-RATIO", "1440x900"), found)
        self.assertIn(("LABEL-ASSOC", None), found)
        self.assertIn(("IMG-ALT", None), found)
        self.assertIn(("VIEWPORT-ZOOM", None), found)
        save = next(r for r in results if r["ruleId"] == "TARGET-SIZE" and r["selector"].endswith("button:nth-of-type(1)"))
        self.assertEqual(save["measured"]["height"], 30)
        self.assertEqual(save["corrective"], {"width": 48, "height": 48})

    def test_tap_areas_and_option_groups(self) -> None:
        completed = run_script("geometry-audit.mjs", str(FIXTURES / "hit-areas.html"), "--rules", "TARGET-SIZE,TARGET-GAP", "--viewports", "1440")
        self.assertEqual(completed.returncode, 1)
        results = json.loads(completed.stdout)["pages"][0]["results"]
        found = {(result["ruleId"], result["selector"]): result["measured"] for result in results}
        self.assertEqual(
            set(found),
            {
                ("TARGET-GAP", "#pin <-> #archive"),
                ("TARGET-SIZE", "#narrow"),
                ("TARGET-GAP", "#density <-> #reset"),
                ("TARGET-SIZE", "#short"),
            },
        )
        self.assertEqual(found[("TARGET-GAP", "#pin <-> #archive")], 0)
        self.assertEqual(found[("TARGET-SIZE", "#narrow")]["width"], 30)
        self.assertEqual(found[("TARGET-GAP", "#density <-> #reset")], 4)

    def test_compliant_page_passes_dom_contrast(self) -> None:
        completed = run_script("contrast-audit.mjs", "dom", "--html", str(FIXTURES / "compliant.html"))
        self.assertEqual(completed.returncode, 0, completed.stdout)

    def test_defects_page_fails_dom_contrast(self) -> None:
        completed = run_script("contrast-audit.mjs", "dom", "--html", str(FIXTURES / "defects.html"), "--viewports", "375")
        self.assertEqual(completed.returncode, 1)
        rules = {violation["ruleId"] for violation in json.loads(completed.stdout)["violations"]}
        self.assertLessEqual({"CT-WCAG-TEXT-NORMAL", "CT-WCAG-INPUT-BORDER", "CT-WCAG-BUTTON-BOUNDARY"}, rules)

    def test_control_boundary_is_the_better_of_fill_and_border(self) -> None:
        completed = run_script("contrast-audit.mjs", "dom", "--html", str(FIXTURES / "boundaries.html"), "--viewports", "375", "--verbose")
        self.assertEqual(completed.returncode, 1)
        report = json.loads(completed.stdout)
        self.assertEqual({violation["selector"] for violation in report["violations"]}, {"#faint"})
        self.assertEqual({violation["boundary"] for violation in report["violations"]}, {"border"})
        outlined = [entry for entry in report["passes"] if entry["selector"] == "#outlined" and entry["ruleId"] == "CT-WCAG-UI-COMPONENT"]
        self.assertEqual(outlined[0]["boundary"], "border")
        self.assertGreaterEqual(outlined[0]["measured"]["value"], 3)

    SCOPED = str(FIXTURES / "scoped.html")
    WHOLE_DOCUMENT = {"DOC-LANG", "DOC-TITLE", "VIEWPORT-ZOOM", "LANDMARKS"}

    def scoped_geometry(self, *arguments: str) -> tuple[int, dict]:
        completed = run_script("geometry-audit.mjs", self.SCOPED, "--viewports", "375", *arguments)
        return completed.returncode, (json.loads(completed.stdout) if completed.stdout.strip() else {})

    def test_geometry_scope_reports_only_inside_the_scope(self) -> None:
        code, report = self.scoped_geometry("--scope", "#changed")
        self.assertEqual(code, 1)
        self.assertEqual(report["config"]["scope"], "#changed")
        page = report["pages"][0]
        found = {(result["ruleId"], result["selector"]) for result in page["results"]}
        self.assertIn(("TARGET-SIZE", "#inside-small"), found)
        self.assertNotIn(("TARGET-SIZE", "#outside-small"), found)
        self.assertFalse(self.WHOLE_DOCUMENT & {rule for rule, _ in found})
        self.assertFalse(self.WHOLE_DOCUMENT & set(page["passedRules"]))

    def test_geometry_scope_reports_a_pair_with_one_element_inside(self) -> None:
        _, report = self.scoped_geometry("--scope", "#changed", "--rules", "TARGET-GAP")
        selectors = [result["selector"] for result in report["pages"][0]["results"]]
        self.assertTrue(any("#inside-near" in selector and "#outside-near" in selector for selector in selectors))
        self.assertFalse(any("#outside-small" in selector and "#inside" not in selector for selector in selectors))

    def test_geometry_scope_reports_overflow_only_from_inside(self) -> None:
        _, outside = self.scoped_geometry("--scope", "#changed", "--rules", "REFLOW-OVERFLOW")
        self.assertEqual(outside["pages"][0]["results"], [])
        code, inside = self.scoped_geometry("--scope", "#wide", "--rules", "REFLOW-OVERFLOW")
        self.assertEqual(code, 1)
        self.assertEqual([result["ruleId"] for result in inside["pages"][0]["results"]], ["REFLOW-OVERFLOW"])

    def test_geometry_scope_on_a_clean_region_passes_a_page_with_defects(self) -> None:
        code, report = self.scoped_geometry("--scope", "#clean")
        self.assertEqual(code, 0, report)

    def test_geometry_scope_that_matches_nothing_or_is_invalid_did_not_run(self) -> None:
        for selector in ("#absent", "["):
            completed = run_script("geometry-audit.mjs", self.SCOPED, "--scope", selector)
            self.assertEqual(completed.returncode, 2, selector)

    def test_geometry_scope_edges(self) -> None:
        size = ("--rules", "TARGET-SIZE")
        on_itself = self.scoped_geometry("--scope", "#inside-small", *size)[1]["pages"][0]["results"]
        self.assertEqual([result["selector"] for result in on_itself], ["#inside-small"])
        several = self.scoped_geometry("--scope", "section", *size)[1]["pages"][0]["results"]
        self.assertIn("#inside-small", [result["selector"] for result in several])
        excluded = self.scoped_geometry("--scope", "#changed", "--exclude", "#inside-small", *size)[1]["pages"][0]["results"]
        self.assertEqual(excluded, [])

    def scoped_contrast(self, selector: str) -> subprocess.CompletedProcess[str]:
        return run_script("contrast-audit.mjs", "dom", "--html", self.SCOPED, "--viewports", "375", "--scope", selector)

    def test_contrast_scope_reports_only_inside_the_scope(self) -> None:
        completed = self.scoped_contrast("#changed")
        self.assertEqual(completed.returncode, 1)
        report = json.loads(completed.stdout)
        self.assertEqual(report["scope"], "#changed")
        selectors = {violation["selector"] for violation in report["violations"]}
        self.assertIn("#inside-faint", selectors)
        self.assertNotIn("#outside-faint", selectors)
        self.assertGreater(report["excluded"]["out-of-scope"], 0)

    def test_contrast_scope_on_a_clean_region_passes_a_page_with_defects(self) -> None:
        completed = self.scoped_contrast("#clean")
        self.assertEqual(completed.returncode, 0, completed.stdout)

    def test_contrast_scope_that_matches_nothing_or_is_invalid_did_not_run(self) -> None:
        for selector in ("#absent", "["):
            self.assertEqual(self.scoped_contrast(selector).returncode, 2, selector)

    GROUPS = str(FIXTURES / "scoped-groups.html")

    def group_results(self, rule: str, selector: str) -> tuple[int, list[str]]:
        completed = run_script("geometry-audit.mjs", self.GROUPS, "--viewports", "375", "--rules", rule, "--scope", selector)
        report = json.loads(completed.stdout) if completed.stdout.strip() else {"pages": [{"results": []}]}
        return completed.returncode, [result["selector"] for result in report["pages"][0]["results"]]

    def test_geometry_scope_inside_an_option_group_reports_the_groups_gap(self) -> None:
        self.assertEqual(self.group_results("TARGET-GAP", "#tab-b"), (1, ["#tabs <-> #after-tabs"]))

    def test_geometry_scope_on_one_group_still_compares_it_with_its_siblings(self) -> None:
        self.assertEqual(self.group_results("SPACING-RATIO", "#loose"), (1, ["#loose"]))

    def test_scope_present_at_only_one_viewport_runs_in_either_order(self) -> None:
        for viewports in ("375,1440", "1440,375"):
            geometry = run_script(
                "geometry-audit.mjs", self.GROUPS, "--viewports", viewports, "--rules", "TARGET-SIZE", "--scope", "#narrow-only"
            )
            self.assertEqual(geometry.returncode, 1, viewports)
            contrast = run_script("contrast-audit.mjs", "dom", "--html", self.GROUPS, "--viewports", viewports, "--scope", "#narrow-only")
            self.assertEqual(contrast.returncode, 0, f"{viewports}: {contrast.stdout} {contrast.stderr}")

    def test_an_empty_scope_or_a_scope_that_leaves_no_rule_did_not_run(self) -> None:
        self.assertEqual(run_script("geometry-audit.mjs", self.SCOPED, "--scope", "").returncode, 2)
        self.assertEqual(self.scoped_contrast("").returncode, 2)
        self.assertEqual(self.scoped_geometry("--scope", "#changed", "--rules", "DOC-LANG")[0], 2)

    def test_geometry_scope_checks_every_matching_subtree(self) -> None:
        results = self.scoped_geometry("--scope", ".small", "--rules", "TARGET-SIZE")[1]["pages"][0]["results"]
        self.assertEqual({result["selector"] for result in results}, {"#outside-small", "#inside-small"})

    def test_contrast_scope_edges(self) -> None:
        def faint(*arguments: str) -> set[str]:
            completed = run_script("contrast-audit.mjs", "dom", "--html", self.SCOPED, "--viewports", "375", *arguments)
            return {violation["selector"] for violation in json.loads(completed.stdout)["violations"]}

        self.assertEqual(faint("--scope", "#inside-faint"), {"#inside-faint"})
        self.assertEqual(faint("--scope", ".faint"), {"#outside-faint", "#inside-faint"})
        self.assertNotIn("#inside-faint", faint("--scope", "#changed", "--ignore", "#inside-faint"))

    def test_missing_input_is_a_usage_error(self) -> None:
        completed = run_script("geometry-audit.mjs", str(FIXTURES / "absent.html"))
        self.assertEqual(completed.returncode, 2)


if __name__ == "__main__":
    unittest.main()

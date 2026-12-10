from __future__ import annotations

import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import support  # noqa: E402

CAPTURE_SCRIPT = support.SCRIPTS_DIR / "capture-snapshots.mjs"
FIXTURE = Path(__file__).resolve().parent / "browser" / "fixture.html"
ALLOWED_ENV_KEYS = {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TZ"}
FIXTURE_URL = f"file://{FIXTURE}"
ROOT_AFTER_CLICK = FIXTURE.parent / "root-after-click.html"
FIXTURE_DIR_URL = f"file://{FIXTURE.parent}/"
FIXTURE_DIRECT_CHILDREN = 9
"""h2, p, p (through the wrapper div), button, label, the unparseable-bg div,
button, span, span (through the colors div); the img is a childless wrapper."""
ROOT_LINE = r'\d+ nodes children=9 root=section region "Order summary" [\d.]+x[\d.]+'


def node_path() -> str | None:
    return shutil.which("node")


def base_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if key in ALLOWED_ENV_KEYS}


def write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def manifest_row(row_id: str, share: str, viewports: list[str], **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "id": row_id,
        "mapId": "C1",
        "protoRoute": "fixture.html",
        "realRoute": "fixture.html",
        "protoRoot": "OrderSummary",
        "realRoot": "OrderSummary",
        "viewports": viewports,
        "ignore": {"prototype": [], "real": []},
        "protoSteps": [],
        "realSteps": [],
        "shareProto": share,
    }
    if "protoComponent" in overrides:
        del row["protoRoot"]
    row.update(overrides)
    return row


def manifest(rows: list[dict[str, object]], viewports: list[str], base_url: str = FIXTURE_DIR_URL) -> dict[str, object]:
    return {"prototypeUrl": base_url, "realUrl": base_url, "viewports": viewports, "rows": rows}


def summary_lines(stdout: str, side: str) -> list[str]:
    return [line for line in stdout.splitlines() if line.startswith(f"{side} ")]


def run_capture(args: list[str], *, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    node = node_path()
    assert node is not None
    return subprocess.run(
        [node, str(CAPTURE_SCRIPT), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class CaptureCommandTests(unittest.TestCase):
    def test_script_passes_node_syntax_check(self) -> None:
        node = node_path()
        if node is None:
            self.skipTest("node is not on PATH")
        completed = subprocess.run([node, "--check", str(CAPTURE_SCRIPT)], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_missing_playwright_exits_two(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")
        with tempfile.TemporaryDirectory() as cwd_dir, tempfile.TemporaryDirectory() as empty_node_path, tempfile.TemporaryDirectory() as out_dir:
            env = base_env()
            env["NODE_PATH"] = empty_node_path
            completed = run_capture(
                [
                    "--out", out_dir,
                    "--viewport", "800x600",
                    "--real-url", "file:///dev/null",
                    "--real-root", "x",
                ],
                cwd=Path(cwd_dir),
                env=env,
            )
            self.assertEqual(completed.returncode, 2, completed.stderr)
            self.assertIn("playwright", completed.stderr)

    def test_help_prints_usage_and_exits_zero(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")
        for flag in ("--help", "-h"):
            with self.subTest(flag=flag):
                completed = run_capture([flag], cwd=support.REPO_ROOT, env=base_env())
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assertEqual(completed.stderr, "")
                self.assertTrue(completed.stdout.startswith("usage: capture-snapshots.mjs"))
                self.assertIn("--timeout MS", completed.stdout)
                self.assertIn("default 30000", completed.stdout)

    def test_usage_error_without_any_side_exits_two(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")
        with tempfile.TemporaryDirectory() as cwd_dir, tempfile.TemporaryDirectory() as out_dir:
            completed = run_capture(
                ["--out", out_dir, "--viewport", "800x600"],
                cwd=Path(cwd_dir),
                env=base_env(),
            )
            self.assertEqual(completed.returncode, 2)

    def test_side_sub_flag_without_its_url_flag_exits_two(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")
        with tempfile.TemporaryDirectory() as cwd_dir, tempfile.TemporaryDirectory() as out_dir:
            completed = run_capture(
                [
                    "--out", out_dir,
                    "--viewport", "800x600",
                    "--prototype-url", "file:///dev/null",
                    "--prototype-root", "section",
                    "--real-root", "x",
                ],
                cwd=Path(cwd_dir),
                env=base_env(),
            )
            self.assertEqual(completed.returncode, 2, completed.stderr)
            self.assertEqual(len(completed.stderr.strip().splitlines()), 1)
            self.assertIn("--real-root", completed.stderr)

    def test_real_capture_writes_file_and_matches_itself(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")
        node_path_env = os.environ.get("NODE_PATH")
        if not node_path_env:
            self.skipTest("NODE_PATH is not set; playwright cannot resolve for a real capture")

        env = base_env()
        env["NODE_PATH"] = node_path_env

        with tempfile.TemporaryDirectory() as out_dir:
            completed = run_capture(
                [
                    "--real-url", f"file://{FIXTURE}",
                    "--real-root", "OrderSummary",
                    "--viewport", "800x600",
                    "--out", out_dir,
                ],
                cwd=support.REPO_ROOT,
                env=env,
            )
            if completed.returncode == 2 and "playwright is not installed" in completed.stderr:
                self.skipTest("playwright does not resolve through this NODE_PATH")

            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(completed.stdout.startswith("real 800x600"), completed.stdout)

            snapshot_path = Path(out_dir) / "real-800x600.json"
            self.assertTrue(snapshot_path.exists())

            diff_out = Path(out_dir) / "diff.json"
            diff_completed = support.run_diff(
                "--prototype", str(snapshot_path),
                "--real", str(snapshot_path),
                "--out", str(diff_out),
            )
            self.assertEqual(diff_completed.returncode, 0, diff_completed.stderr)
            result = support.read_json(diff_out)
            self.assertEqual(result["verdict"], "MATCH")


FAKE_PLAYWRIGHT = """
const fs = require("fs");
const log = (entry) => fs.appendFileSync(process.env.FAKE_PLAYWRIGHT_LOG, JSON.stringify(entry) + "\\n");
const page = {
  route: async (url) => log({ route: url }),
  clock: { setFixedTime: async (time) => log({ clock: time }) },
  goto: async (url) => { log({ goto: url }); throw new Error("fake page stops here"); },
  close: async () => {},
};
const context = {
  setExtraHTTPHeaders: async (headers) => log({ headers }),
  newPage: async () => page,
  close: async () => log({ closeContext: true }),
};
module.exports = {
  chromium: {
    launch: async () => ({
      newContext: async (options) => { log({ newContext: options }); return context; },
      close: async () => log({ closeBrowser: true }),
    }),
  },
};
"""

SETUP_SCRIPT = """#!/bin/sh
if [ "$1" = start ]; then
  echo "start $PARITY_REAL_URL $(pwd)" >> "$SETUP_LOG"
  cat "$SETUP_OUTPUT"
  exit "${SETUP_EXIT:-0}"
fi
echo "stop" >> "$SETUP_LOG"
cat >> "$SETUP_LOG"
"""


class QuietFixtureHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


class CaptureSetupTests(unittest.TestCase):
    def setUp(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")
        self.temp = tempfile.TemporaryDirectory()
        self.work = Path(self.temp.name).resolve()
        fake = self.work / "fake-modules" / "playwright"
        fake.mkdir(parents=True)
        (fake / "index.js").write_text(FAKE_PLAYWRIGHT, encoding="utf-8")
        self.setup_file = self.work / ".parity" / "parity-setup"
        self.setup_file.parent.mkdir()
        self.setup_file.write_text(SETUP_SCRIPT, encoding="utf-8")
        self.setup_file.chmod(0o755)
        self.log = self.work / "playwright.log"
        self.setup_log = self.work / "setup.log"
        self.env = base_env()
        self.env.update({
            "NODE_PATH": str(self.work / "fake-modules"),
            "FAKE_PLAYWRIGHT_LOG": str(self.log),
            "SETUP_LOG": str(self.setup_log),
            "SETUP_OUTPUT": str(self.work / "setup-output.json"),
        })

    def tearDown(self) -> None:
        self.temp.cleanup()

    def capture(self, rows: list[dict[str, object]], setup_output: object, **manifest_keys: object) -> subprocess.CompletedProcess[str]:
        write_json(self.work / "setup-output.json", setup_output)
        data = manifest(rows, ["800x600"], base_url="http://localhost:8000/")
        data["setup"] = str(self.setup_file)
        data.update(manifest_keys)
        manifest_path = write_json(self.work / "manifest.json", data)
        return run_capture(["--manifest", str(manifest_path), "--out", str(self.work / "out")], cwd=self.work, env=self.env)

    def browser_log(self) -> list[dict[str, object]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_setup_output_fills_routes_merges_auth_and_tears_down(self) -> None:
        output = {"real": {"storageState": "auth/real.json", "headers": {"X-Tenant": "t1"}}, "params": {"programId": 42}, "teardown": True}
        row = manifest_row("R1", "R1", ["800x600"], realRoute="programs/{programId}", realSteps=[{"route": {"url": "**/api/programs/*", "json": {"items": []}}}])
        completed = self.capture([row], output, real={"headers": {"X-Base": "1"}})
        self.assertEqual(completed.returncode, 1, completed.stderr)
        entries = self.browser_log()
        real_context = next(entry["newContext"] for entry in entries if "newContext" in entry and "storageState" in entry["newContext"])
        self.assertEqual(real_context["storageState"], str(self.work / "auth" / "real.json"))
        self.assertIn({"headers": {"X-Base": "1", "X-Tenant": "t1"}}, entries)
        real_goto = entries.index({"goto": "http://localhost:8000/programs/42"})
        self.assertEqual(entries[real_goto - 1], {"route": "**/api/programs/*"})
        setup_lines = self.setup_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(setup_lines[0], f"start http://localhost:8000/ {self.work}")
        self.assertEqual(setup_lines[1], "stop")
        self.assertEqual(json.loads("\n".join(setup_lines[2:])), output)

    def test_missing_route_parameter_names_the_row_and_skips_the_browser(self) -> None:
        row = manifest_row("R1", "R1", ["800x600"], realRoute="programs/{programId}")
        completed = self.capture([row], {"params": {}, "teardown": True})
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertEqual(completed.stderr, 'row R1: real route "programs/{programId}" needs parameter "programId", which the setup did not print\n')
        self.assertEqual(self.browser_log(), [])
        self.assertIn("stop", self.setup_log.read_text(encoding="utf-8").splitlines())

    def test_failing_setup_stops_before_the_browser_without_teardown(self) -> None:
        self.env["SETUP_EXIT"] = "3"
        completed = self.capture([manifest_row("R1", "R1", ["800x600"])], {"teardown": True})
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertTrue(completed.stderr.startswith(f"setup {self.setup_file} start exited 3: "), completed.stderr)
        self.assertEqual(self.browser_log(), [])
        self.assertNotIn("stop", self.setup_log.read_text(encoding="utf-8").splitlines())

    def test_unknown_setup_key_is_reported_and_teardown_still_runs(self) -> None:
        completed = self.capture([manifest_row("R1", "R1", ["800x600"])], {"session": "x", "teardown": True})
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertEqual(
            completed.stderr,
            f'setup {self.setup_file} start output has unknown key "session" (expected prototype, real, params, teardown)\n',
        )
        self.assertIn("stop", self.setup_log.read_text(encoding="utf-8").splitlines())

    def test_clock_step_gets_its_own_context_and_is_set_before_navigation(self) -> None:
        row = manifest_row("R1", "R1", ["800x600"], realSteps=[{"clock": "2026-01-15T10:00:00Z"}])
        completed = self.capture([row], {})
        self.assertEqual(completed.returncode, 1, completed.stderr)
        entries = self.browser_log()
        clock = entries.index({"clock": "2026-01-15T10:00:00Z"})
        self.assertIn("newContext", entries[clock - 1])
        self.assertEqual(entries[clock + 1], {"goto": "http://localhost:8000/fixture.html"})
        self.assertEqual(entries[clock + 2], {"closeContext": True})


class CaptureParsingTests(unittest.TestCase):
    def setUp(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")

    def run_in_temp(self, args: list[str], files: dict[str, object] | None = None) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as cwd_dir:
            cwd = Path(cwd_dir)
            for name, data in (files or {}).items():
                write_json(cwd / name, data)
            return run_capture(["--out", str(cwd / "out"), *args], cwd=cwd, env=base_env())

    def test_manifest_with_real_url_exits_two(self) -> None:
        completed = self.run_in_temp(
            ["--manifest", "manifest.json", "--real-url", FIXTURE_URL, "--real-root", "x"],
            files={"manifest.json": manifest([], ["800x600"])},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(len(completed.stderr.strip().splitlines()), 1)
        self.assertIn("--manifest cannot be combined with --real-url, --real-root", completed.stderr)

    def test_unknown_recipe_step_exits_two_naming_index_and_file(self) -> None:
        completed = self.run_in_temp(
            ["--viewport", "800x600", "--real-url", FIXTURE_URL, "--real-root", "x", "--real-actions", "steps.json"],
            files={"steps.json": [{"hover": "button"}, {"dance": "button"}]},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(
            completed.stderr,
            'usage: actions file steps.json step 1: unknown step "dance" (expected one of click, hover, waitFor, press, fill, wait, route, clock)\n',
        )

    def test_header_without_separator_exits_two(self) -> None:
        completed = self.run_in_temp(
            ["--viewport", "800x600", "--real-url", FIXTURE_URL, "--real-root", "x", "--real-header", "Authorization"],
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(completed.stderr, 'usage: --real-header must be "Name: value", got "Authorization"\n')

    def test_timeout_zero_exits_two(self) -> None:
        completed = self.run_in_temp(
            ["--viewport", "800x600", "--real-url", FIXTURE_URL, "--real-root", "x", "--timeout", "0"],
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(completed.stderr, 'usage: --timeout must be a positive integer number of milliseconds, got "0"\n')

    def test_share_proto_with_different_prototype_exits_two(self) -> None:
        rows = [manifest_row("R1", "R1", ["800x600"]), manifest_row("R2", "R1", ["800x600"], protoRoot="Duplicate")]
        completed = self.run_in_temp(
            ["--manifest", "manifest.json"],
            files={"manifest.json": manifest(rows, ["800x600"])},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(
            completed.stderr,
            'usage: manifest manifest.json row R2: shareProto "R1" names a row with a different prototype route, root or steps\n',
        )

    def test_share_proto_with_different_prototype_steps_exits_two(self) -> None:
        rows = [manifest_row("R1", "R1", ["800x600"]), manifest_row("R2", "R1", ["800x600"], protoSteps=[{"hover": "button"}])]
        completed = self.run_in_temp(
            ["--manifest", "manifest.json"],
            files={"manifest.json": manifest(rows, ["800x600"])},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertIn('shareProto "R1" names a row with a different prototype route, root or steps', completed.stderr)

    def test_manifest_steps_that_are_not_an_array_exit_two(self) -> None:
        rows = [manifest_row("R1", "R1", ["800x600"], protoSteps="steps.json")]
        completed = self.run_in_temp(
            ["--manifest", "manifest.json"],
            files={"manifest.json": manifest(rows, ["800x600"])},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(completed.stderr, 'usage: manifest manifest.json row 0: "protoSteps" must be an array of steps\n')

    def test_manifest_unknown_step_exits_two_naming_row_side_and_index(self) -> None:
        rows = [manifest_row("R1", "R1", ["800x600"], protoSteps=[{"hover": "button"}, {"dance": "button"}])]
        completed = self.run_in_temp(
            ["--manifest", "manifest.json"],
            files={"manifest.json": manifest(rows, ["800x600"])},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(
            completed.stderr,
            'usage: manifest manifest.json row 0 protoSteps step 1: unknown step "dance" (expected one of click, hover, waitFor, press, fill, wait, route, clock)\n',
        )

    def test_malformed_route_and_clock_steps_exit_two(self) -> None:
        rows = [manifest_row("R1", "R1", ["800x600"], realSteps=[{"route": {"url": "**/api", "json": {}, "body": "x"}}])]
        completed = self.run_in_temp(["--manifest", "manifest.json"], files={"manifest.json": manifest(rows, ["800x600"])})
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(
            completed.stderr,
            'usage: manifest manifest.json row 0 realSteps step 0: "route" expects {url, status?, json | body} with a URL pattern, an HTTP status, and either a JSON value or a text body\n',
        )
        completed = self.run_in_temp(
            ["--viewport", "800x600", "--real-url", FIXTURE_URL, "--real-root", "x", "--real-actions", "steps.json"],
            files={"steps.json": [{"clock": "soon"}]},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertEqual(completed.stderr, 'usage: actions file steps.json step 0: "clock" expects an ISO 8601 date-time string or epoch milliseconds\n')

    def test_prototype_actions_without_prototype_url_exits_two(self) -> None:
        completed = self.run_in_temp(
            ["--viewport", "800x600", "--real-url", FIXTURE_URL, "--real-root", "x", "--prototype-actions", "steps.json"],
            files={"steps.json": []},
        )
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertIn("--prototype-actions requires --prototype-url", completed.stderr)


class CaptureBrowserTests(unittest.TestCase):
    def setUp(self) -> None:
        if node_path() is None:
            self.skipTest("node is not on PATH")
        node_path_env = os.environ.get("NODE_PATH")
        if not node_path_env:
            self.skipTest("NODE_PATH is not set; playwright cannot resolve for a real capture")
        self.env = base_env()
        self.env["NODE_PATH"] = node_path_env

    def capture(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        completed = run_capture(args, cwd=support.REPO_ROOT, env=self.env)
        if completed.returncode == 2 and "playwright is not installed" in completed.stderr:
            self.skipTest("playwright does not resolve through this NODE_PATH")
        return completed

    def test_manifest_shares_prototype_and_captures_real_per_row(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            manifest_path = write_json(
                Path(work) / "manifest.json",
                manifest([manifest_row("R1", "R1", ["800x600"]), manifest_row("R2", "R1", ["800x600"])], ["800x600"]),
            )
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out)])
            self.assertEqual(completed.returncode, 0, completed.stderr)

            proto_r1 = out / "R1" / "prototype-800x600.json"
            proto_r2 = out / "R2" / "prototype-800x600.json"
            self.assertTrue(proto_r1.exists() and proto_r2.exists(), completed.stdout)
            self.assertEqual(proto_r1.read_bytes(), proto_r2.read_bytes())
            self.assertTrue((out / "R1" / "real-800x600.json").exists())
            self.assertTrue((out / "R2" / "real-800x600.json").exists())

            proto_lines = summary_lines(completed.stdout, "prototype")
            self.assertEqual(len(proto_lines), 2, completed.stdout)
            self.assertRegex(proto_lines[0], rf"^prototype 800x600 {ROOT_LINE} -> {re.escape(str(proto_r1))}$")
            self.assertRegex(proto_lines[1], rf"^prototype 800x600 {ROOT_LINE} \(shared from R1\) -> {re.escape(str(proto_r2))}$")

            real_lines = summary_lines(completed.stdout, "real")
            self.assertEqual(len(real_lines), 2, completed.stdout)
            for row_id, line in zip(["R1", "R2"], real_lines):
                self.assertRegex(line, rf"^real 800x600 {ROOT_LINE} -> {re.escape(str(out / row_id / 'real-800x600.json'))}$")

    def test_manifest_base_url_without_trailing_slash_is_treated_as_a_directory(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            manifest_path = write_json(
                Path(work) / "manifest.json",
                manifest([manifest_row("R1", "R1", ["800x600"])], ["800x600"], base_url=FIXTURE_DIR_URL.rstrip("/")),
            )
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out)])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue((out / "R1" / "prototype-800x600.json").exists(), completed.stdout)
            self.assertTrue((out / "R1" / "real-800x600.json").exists(), completed.stdout)
            self.assertEqual(support.read_json(out / "R1" / "real-800x600.json")["url"], FIXTURE_URL)

    def test_manifest_captures_source_prototype_on_demand_for_earlier_rows(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            manifest_path = write_json(
                Path(work) / "manifest.json",
                manifest([manifest_row("R1", "R2", ["800x600"]), manifest_row("R2", "R2", ["800x600"])], ["800x600"]),
            )
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out)])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            proto_lines = summary_lines(completed.stdout, "prototype")
            self.assertEqual(len(proto_lines), 2, completed.stdout)
            self.assertTrue(proto_lines[0].endswith(f" -> {out / 'R2' / 'prototype-800x600.json'}"), proto_lines[0])
            self.assertNotIn("(shared", proto_lines[0])
            self.assertTrue(proto_lines[1].endswith(f" (shared from R2) -> {out / 'R1' / 'prototype-800x600.json'}"), proto_lines[1])

    def test_only_viewports_filters_files_and_skips_rows_left_empty(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            manifest_path = write_json(
                Path(work) / "manifest.json",
                manifest(
                    [manifest_row("R1", "R1", ["800x600", "400x700"]), manifest_row("R3", "R3", ["400x700"])],
                    ["800x600", "400x700"],
                ),
            )
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out), "--only-viewports", "800x600"])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            written = sorted(str(path.relative_to(out)) for path in out.rglob("*.json"))
            self.assertEqual(written, ["R1/prototype-800x600.json", "R1/real-800x600.json"])
            self.assertEqual(completed.stderr.strip(), "skip R3: no viewports")

    def test_recipe_with_hover_and_wait_runs_against_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            recipe = write_json(Path(work) / "hover.json", [{"hover": "button"}, {"wait": 50}])
            completed = self.capture(
                [
                    "--real-url", FIXTURE_URL,
                    "--real-root", "OrderSummary",
                    "--real-actions", str(recipe),
                    "--real-header", "X-Parity: 1",
                    "--viewport", "800x600",
                    "--out", str(out),
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stderr, "")
            self.assertTrue((out / "real-800x600.json").exists())
            self.assertRegex(completed.stdout, rf"^real 800x600 {ROOT_LINE.replace('children=9 ', 'children=9 steps=2 ')} -> ")

    def test_failing_recipe_step_prints_step_line_and_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            recipe = write_json(Path(work) / "bad.json", [{"wait": 1}, {"click": "#no-such-element"}])
            completed = self.capture(
                [
                    "--real-url", FIXTURE_URL,
                    "--real-root", "OrderSummary",
                    "--real-actions", str(recipe),
                    "--timeout", "500",
                    "--viewport", "800x600",
                    "--out", str(out),
                ],
            )
            self.assertEqual(completed.returncode, 1, completed.stderr)
            self.assertEqual(len(completed.stderr.strip().splitlines()), 1, completed.stderr)
            self.assertTrue(completed.stderr.startswith("real 800x600 step 1 click: "), completed.stderr)
            self.assertFalse((out / "real-800x600.json").exists())

    def test_root_that_appears_late_is_captured_without_steps(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            completed = self.capture(
                [
                    "--real-url", (FIXTURE.parent / "delayed-root.html").as_uri(),
                    "--real-root", '[data-parity-root="Delayed"]',
                    "--viewport", "800x600",
                    "--out", work,
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn('root=section region "Delayed"', completed.stdout)
            self.assertNotIn("steps=", completed.stdout)

    def test_root_created_by_a_step_is_captured_per_side(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            recipe = write_json(Path(work) / "open.json", [{"click": "button"}])
            completed = self.capture(
                [
                    "--real-url", ROOT_AFTER_CLICK.as_uri(),
                    "--real-root", '[data-parity-root="Created"]',
                    "--real-actions", str(recipe),
                    "--timeout", "2000",
                    "--viewport", "800x600",
                    "--out", work,
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertRegex(completed.stdout, r'^real 800x600 \d+ nodes children=\d+ steps=1 root=section region "Created"')

    def test_manifest_root_created_by_a_step_is_captured(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            row = manifest_row(
                "R1", "R1", ["800x600"],
                realRoute=ROOT_AFTER_CLICK.name,
                realRoot='[data-parity-root="Created"]',
                realSteps=[{"click": "button"}],
            )
            manifest_path = write_json(Path(work) / "manifest.json", manifest([row], ["800x600"]))
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out), "--timeout", "2000"])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertRegex(completed.stdout, r'real 800x600 \d+ nodes children=\d+ steps=1 root=section region "Created"')
            self.assertTrue((out / "R1" / "real-800x600.json").exists())

    def test_root_that_never_appears_reports_selector_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            completed = self.capture(
                [
                    "--real-url", FIXTURE_URL,
                    "--real-root", "#never-there",
                    "--timeout", "500",
                    "--viewport", "800x600",
                    "--out", work,
                ],
            )
            self.assertEqual(completed.returncode, 1, completed.stderr)
            self.assertEqual(completed.stderr, 'real 800x600: root "#never-there" did not appear within 500 ms\n')

    def test_manifest_rows_run_inline_steps_and_print_steps_count(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            row = manifest_row("R1", "R1", ["800x600"], protoSteps=[{"hover": "button"}, {"press": "Tab"}], realSteps=[{"hover": "button"}])
            manifest_path = write_json(Path(work) / "manifest.json", manifest([row], ["800x600"]))
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out)])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertRegex(completed.stdout, r"prototype 800x600 \d+ nodes children=\d+ steps=2 root=")
            self.assertRegex(completed.stdout, r"real 800x600 \d+ nodes children=\d+ steps=1 root=")

    def test_prototype_without_fibers_reports_after_readiness_wait(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            row = manifest_row("R1", "R1", ["800x600"], protoComponent="OrderSummary")
            manifest_path = write_json(Path(work) / "manifest.json", manifest([row], ["800x600"]))
            started = time.monotonic()
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out), "--timeout", "2000"])
            elapsed = time.monotonic() - started
            self.assertEqual(completed.returncode, 1)
            self.assertIn('no roots found for component "OrderSummary" within 2000 ms (row R1)', completed.stderr)
            self.assertGreaterEqual(elapsed, 0.8 * 2.0)

    def test_component_whose_fibers_attach_late_is_captured(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            completed = self.capture(
                [
                    "--prototype-url", (FIXTURE.parent / "delayed-fibers.html").as_uri(),
                    "--prototype-component", "OrderSummary",
                    "--viewport", "800x600",
                    "--out", work,
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn('root=section region "Order summary"', completed.stdout)

    def test_root_that_is_not_a_timeout_reports_the_real_cause(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            completed = self.capture(
                [
                    "--real-url", FIXTURE_URL,
                    "--real-root", "Order\nSummary",
                    "--timeout", "2000",
                    "--viewport", "800x600",
                    "--out", work,
                ],
            )
            self.assertEqual(completed.returncode, 1, completed.stderr)
            self.assertTrue(completed.stderr.startswith("real 800x600: "), completed.stderr)
            self.assertNotIn("did not appear within", completed.stderr)
            self.assertNotIn('root "Order', completed.stderr)

    def test_manifest_step_that_fails_names_step_and_row(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            row = manifest_row("R1", "R1", ["800x600"], realSteps=[{"click": "#no-such-element"}])
            manifest_path = write_json(Path(work) / "manifest.json", manifest([row], ["800x600"]))
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out), "--timeout", "500"])
            self.assertEqual(completed.returncode, 1, completed.stderr)
            self.assertIn("real 800x600 step 0 click: ", completed.stderr)
            self.assertTrue(completed.stderr.rstrip().endswith(" (row R1)"), completed.stderr)
            self.assertFalse((out / "R1" / "real-800x600.json").exists())


    def test_root_that_keeps_moving_until_readiness_ends_is_captured_at_rest(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            completed = self.capture(
                [
                    "--real-url", (FIXTURE.parent / "settling.html").as_uri(),
                    "--real-root", '[data-parity-root="Dialog"]',
                    "--viewport", "800x600",
                    "--out", work,
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            panel = support.read_json(Path(work) / "real-800x600.json")["root"]["children"][0]
            self.assertEqual(panel["style"].get("transform", "none"), "none")

    def test_root_that_never_stops_moving_names_the_moving_node(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            completed = self.capture(
                [
                    "--real-url", (FIXTURE.parent / "restless.html").as_uri(),
                    "--real-root", '[data-parity-root="Dialog"]',
                    "--timeout", "1500",
                    "--viewport", "800x600",
                    "--out", work,
                ],
            )
            self.assertEqual(completed.returncode, 1, completed.stderr)
            self.assertEqual(completed.stderr, 'real 800x600: layout did not settle within 1500 ms: "section > div:nth-of-type(1)" still moves\n')

    def test_route_and_clock_steps_answer_requests_and_fix_the_time(self) -> None:
        handler = functools.partial(QuietFixtureHandler, directory=str(FIXTURE.parent))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}/"
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            steps = [{"clock": "2026-01-15T10:00:00Z"}, {"route": {"url": "**/api/status", "status": 503, "json": {"message": "down"}}}]
            row = manifest_row("R1", "R1", ["800x600"], realRoute="mocked-status.html", realRoot="Status", realSteps=steps)
            manifest_path = write_json(Path(work) / "manifest.json", manifest([row], ["800x600"], base_url=base))
            completed = self.capture(["--manifest", str(manifest_path), "--out", str(out)])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertRegex(completed.stdout, r"real 800x600 \d+ nodes children=2 steps=2 root=section region \"Status\"")
            texts = [child["ownText"] for child in support.read_json(out / "R1" / "real-800x600.json")["root"]["children"]]
            self.assertEqual(texts, ["2026-01-15T10:00:00.000Z", "503 down"])


if __name__ == "__main__":
    unittest.main()

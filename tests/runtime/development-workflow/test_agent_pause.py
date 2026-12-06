"""Contract tests for the agent pause helper."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = (
    REPO_ROOT
    / "skills"
    / "workflows"
    / "development-workflow"
    / "scripts"
    / "agent_pause.py"
)
NOW = "2026-01-10T12:00:00+00:00"
MINUTES_AGO = {
    1: "2026-01-10T11:59:00+00:00",
    10: "2026-01-10T11:50:00+00:00",
    3000: "2026-01-08T10:00:00+00:00",
}


class AgentPauseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def run_cli(self, *args):
        env = {**os.environ, "AGENT_PAUSE_NOW": NOW}
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def write_records(self, **records):
        (self.folder / "agents.json").write_text(
            json.dumps(
                {
                    key: {"agent_id": f"id-{key}", "replied_at": MINUTES_AGO[minutes]}
                    for key, minutes in records.items()
                }
            ),
            encoding="utf-8",
        )

    def next_line(self, *args):
        result = self.run_cli("next", str(self.folder), *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("\n"), 1)
        return result.stdout.strip()

    def test_new_without_file(self):
        self.assertEqual(self.next_line("reviewer"), "new")

    def test_continue_within_limit(self):
        self.write_records(reviewer=1)
        self.assertEqual(self.next_line("reviewer"), "continue id-reviewer")

    def test_new_past_limit(self):
        self.write_records(reviewer=10)
        self.assertEqual(self.next_line("reviewer"), "new")

    def test_writer_always_continues(self):
        self.write_records(**{"spec-plan-writer": 3000})
        self.assertEqual(
            self.next_line("spec-plan-writer"), "continue id-spec-plan-writer"
        )

    def test_override_flag(self):
        self.write_records(reviewer=10)
        self.assertEqual(
            self.next_line("reviewer", "--max-idle-minutes", "30"),
            "continue id-reviewer",
        )
        self.write_records(reviewer=1)
        self.assertEqual(
            self.next_line("reviewer", "--max-idle-minutes", "0.5"), "new"
        )

    def test_unit_key(self):
        result = self.run_cli(
            "replied", str(self.folder), "implementer-mid", "abc", "--unit", "u2"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        records = json.loads((self.folder / "agents.json").read_text())
        self.assertEqual(records["implementer-mid:u2"]["agent_id"], "abc")
        self.assertEqual(records["implementer-mid:u2"]["replied_at"], NOW)
        self.assertEqual(
            self.next_line("implementer-mid", "--unit", "u2"), "continue abc"
        )
        self.assertEqual(self.next_line("implementer-mid", "--unit", "u3"), "new")
        self.assertEqual(self.next_line("implementer-mid"), "new")

    def test_replied_keeps_other_records_and_leaves_no_temp_files(self):
        self.run_cli("replied", str(self.folder), "a", "1")
        self.run_cli("replied", str(self.folder), "b", "2")
        records = json.loads((self.folder / "agents.json").read_text())
        self.assertEqual(set(records), {"a", "b"})
        self.assertEqual([p.name for p in self.folder.iterdir()], ["agents.json"])

    def test_malformed_file(self):
        (self.folder / "agents.json").write_text("{not json", encoding="utf-8")
        for args in (
            ("next", str(self.folder), "reviewer"),
            ("replied", str(self.folder), "reviewer", "x"),
        ):
            result = self.run_cli(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertEqual(len(result.stderr.strip().splitlines()), 1)

    def test_missing_folder_and_usage_errors(self):
        missing = str(self.folder / "nope")
        for args in (("next", missing, "reviewer"), ("next",), ("bogus",)):
            result = self.run_cli(*args)
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()

"""Contract tests for the script that digests a subagent's transcript for a handoff."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "skills" / "workflows" / "development-workflow" / "scripts" / "agent_transcript_digest.py"


def assistant(*content):
    return {"type": "assistant", "message": {"content": list(content)}}


def user(content):
    return {"type": "user", "message": {"content": content}}


def text(value):
    return {"type": "text", "text": value}


def call(name, **tool_input):
    return {"type": "tool_use", "id": "t1", "name": name, "input": tool_input}


def max_chars() -> int:
    spec = importlib.util.spec_from_file_location("agent_transcript_digest", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    writes_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = writes_bytecode
    return module.MAX_CHARS


class AgentTranscriptDigestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "digest.md"

    def write_transcript(self, entries, path=None):
        path = path or self.root / "agent.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [entry if isinstance(entry, str) else json.dumps(entry) for entry in entries]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def run_script(self, *args, config_dir=None):
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(config_dir or self.root / "config")}
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args, "--out", str(self.out)],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def digest(self, entries):
        result = self.run_script("--transcript", str(self.write_transcript(entries)))
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.out.read_text(encoding="utf-8")

    def section(self, digest, heading):
        return digest.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]

    def test_digest_lists_text_tool_calls_and_edited_files(self):
        digest = self.digest(
            [
                user("Review the diff"),
                assistant(text("The guard reads the tail"), call("Bash", command="git status")),
                assistant(call("Edit", file_path="/repo/a.py"), call("Write", file_path="/repo/b.md")),
                assistant(call("NotebookEdit", notebook_path="/repo/c.ipynb"), call("Edit", file_path="/repo/a.py")),
            ]
        )
        steps = self.section(digest, "What it did")
        self.assertIn("- said: The guard reads the tail", steps)
        self.assertIn("- ran: Bash git status", steps)
        files = self.section(digest, "Files written or edited").strip().splitlines()
        self.assertEqual(files, ["- /repo/a.py", "- /repo/b.md", "- /repo/c.ipynb"])

    def test_no_edited_files_reads_none(self):
        digest = self.digest([user("Look"), assistant(text("Looked"))])
        self.assertEqual(self.section(digest, "Files written or edited").strip(), "none")

    def test_task_is_the_first_user_message(self):
        digest = self.digest([user([text("Audit the settings page")]), assistant(text("ok")), user("And the header")])
        self.assertEqual(self.section(digest, "Task").strip(), "Audit the settings page")

    def test_string_content_and_malformed_lines_do_not_crash(self):
        digest = self.digest(["not json", "[]", user("Check the hook"), {"type": "assistant", "message": None}])
        self.assertIn("Check the hook", digest)

    def test_long_transcripts_are_capped(self):
        steps = [assistant(call("Bash", command=f"echo step-{number}")) for number in range(5000)]
        digest = self.digest([user("Run them"), *steps, assistant(text("the final answer"))])
        self.assertLessEqual(len(digest), max_chars())
        self.assertIn("earlier steps omitted", digest)
        self.assertNotIn("echo step-0\n", digest)
        self.assertIn("the final answer", self.section(digest, "Last entries"))

    def test_many_files_and_large_last_entries_stay_under_the_cap(self):
        edits = [assistant(call("Write", file_path=f"/repo/{'d' * 150}/{number}.py")) for number in range(2000)]
        large = assistant(*[text("x" * 5000) for _ in range(40)])
        digest = self.digest([user("T" * 9000), *edits, *[large] * 6, assistant(text("the final state"))])
        self.assertLessEqual(len(digest), max_chars())
        self.assertIn("more)", self.section(digest, "Files written or edited"))
        self.assertIn("the final state", self.section(digest, "Last entries"))

    def test_agent_id_is_found_under_the_config_dir(self):
        config = self.root / "config"
        self.write_transcript([user("Find me"), assistant(text("found"))], config / "projects" / "p" / "s" / "subagents" / "agent-abc.jsonl")
        result = self.run_script("--agent-id", "abc", config_dir=config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Find me", self.out.read_text(encoding="utf-8"))

    def test_unknown_agent_id_exits_1_and_writes_nothing(self):
        empty = self.root / "empty"
        empty.mkdir()
        result = self.run_script("--agent-id", "abc", config_dir=empty)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.strip())
        self.assertFalse(self.out.exists())

    def test_missing_transcript_path_exits_1_and_writes_nothing(self):
        result = self.run_script("--transcript", str(self.root / "absent.jsonl"))
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.strip())
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()

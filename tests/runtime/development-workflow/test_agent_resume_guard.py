"""Contract tests for the hook that refuses to continue an agent past its cache lifetime."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from datetime import datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
HOOK = REPO_ROOT / "hooks" / "agent_resume_guard.py"
NOW = datetime.fromisoformat("2026-01-10T12:00:00+00:00")
SESSION = "session-1"


def assistant(*content, stop_reason="end_turn", **extra):
    return {"type": "assistant", "message": {"content": list(content), "stop_reason": stop_reason}, **extra}


def user(content):
    return {"type": "user", "message": {"content": content}}


def tool_use(name):
    return {"type": "tool_use", "id": "t1", "name": name, "input": {}}


TEXT = {"type": "text", "text": "done"}
THINKING = {"type": "thinking", "thinking": "hm"}
TOOL_RESULT = {"type": "tool_result", "tool_use_id": "t1", "content": "ok"}
STOP_HOOK = {"type": "attachment", "attachment": {"type": "hook_success", "hookEvent": "SubagentStop"}}
ENDINGS = {
    "reply": [assistant(TEXT)],
    "handback": [assistant(tool_use("SubagentHandback")), user([TOOL_RESULT]), STOP_HOOK],
    "unanswered": [user([{"type": "text", "text": "[Request interrupted by user for tool use]"}])],
    "api_error": [assistant({"type": "text", "text": "API Error"}, isApiErrorMessage=True)],
    "tool_result": [assistant(tool_use("Bash")), user([TOOL_RESULT])],
    "tool_call": [assistant(tool_use("Bash"))],
    "thinking_only": [assistant(THINKING)],
    "text_without_stop_reason": [assistant(TEXT, stop_reason=None)],
    "null_message": [{"type": "assistant", "message": None}],
    "failed_handback": [assistant(tool_use("SubagentHandback")), user([{**TOOL_RESULT, "is_error": True}])],
    "cut_off_after_a_handback": [
        assistant(tool_use("SubagentHandback")),
        user([TOOL_RESULT]),
        user("continue"),
        assistant(tool_use("Bash")),
        user([TOOL_RESULT]),
    ],
    "string_message": [user("continue")],
    "no_messages": [{"type": "attachment", "attachment": {}}],
}
CUT_OFF_ENDINGS = [
    "unanswered", "api_error", "tool_result", "tool_call", "string_message",
    "thinking_only", "text_without_stop_reason", "null_message", "failed_handback", "cut_off_after_a_handback",
]


def load_hook():
    spec = importlib.util.spec_from_file_location("agent_resume_guard", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AgentResumeGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name) / "proj"

    def run_hook(self, stdin):
        env = {**os.environ, "AGENT_RESUME_GUARD_NOW": NOW.isoformat()}
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=stdin,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def payload(self, target="agent1", tool_name="SendMessage"):
        return {
            "tool_name": tool_name,
            "session_id": SESSION,
            "transcript_path": str(self.project / f"{SESSION}.jsonl"),
            "tool_input": {"to": target},
        }

    def make_agent(self, idle, agent_type="plan-reviewer", target="agent1", ending="reply", prefix=b""):
        folder = self.project / SESSION / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        transcript = folder / f"agent-{target}.jsonl"
        lines = "".join(json.dumps(entry) + "\n" for entry in ENDINGS[ending])
        transcript.write_bytes(prefix + lines.encode("utf-8"))
        modified = (NOW - idle).timestamp()
        os.utime(transcript, (modified, modified))
        if agent_type is not None:
            (folder / f"agent-{target}.meta.json").write_text(
                json.dumps({"agentType": agent_type}), encoding="utf-8"
            )

    def run_payload(self, payload):
        return self.run_hook(json.dumps(payload))

    def assert_denied(self, output):
        decision = json.loads(output)["hookSpecificOutput"]
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("agent1", decision["permissionDecisionReason"])
        return decision["permissionDecisionReason"]

    def test_recent_agent_is_allowed(self):
        self.make_agent(timedelta(minutes=2))
        self.assertEqual(self.run_payload(self.payload()), "")

    def test_stale_agent_is_refused(self):
        self.make_agent(timedelta(minutes=6))
        reason = self.assert_denied(self.run_payload(self.payload()))
        self.assertIn("6 minutes", reason)

    def test_stale_agent_that_handed_back_is_refused(self):
        self.make_agent(timedelta(minutes=6), ending="handback")
        self.assert_denied(self.run_payload(self.payload()))

    def test_cut_off_agents_are_allowed(self):
        for ending in CUT_OFF_ENDINGS:
            with self.subTest(ending=ending):
                self.make_agent(timedelta(minutes=6), ending=ending)
                self.assertEqual(self.run_payload(self.payload()), "")

    def test_transcript_without_messages_is_allowed(self):
        self.make_agent(timedelta(minutes=6), ending="no_messages")
        self.assertEqual(self.run_payload(self.payload()), "")

    def test_partial_first_line_in_the_tail_is_skipped(self):
        partial = b"x" * (load_hook().TAIL_BYTES + 10) + b"\n"
        self.make_agent(timedelta(minutes=6), prefix=partial)
        self.assert_denied(self.run_payload(self.payload()))

    def test_a_tail_that_starts_inside_a_line_drops_that_line(self):
        module = load_hook()
        handed_back = json.dumps(assistant(tool_use("SubagentHandback"))) + "\n"
        result = json.dumps(user([TOOL_RESULT])) + "\n"
        padding = module.TAIL_BYTES - len(handed_back) - len(result)
        folder = self.project / SESSION / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        transcript = folder / "agent-agent1.jsonl"
        transcript.write_text("x" * 10 + handed_back + " " * padding + result, encoding="utf-8")
        modified = (NOW - timedelta(minutes=6)).timestamp()
        os.utime(transcript, (modified, modified))
        self.assertEqual(self.run_payload(self.payload()), "")

    def test_reason_says_what_a_replacement_is_given(self):
        self.make_agent(timedelta(minutes=6))
        reason = self.assert_denied(self.run_payload(self.payload()))
        self.assertIn("6 minutes", reason)
        for words in ("handoff", "report or notes file", "new report path", "uncommitted changes"):
            self.assertIn(words, reason)

    def test_margin_applies(self):
        self.make_agent(timedelta(minutes=4, seconds=45))
        self.assert_denied(self.run_payload(self.payload()))

    def test_agent_inside_the_margin_is_allowed(self):
        self.make_agent(timedelta(minutes=4, seconds=15))
        self.assertEqual(self.run_payload(self.payload()), "")

    def test_writer_within_the_hour_is_allowed(self):
        self.make_agent(timedelta(minutes=30), "spec-plan-writer")
        self.assertEqual(self.run_payload(self.payload()), "")

    def test_writer_near_the_end_of_the_hour_is_allowed(self):
        self.make_agent(timedelta(minutes=59), "spec-plan-writer")
        self.assertEqual(self.run_payload(self.payload()), "")

    def test_writer_past_the_hour_is_refused(self):
        self.make_agent(timedelta(minutes=61), "spec-plan-writer")
        self.assert_denied(self.run_payload(self.payload()))

    def test_unknown_type_uses_five_minutes(self):
        self.make_agent(timedelta(minutes=6), None)
        self.assert_denied(self.run_payload(self.payload()))

    def test_missing_transcript_is_allowed(self):
        self.assertEqual(self.run_payload(self.payload("some-agent-name")), "")

    def test_other_tools_are_ignored(self):
        self.make_agent(timedelta(minutes=6))
        self.assertEqual(self.run_payload(self.payload(tool_name="Bash")), "")

    def test_malformed_input_is_allowed(self):
        self.assertEqual(self.run_hook("not json"), "")

    def test_missing_fields_are_allowed(self):
        self.assertEqual(self.run_payload({"tool_name": "SendMessage"}), "")

    def test_input_of_the_wrong_shape_is_allowed(self):
        self.make_agent(timedelta(minutes=6))
        self.assertEqual(self.run_payload([self.payload()]), "")
        self.assertEqual(self.run_payload({**self.payload(), "tool_input": None}), "")

    def test_unreadable_meta_uses_five_minutes(self):
        meta_file = self.project / SESSION / "subagents" / "agent-agent1.meta.json"
        for meta in ("not json", "[]"):
            with self.subTest(meta=meta):
                self.make_agent(timedelta(minutes=6), None)
                meta_file.write_text(meta, encoding="utf-8")
                self.assert_denied(self.run_payload(self.payload()))

    def test_long_lived_agents_match_the_manifest(self):
        module = load_hook()
        manifest = tomllib.loads((REPO_ROOT / "agents" / "manifest.toml").read_text())
        long_lived = {
            agent["id"]
            for agent in manifest["agent"]
            if agent.get("claude", {}).get("experimental", {}).get("cacheTtl") == "1h"
        }
        self.assertEqual(module.LONG_LIVED_AGENTS, long_lived)


if __name__ == "__main__":
    unittest.main()

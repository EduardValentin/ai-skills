#!/usr/bin/env python3
"""PreToolUse hook that refuses to continue a subagent whose prompt cache has expired."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_LIFETIME = timedelta(minutes=5)
LONG_LIFETIME = timedelta(hours=1)
LONG_LIVED_AGENTS = frozenset({"spec-plan-writer", "spec-plan-reviser"})
MARGIN = timedelta(seconds=30)


def now() -> datetime:
    override = os.environ.get("AGENT_RESUME_GUARD_NOW")
    if override:
        return datetime.fromisoformat(override)
    return datetime.now(timezone.utc)


def lifetime(agent_type: str | None) -> timedelta:
    return LONG_LIFETIME if agent_type in LONG_LIVED_AGENTS else DEFAULT_LIFETIME


def target_files(payload: dict) -> tuple[Path, Path] | None:
    target = payload.get("tool_input", {}).get("to")
    session_id = payload.get("session_id")
    transcript_path = payload.get("transcript_path")
    if not (target and session_id and transcript_path):
        return None
    folder = Path(transcript_path).parent / session_id / "subagents"
    return folder / f"agent-{target}.jsonl", folder / f"agent-{target}.meta.json"


def read_agent_type(meta: Path) -> str | None:
    try:
        return json.loads(meta.read_text(encoding="utf-8")).get("agentType")
    except (OSError, ValueError, AttributeError):
        return None


def decide(payload: dict, at: datetime) -> dict | None:
    if payload.get("tool_name") != "SendMessage":
        return None
    files = target_files(payload)
    if files is None or not files[0].is_file():
        return None
    transcript, meta = files
    modified = datetime.fromtimestamp(transcript.stat().st_mtime, timezone.utc)
    idle = at - modified
    if idle <= lifetime(read_agent_type(meta)) - MARGIN:
        return None
    target = payload["tool_input"]["to"]
    minutes = int(idle.total_seconds() // 60)
    reason = (
        f"Agent {target} has been idle for {minutes} minutes, past its prompt cache "
        "lifetime. Dispatch a new agent of the same type with the earlier report "
        "instead of continuing this one."
    )
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def main() -> int:
    try:
        refusal = decide(json.load(sys.stdin), now())
        if refusal:
            print(json.dumps(refusal))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

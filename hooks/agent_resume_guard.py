#!/usr/bin/env python3
"""PreToolUse hook that refuses to continue a subagent that finished its turn and outlived its prompt cache."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_LIFETIME = timedelta(minutes=5)
LONG_LIFETIME = timedelta(hours=1)
LONG_LIVED_AGENTS = frozenset({"spec-plan-writer"})
MARGIN = timedelta(seconds=30)
TAIL_BYTES = 262144
HAND_BACK_TOOL = "SubagentHandback"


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


def tail_entries(transcript: Path) -> list[dict]:
    with transcript.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - TAIL_BYTES))
        pieces = handle.read().split(b"\n")
    if size > TAIL_BYTES:
        pieces = pieces[1:]
    entries = []
    for piece in pieces:
        try:
            entry = json.loads(piece.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("type") in ("user", "assistant"):
            entries.append(entry)
    return entries


def blocks(entry: dict, kind: str) -> list[dict]:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict) and block.get("type") == kind]


def finished_turn(transcript: Path) -> bool | None:
    try:
        entries = tail_entries(transcript)
    except OSError:
        return None
    if not entries:
        return None
    last = entries[-1]
    if last["type"] == "assistant":
        return replied(last)
    results = blocks(last, "tool_result")
    if not results or any(result.get("is_error") for result in results):
        return False
    calls = next((blocks(entry, "tool_use") for entry in reversed(entries[:-1]) if entry["type"] == "assistant"), [])
    return any(call.get("name") == HAND_BACK_TOOL for call in calls)


def replied(entry: dict) -> bool:
    if entry.get("isApiErrorMessage") or blocks(entry, "tool_use") or not blocks(entry, "text"):
        return False
    return entry["message"].get("stop_reason") is not None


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
    if finished_turn(transcript) is not True:
        return None
    target = payload["tool_input"]["to"]
    minutes = int(idle.total_seconds() // 60)
    reason = (
        f"Agent {target} finished its turn {minutes} minutes ago, past its prompt cache "
        "lifetime. Dispatch a new agent of the same type instead, as a continuation of that "
        "work: give it the stage's inputs, what this message carried, the earlier agent's "
        "report or notes file to read the handoff from first, and a new report path, and "
        "tell it to look for uncommitted changes the earlier agent left."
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

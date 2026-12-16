#!/usr/bin/env python3
"""Digest a subagent's transcript into the facts a handoff is written from."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterable
from pathlib import Path

MAX_CHARS = 60000
TASK_CHARS = 4000
SAID_CHARS = 600
TARGET_CHARS = 200
LAST_ENTRIES = 6
LAST_BLOCK_CHARS = 2000
LAST_BLOCKS = 6
FILE_LIMIT = 200
CUT_NOTE = "\n[digest cut at its size limit]\n"
EDIT_TARGETS = {"Write": "file_path", "Edit": "file_path", "NotebookEdit": "notebook_path"}
TARGET_KEYS = ("file_path", "notebook_path", "command", "pattern", "url", "description")


def find_transcript(agent_id: str, config_dir: Path) -> Path | None:
    matches = config_dir.glob(f"projects/*/*/subagents/agent-{agent_id}.jsonl")
    return max(matches, key=lambda path: path.stat().st_mtime, default=None)


def messages(lines: Iterable[str]) -> list[dict]:
    entries = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("type") in ("user", "assistant"):
            entries.append(entry)
    return entries


def blocks(entry: dict) -> list[dict]:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if not isinstance(content, list):
        return []
    return [block for block in content if isinstance(block, dict)]


def clip(value: object, limit: int) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + " [cut]"


def tool_input(block: dict) -> dict:
    value = block.get("input")
    return value if isinstance(value, dict) else {}


def target(block: dict) -> str:
    values = tool_input(block)
    found = next((values[key] for key in TARGET_KEYS if values.get(key)), "")
    return clip(found, TARGET_CHARS).replace("\n", " ")


def task(entries: list[dict]) -> str:
    first = next((entry for entry in entries if entry["type"] == "user"), None)
    texts = [block.get("text", "") for block in blocks(first) if block.get("type") == "text"] if first else []
    return clip("\n".join(texts), TASK_CHARS) or "none"


def edited_files(entries: list[dict]) -> list[str]:
    files: dict[str, None] = {}
    for entry in entries:
        for block in blocks(entry):
            key = EDIT_TARGETS.get(block.get("name")) if block.get("type") == "tool_use" else None
            path = tool_input(block).get(key) if key else None
            if isinstance(path, str) and path:
                files.setdefault(path)
    return list(files)


def steps(entries: list[dict]) -> list[str]:
    lines = []
    for entry in entries:
        if entry["type"] != "assistant":
            continue
        for block in blocks(entry):
            if block.get("type") == "text" and str(block.get("text", "")).strip():
                lines.append("- said: " + clip(block["text"], SAID_CHARS).replace("\n", " "))
            elif block.get("type") == "tool_use":
                lines.append(f"- ran: {block.get('name')} {target(block)}".rstrip())
    return lines


def last_entries(entries: list[dict]) -> list[str]:
    lines = []
    for entry in entries[-LAST_ENTRIES:]:
        lines.append(f"### {entry['type']}")
        for block in blocks(entry)[-LAST_BLOCKS:]:
            kind = block.get("type")
            if kind == "text":
                lines.append(clip(block.get("text", ""), LAST_BLOCK_CHARS))
            elif kind == "tool_use":
                lines.append(f"called {block.get('name')}: " + clip(tool_input(block), LAST_BLOCK_CHARS))
            elif kind == "tool_result":
                lines.append("tool result: " + clip(block.get("content", ""), LAST_BLOCK_CHARS))
    return lines


def render(entries: list[dict], step_lines: list[str]) -> str:
    paths = edited_files(entries)
    files = [f"- {clip(path, TARGET_CHARS)}" for path in paths[:FILE_LIMIT]] or ["none"]
    if len(paths) > FILE_LIMIT:
        files.append(f"- ({len(paths) - FILE_LIMIT} more)")
    sections = [
        ["# Transcript digest"],
        ["## Task", task(entries)],
        ["## Files written or edited", *files],
        ["## What it did", *(step_lines or ["none"])],
        ["## Last entries", *last_entries(entries)],
    ]
    return "\n\n".join("\n".join(section) for section in sections) + "\n"


def build_digest(lines: Iterable[str]) -> str:
    entries = messages(lines)
    step_lines = steps(entries)
    digest = render(entries, step_lines)
    if len(digest) <= MAX_CHARS:
        return digest
    fixed = len(render(entries, []))
    kept: list[str] = []
    budget = MAX_CHARS - fixed - 80
    for line in reversed(step_lines):
        budget -= len(line) + 1
        if budget < 0:
            break
        kept.append(line)
    omitted = len(step_lines) - len(kept)
    digest = render(entries, [f"- ({omitted} earlier steps omitted)", *reversed(kept)])
    if len(digest) > MAX_CHARS:
        digest = digest[: MAX_CHARS - len(CUT_NOTE)] + CUT_NOTE
    return digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--agent-id")
    source.add_argument("--transcript", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    transcript = args.transcript
    if args.agent_id:
        config_dir = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        transcript = find_transcript(args.agent_id, config_dir)
        if transcript is None:
            print(f"No transcript for agent {args.agent_id} under {config_dir}", file=sys.stderr)
            return 1
    if not transcript.is_file():
        print(f"No transcript at {transcript}", file=sys.stderr)
        return 1

    with transcript.open(encoding="utf-8", errors="replace") as handle:
        digest = build_digest(handle)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(digest, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

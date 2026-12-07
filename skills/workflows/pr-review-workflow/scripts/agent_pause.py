#!/usr/bin/env python3
"""Record when agents last replied and say whether to continue or replace them."""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_MAX_IDLE_MINUTES = 5
MAX_IDLE_MINUTES = {"spec-plan-writer": None}


def now():
    override = os.environ.get("AGENT_PAUSE_NOW")
    if override:
        return datetime.fromisoformat(override)
    return datetime.now(timezone.utc)


def fail(message):
    sys.exit(f"agent_pause: {message}")


def records_path(work_folder):
    folder = Path(work_folder)
    if not folder.is_dir():
        fail(f"work folder not found: {folder}")
    return folder / "agents.json"


def load(path):
    if not path.exists():
        return {}
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, dict):
            raise ValueError("expected a JSON object")
        return records
    except ValueError as error:
        fail(f"malformed {path}: {error}")


def save(path, records):
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, prefix=".agents-", suffix=".tmp", delete=False, encoding="utf-8"
    ) as handle:
        json.dump(records, handle, indent=2)
        handle.write("\n")
    os.replace(handle.name, path)


def record_key(args):
    return f"{args.agent}:{args.unit}" if args.unit else args.agent


def replied(args):
    path = records_path(args.work_folder)
    records = load(path)
    records[record_key(args)] = {
        "agent_id": args.agent_id,
        "replied_at": now().isoformat(),
    }
    save(path, records)


def next_action(args):
    records = load(records_path(args.work_folder))
    record = records.get(record_key(args))
    if record is None:
        print("new")
        return
    limit = args.max_idle_minutes
    if limit is None:
        limit = MAX_IDLE_MINUTES.get(args.agent, DEFAULT_MAX_IDLE_MINUTES)
    try:
        idle = now() - datetime.fromisoformat(record["replied_at"])
        agent_id = record["agent_id"]
    except (KeyError, TypeError, ValueError) as error:
        fail(f"malformed record for {record_key(args)}: {error}")
    if limit is None or idle <= timedelta(minutes=limit):
        print(f"continue {agent_id}")
    else:
        print("new")


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)

    replied_cmd = commands.add_parser("replied")
    replied_cmd.add_argument("work_folder")
    replied_cmd.add_argument("agent")
    replied_cmd.add_argument("agent_id")
    replied_cmd.add_argument("--unit")
    replied_cmd.set_defaults(run=replied)

    next_cmd = commands.add_parser("next")
    next_cmd.add_argument("work_folder")
    next_cmd.add_argument("agent")
    next_cmd.add_argument("--unit")
    next_cmd.add_argument("--max-idle-minutes", type=float)
    next_cmd.set_defaults(run=next_action)
    return root


if __name__ == "__main__":
    args = parser().parse_args()
    args.run(args)

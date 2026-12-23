#!/usr/bin/env python3
"""Move the installed Codex agents to the newest model of the family each one names."""

from __future__ import annotations

import json
import re
from pathlib import Path

MODEL_LINE = re.compile(r'^model = "([^"]+)"$', re.MULTILINE)


def family(model: str) -> str:
    return re.sub(r"[-.\d]+", "-", model)


def version(model: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", model))


def newest(pinned: str, current: list[str]) -> str:
    relatives = [model for model in current if family(model) == family(pinned)]
    return max([pinned, *relatives], key=version)


def current_codex_models(home: Path) -> list[str]:
    catalogue = home / ".t3/userdata/model-manifest.json"
    try:
        return json.loads(catalogue.read_text())["manifest"]["currentModels"]["codex"]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def main() -> None:
    home = Path.home()
    current = current_codex_models(home)
    for agent in sorted((home / ".codex/agents").glob("*.toml")):
        text = agent.read_text()
        match = MODEL_LINE.search(text)
        if not match:
            continue
        pinned = match.group(1)
        model = newest(pinned, current)
        if model != pinned:
            agent.write_text(text[: match.start(1)] + model + text[match.end(1) :])
            print(f"Codex agent {agent.stem} moved from {pinned} to {model}.")


if __name__ == "__main__":
    main()

"""Plan the user-level Codex hook alongside checkout installations."""

import json
import os
import shlex
from pathlib import Path

from .install import Change, read_entry


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def workspace_hook(root: Path) -> Change | None:
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    if not home.is_absolute() or ".." in home.parts:
        raise ValueError("CODEX_HOME must be an absolute path without '..'")
    path = home / "hooks.json"
    before = read_entry(path)
    if before and isinstance(before.content, str):
        raise ValueError(f"refusing to replace symlink: {path}")

    script = root / "scripts/codex_workspace.py"
    command = shlex.join(["python3", "-I", str(script)])
    handler = {"type": "command", "command": command, "timeout": 5}
    try:
        config = json.loads(before.content, object_pairs_hook=unique_keys) if before else {}
        groups = config.setdefault("hooks", {}).setdefault("SessionStart", [])
        if not isinstance(groups, list):
            raise ValueError
        matches = []
        for group in groups:
            if not isinstance(group["hooks"], list):
                raise ValueError
            for hook in group["hooks"]:
                if script.name in hook.get("command", ""):
                    matches.append((group, hook))
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        raise ValueError(f"invalid Codex hook configuration: {path}") from None

    if matches:
        if len(matches) == 1 and not matches[0][0].get("matcher") and matches[0][1] == handler:
            return None
        raise ValueError(f"conflicting workspace hook in {path}, expected {command}")

    groups.append({"hooks": [handler]})
    content = json.dumps(config, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    return Change(path, before, content.encode())

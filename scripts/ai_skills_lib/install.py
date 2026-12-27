"""Plan checkout-local skill links and native agent files."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from scripts.sync_native_agents import NativeAgent, render_claude, render_codex


@dataclass(frozen=True)
class NativeInstall:
    links: dict[Path, Path]
    files: dict[Path, str]


def installation_directory(checkout: Path, relative: str) -> Path:
    path = checkout
    for part in Path(relative).parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"installation directory is a symlink: {path}")
    return path


def plan_native_install(
    checkout: Path, skills: Mapping[str, Path], agents: Sequence[NativeAgent]
) -> NativeInstall:
    """Plan a discovered checkout using validated skill IDs and agent definitions."""
    links = {}
    files = {}
    codex_skills = checkout / ".agents/skills"
    if skills:
        for directory in (".agents/skills", ".claude/skills"):
            root = installation_directory(checkout, directory)
            for name, source in skills.items():
                links[root / name] = Path(os.path.relpath(source, start=root))
    if agents:
        codex_agents = installation_directory(checkout, ".codex/agents")
        claude_agents = installation_directory(checkout, ".claude/agents")
        for agent in agents:
            files[codex_agents / f"{agent.agent_id}.toml"] = render_codex(
                agent, skill_root=codex_skills
            )
            files[claude_agents / f"{agent.agent_id}.md"] = render_claude(agent)
    return NativeInstall(links, files)

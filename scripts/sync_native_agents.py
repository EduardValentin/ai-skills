#!/usr/bin/env python3
"""Generate native Codex and Claude Code agents from canonical repo agents."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from functools import cache
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import yaml


CODEX_FAMILIES = {"astra", "sol", "terra", "luna"}


@cache
def codex_catalog(binary: str, home: str, args: tuple[str, ...], cwd: Path | None) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("AI_SKILLS_T3_CONNECTION", None)
    if home:
        env["CODEX_HOME"] = home
    try:
        result = subprocess.run(
            [binary, "debug", "models", *args], cwd=cwd, env=env, capture_output=True,
            check=True, timeout=15,
        )
        models = json.loads(result.stdout)["models"]
        latest = {}
        for row in models:
            match = re.fullmatch(r"gpt-(\d+(?:\.\d+)*)-([a-z]+)", row["slug"])
            if match and row["visibility"] == "list":
                version, family = match.groups()
                candidate = (tuple(map(int, version.split("."))), row["slug"])
                latest[family] = max(candidate, latest.get(family, candidate))
        return {family: slug for family, (_, slug) in latest.items()}
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        raise ValueError("Cannot read the Codex model catalog with codex debug models") from None


def codex_model(name: str, *, binary="codex", home="", args=(), cwd=None) -> str:
    if name not in CODEX_FAMILIES:
        return name
    models = codex_catalog(binary, home, args, cwd)
    if name not in models:
        raise ValueError(f"No visible Codex model for family {name}")
    return models[name]


CODEX_KEYS = {
    "model",
    "model_reasoning_effort",
    "sandbox_mode",
    "nickname_candidates",
}

CLAUDE_KEYS = {
    "model",
    "effort",
    "permissionMode",
    "tools",
    "disallowedTools",
    "skills",
    "mcpServers",
    "hooks",
    "maxTurns",
    "memory",
    "background",
    "isolation",
    "experimental",
    "color",
    "initialPrompt",
}

CACHE_TTLS = ("5m", "1h")

CLAUDE_FIELD_ORDER = (
    "model",
    "effort",
    "permissionMode",
    "tools",
    "disallowedTools",
    "skills",
    "mcpServers",
    "hooks",
    "maxTurns",
    "memory",
    "background",
    "isolation",
    "experimental",
    "color",
    "initialPrompt",
)

HARNESSES = ("codex", "claude")

CODEX_REGISTRATION_PREFIX = "# BEGIN ai-skills native agent registration:"
CODEX_REGISTRATION_SUFFIX = "# END ai-skills native agent registration:"


@dataclass(frozen=True)
class NativeAgent:
    agent_id: str
    source: Path
    description: str
    groups: tuple[str, ...]
    preload_skills: tuple[str, ...]
    codex: dict[str, Any]
    claude: dict[str, Any]


def repo_root() -> Path:
    if override := os.environ.get("AI_SKILLS_REPO"):
        return Path(override).expanduser().resolve()
    return Path(__file__).resolve().parents[1]


def manifest_path() -> Path:
    return repo_root() / "agents" / "manifest.yml"


def validate_agent_id(agent_id: str) -> str:
    allowed = set("abcdefghijklmnopqrstuvwxyz0123456789-")
    if not agent_id or agent_id.startswith("-") or agent_id.endswith("-"):
        raise ValueError(f"invalid agent id: {agent_id!r}")
    if "--" in agent_id or any(char not in allowed for char in agent_id):
        raise ValueError(f"invalid agent id: {agent_id!r}")
    return agent_id


def validate_relative_source(source: str) -> Path:
    path = Path(source)
    if path.is_absolute() or ".." in path.parts or not source.endswith(".md"):
        raise ValueError(f"invalid agent source: {source!r}")
    return path


def load_agents() -> list[NativeAgent]:
    path = manifest_path()
    if not path.is_file():
        raise FileNotFoundError(f"missing native agent manifest: {path}")

    data = parse_manifest(path.read_text(encoding="utf-8"))
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("agents/manifest.yml must set version: 1")

    tiers = load_tiers(data.get("tiers", {}))
    entries = data.get("agents", [])
    if not isinstance(entries, list) or not entries:
        raise ValueError("agents/manifest.yml must define at least one agent under agents")
    if not all(isinstance(entry, dict) for entry in entries):
        raise ValueError("agents/manifest.yml agent entries must be mappings")

    agents: list[NativeAgent] = []
    seen: set[str] = set()
    for entry in entries:
        agent_id = validate_agent_id(required_string(entry, "id"))
        if agent_id in seen:
            raise ValueError(f"duplicate agent id: {agent_id}")
        seen.add(agent_id)

        source = validate_relative_source(required_string(entry, "source"))
        description = required_string(entry, "description")
        groups = string_tuple(entry.get("groups", []), f"{agent_id}.groups")
        preload_skills = string_tuple(entry.get("preload_skills", []), f"{agent_id}.preload_skills")
        codex_value = entry.get("codex", {})
        claude_value = entry.get("claude", {})
        if not isinstance(codex_value, dict):
            raise ValueError(f"{agent_id}.codex must be a mapping")
        if not isinstance(claude_value, dict):
            raise ValueError(f"{agent_id}.claude must be a mapping")
        codex = dict(codex_value)
        claude = dict(claude_value)
        unknown_codex = sorted(set(codex) - CODEX_KEYS - {"preload_skills"})
        unknown_claude = sorted(set(claude) - CLAUDE_KEYS)
        if unknown_codex:
            raise ValueError(f"{agent_id}.codex has unsupported keys: {', '.join(unknown_codex)}")
        if unknown_claude:
            raise ValueError(f"{agent_id}.claude has unsupported keys: {', '.join(unknown_claude)}")
        validate_claude_experimental(agent_id, claude)
        apply_tier(agent_id, entry.get("tier"), tiers, {"codex": codex, "claude": claude})

        source_path = repo_root() / "agents" / source
        if not source_path.is_file():
            raise FileNotFoundError(f"missing agent source for {agent_id}: {source_path}")

        agents.append(
            NativeAgent(
                agent_id=agent_id,
                source=source,
                description=description,
                groups=groups,
                preload_skills=preload_skills,
                codex=codex,
                claude=claude,
            )
        )
    return agents


def validate_claude_experimental(agent_id: str, claude: dict[str, Any]) -> None:
    if "experimental" not in claude:
        return
    value = claude["experimental"]
    if not isinstance(value, dict) or set(value) != {"cacheTtl"} or value["cacheTtl"] not in CACHE_TTLS:
        raise ValueError(f'{agent_id}.claude.experimental must be {{ cacheTtl: "5m" }} or {{ cacheTtl: "1h" }}')


def load_tiers(value: Any) -> dict[str, dict[str, str]]:
    if not isinstance(value, dict):
        raise ValueError("agents/manifest.yml tiers must be a mapping")
    tiers: dict[str, dict[str, str]] = {}
    for name, models in value.items():
        if not isinstance(models, dict) or set(models) != set(HARNESSES):
            raise ValueError(f"tiers.{name} must set exactly: {', '.join(HARNESSES)}")
        if not all(isinstance(model, str) and model.strip() for model in models.values()):
            raise ValueError(f"tiers.{name} models must be non-empty strings")
        tiers[name] = dict(models)
    return tiers


def apply_tier(
    agent_id: str,
    tier: Any,
    tiers: dict[str, dict[str, str]],
    harness_settings: dict[str, dict[str, Any]],
) -> None:
    if tier is None:
        return
    if not isinstance(tier, str) or tier not in tiers:
        raise ValueError(f"{agent_id}.tier must name a tier defined under tiers")
    for harness, settings in harness_settings.items():
        if "model" in settings:
            raise ValueError(f"{agent_id} sets both tier and {harness}.model")
        settings["model"] = tiers[tier][harness]


def required_string(entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"agent entry missing non-empty {key}")
    return value


def string_tuple(value: Any, context: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{context} must be a list of non-empty strings")
    return tuple(value)


class ManifestLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError("invalid native agent manifest YAML")
        return mapping


def parse_manifest(text: str) -> dict[str, Any]:
    try:
        data = yaml.load(text, Loader=ManifestLoader)
    except yaml.YAMLError:
        raise ValueError("invalid native agent manifest YAML") from None
    if not isinstance(data, dict):
        raise ValueError("native agent manifest must be a mapping")
    return data


def select_agents(agents: list[NativeAgent], group: Optional[str], ids: list[str]) -> list[NativeAgent]:
    wanted = set(ids)
    selected = []
    for agent in agents:
        if group and group not in agent.groups:
            continue
        if wanted and agent.agent_id not in wanted:
            continue
        selected.append(agent)
    missing = wanted - {agent.agent_id for agent in selected}
    if missing:
        raise ValueError(f"unknown or unselected agent ids: {', '.join(sorted(missing))}")
    return selected


def generated_notice(agent: NativeAgent) -> str:
    return (
        "Generated by scripts/sync_native_agents.py from "
        f"agents/manifest.yml and agents/{agent.source.as_posix()}. "
        "Do not edit by hand."
    )


def render_codex(agent: NativeAgent, *, skill_root: Path | None = None,
                 inherited_skills: dict[str, Path] | None = None) -> str:
    body = read_agent_body(agent)
    lines = [
        f"# {generated_notice(agent)}",
        'developer_instructions = ' + toml_string(body),
    ]
    if skill_root is not None:
        lines.extend([
            f"name = {toml_string(agent.agent_id)}",
            f"description = {toml_string(agent.description)}",
        ])
    for key in ("model", "model_reasoning_effort", "sandbox_mode"):
        if key in agent.codex:
            value = agent.codex[key]
            lines.append(f"{key} = {toml_value(codex_model(value) if key == 'model' else value)}")
    if "nickname_candidates" in agent.codex:
        lines.append(f"nickname_candidates = {toml_value(agent.codex['nickname_candidates'])}")

    preload_skills = [*agent.preload_skills, *agent.codex.get("preload_skills", [])]
    for skill_name in preload_skills:
        root = skill_root if skill_root is not None else Path.home() / ".agents" / "skills"
        skill_path = (inherited_skills or {}).get(skill_name, root / skill_name) / "SKILL.md"
        lines.extend([
            "",
            "[[skills.config]]",
            f"path = {toml_string(str(skill_path))}",
            "enabled = true",
        ])
    return "\n".join(lines) + "\n"


def render_claude(agent: NativeAgent) -> str:
    body = read_agent_body(agent)
    frontmatter: dict[str, Any] = {
        "name": agent.agent_id,
        "description": agent.description,
    }
    for key in CLAUDE_FIELD_ORDER:
        if key in agent.claude:
            frontmatter[key] = agent.claude[key]

    skills = [*agent.preload_skills, *frontmatter.get("skills", [])]
    if skills:
        frontmatter["skills"] = skills

    lines = ["---"]
    for key, value in frontmatter.items():
        lines.extend(yaml_field(key, value))
    lines.extend(["---", f"<!-- {generated_notice(agent)} -->", "", body.rstrip(), ""])
    return "\n".join(lines)


def read_agent_body(agent: NativeAgent) -> str:
    return (repo_root() / "agents" / agent.source).read_text(encoding="utf-8")


def toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def toml_value(value: Any) -> str:
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "[" + ", ".join(toml_string(item) for item in value) + "]"
    raise ValueError(f"unsupported TOML value: {value!r}")


def yaml_field(key: str, value: Any) -> list[str]:
    if isinstance(value, str):
        return [f"{key}: {toml_string(value)}"]
    if isinstance(value, bool):
        return [f"{key}: {'true' if value else 'false'}"]
    if isinstance(value, int):
        return [f"{key}: {value}"]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return [f"{key}:", *(f"  - {toml_string(item)}" for item in value)]
    if isinstance(value, dict):
        return [f"{key}: {json.dumps(value, sort_keys=True)}"]
    raise ValueError(f"unsupported YAML frontmatter value for {key}: {value!r}")


def codex_destination(agent: NativeAgent) -> Path:
    return Path.home() / ".codex" / "agents" / f"{agent.agent_id}.toml"


def claude_destination(agent: NativeAgent) -> Path:
    return Path.home() / ".claude" / "agents" / f"{agent.agent_id}.md"


def codex_config_path() -> Path:
    return Path.home() / ".codex" / "config.toml"


def push(agents: list[NativeAgent]) -> None:
    for agent in agents:
        for destination, content in (
            (codex_destination(agent), render_codex(agent)),
            (claude_destination(agent), render_claude(agent)),
        ):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")
            print(f"synced native agent: {destination}")
    sync_codex_agent_registrations(agents)


def check(agents: list[NativeAgent]) -> None:
    for agent in agents:
        expected = {
            codex_destination(agent): render_codex(agent),
            claude_destination(agent): render_claude(agent),
        }
        for destination, content in expected.items():
            if not destination.is_file():
                raise FileNotFoundError(f"missing installed native agent: {destination}")
            actual = destination.read_text(encoding="utf-8")
            if actual != content:
                raise ValueError(f"native agent out of sync: {destination}")
            print(f"in sync: {destination}")
        expected_registration = render_codex_agent_registration(agent)
        config_path = codex_config_path()
        if not config_path.is_file():
            raise FileNotFoundError(f"missing Codex config for native agent registration: {config_path}")
        config_text = config_path.read_text(encoding="utf-8")
        if expected_registration not in config_text:
            raise ValueError(f"native agent registration out of sync: {config_path} ({agent.agent_id})")
        print(f"in sync: {config_path} ({agent.agent_id})")


def sync_codex_agent_registrations(agents: list[NativeAgent]) -> None:
    path = codex_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    for agent in agents:
        text = upsert_codex_agent_registration(text, agent)
    path.write_text(text, encoding="utf-8")
    print(f"synced native agent registrations: {path}")


def render_codex_agent_registration(agent: NativeAgent) -> str:
    lines = [
        f"{CODEX_REGISTRATION_PREFIX} {agent.agent_id}",
        f"[agents.{agent.agent_id}]",
        f"description = {toml_string(agent.description)}",
        f"config_file = {toml_string('agents/' + agent.agent_id + '.toml')}",
        f"{CODEX_REGISTRATION_SUFFIX} {agent.agent_id}",
    ]
    return "\n".join(lines) + "\n"


def upsert_codex_agent_registration(text: str, agent: NativeAgent) -> str:
    block = render_codex_agent_registration(agent)
    start_marker = f"{CODEX_REGISTRATION_PREFIX} {agent.agent_id}"
    end_marker = f"{CODEX_REGISTRATION_SUFFIX} {agent.agent_id}"

    start = text.find(start_marker)
    if start == -1:
        return append_toml_block(text, block)

    end = text.find(end_marker, start)
    if end == -1:
        raise ValueError(f"unterminated Codex native agent registration block for {agent.agent_id}")
    end += len(end_marker)
    if end < len(text) and text[end] == "\n":
        end += 1
    return text[:start] + block + text[end:]


def append_toml_block(text: str, block: str) -> str:
    if not text:
        return block
    if not text.endswith("\n"):
        text += "\n"
    if not text.endswith("\n\n"):
        text += "\n"
    return text + block


def render(agents: list[NativeAgent], harness: str) -> None:
    renderer = render_codex if harness == "codex" else render_claude
    for index, agent in enumerate(agents):
        if index:
            print()
        print(renderer(agent), end="")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate native Codex and Claude Code agents from agents/manifest.yml."
    )
    parser.add_argument("command", choices=("push", "check", "render"))
    parser.add_argument("agent_ids", nargs="*")
    parser.add_argument("--group", help="Only include agents tagged with this group")
    parser.add_argument("--harness", choices=("codex", "claude"), default="codex")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        selected = select_agents(load_agents(), args.group, args.agent_ids)
        if args.command == "push":
            push(selected)
        elif args.command == "check":
            check(selected)
        elif args.command == "render":
            render(selected, args.harness)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

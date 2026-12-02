"""The orchestrator skill and its agents agree on names, return words, limits and model-free text."""

import re
import tomllib

from support import REPO_ROOT

SKILL_DIR = REPO_ROOT / "skills" / "workflows" / "development-workflow"
SKILL_MD = SKILL_DIR / "SKILL.md"
IMPLEMENTATION_MD = SKILL_DIR / "references" / "implementation.md"
AGENTS_DIR = REPO_ROOT / "agents"
MANIFEST = tomllib.loads((AGENTS_DIR / "manifest.toml").read_text())


def words(path) -> int:
    return len(path.read_text().split())


def flat(path) -> str:
    return " ".join(path.read_text().split())


def manifest_agent(agent_id: str) -> dict:
    return next(agent for agent in MANIFEST["agent"] if agent["id"] == agent_id)


def test_high_tier_is_the_implementer_ceiling():
    assert MANIFEST["tiers"]["high"] == {"codex": "gpt-6.2-sol", "claude": "opus"}


PINNED = {
    "context-gatherer": ("mid", "medium", "medium"),
    "spec-plan-writer": ("top", "xhigh", "xhigh"),
    "plan-reviewer": ("top", "high", "high"),
    "slice-sizer": ("mid", "medium", "medium"),
    "implementer-small": ("small", "medium", "medium"),
    "implementer-mid": ("mid", "medium", "medium"),
    "implementer-high": ("high", "high", "high"),
    "findings-triager": ("high", "high", "high"),
    "pr-readiness-checker": ("mid", "medium", "medium"),
}
WORKFLOW_TEXT = [
    AGENTS_DIR / "context-gatherer.md",
    AGENTS_DIR / "spec-plan-writer.md",
    AGENTS_DIR / "plan-reviewer.md",
    AGENTS_DIR / "slice-sizer.md",
    AGENTS_DIR / "implementer.md",
    AGENTS_DIR / "findings-triager.md",
    AGENTS_DIR / "pr-readiness-checker.md",
]
MODEL_NAMES = sorted({model for tier in MANIFEST["tiers"].values() for model in tier.values()})


def test_every_workflow_agent_is_pinned():
    for agent_id, (tier, claude_effort, codex_effort) in PINNED.items():
        agent = manifest_agent(agent_id)
        assert agent["tier"] == tier, agent_id
        assert agent["claude"]["effort"] == claude_effort, agent_id
        assert agent["codex"]["model_reasoning_effort"] == codex_effort, agent_id


def test_no_model_name_in_the_workflow_text():
    for path in WORKFLOW_TEXT:
        for name in MODEL_NAMES:
            assert not re.search(rf"\b{re.escape(name)}\b", path.read_text(), re.IGNORECASE), f"{path.name}: {name}"


def test_writer_states_the_plan_format_the_sizer_reads():
    text = flat(AGENTS_DIR / "spec-plan-writer.md")
    for line in ["## Execution shape", "## Rendered surface", "## Upcoming changes", "Implementer choices:", "Done-check:"]:
        assert line in text, line


def test_sizer_names_only_the_bounded_implementers():
    text = flat(AGENTS_DIR / "slice-sizer.md")
    assert "| Unit | Agent | Effort | Reason |" in text
    assert set(re.findall(r"`(implementer-[a-z]+)`", text)) == {"implementer-small", "implementer-mid", "implementer-high"}
    for effort in ["`low`", "`medium`", "`high`"]:
        assert effort in text, effort
    assert "`xhigh`" not in text and "`max`" not in text


def test_implementers_share_one_prompt():
    for size in ["small", "mid", "high"]:
        assert manifest_agent(f"implementer-{size}")["source"] == "implementer.md"


def test_readiness_checker_preloads_the_pull_request_rules():
    assert manifest_agent("pr-readiness-checker")["preload_skills"] == ["raising-a-pull-request"]

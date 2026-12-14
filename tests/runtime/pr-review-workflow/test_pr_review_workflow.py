"""The PR review workflow's agents are pinned and grouped, its prompts stay within their reading limits."""

import filecmp
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / "agents"
SKILL_DIR = REPO_ROOT / "skills" / "workflows" / "pr-review-workflow"
MANIFEST = tomllib.loads((AGENTS_DIR / "manifest.toml").read_text())
GROUP = "pr-review-workflow"
NEW_AGENTS = {
    "pr-reviewer": ("top", "medium"),
    "pr-question-answerer": ("high", "medium"),
    "findings-judge": ("top", "medium"),
    "review-comment-drafter": ("mid", "medium"),
    "clarity-reviewer": ("high", "medium"),
}
READING_LIMITS = {
    **{AGENTS_DIR / f"{agent_id}.md": 700 for agent_id in ["context-gatherer", *NEW_AGENTS]},
    SKILL_DIR / "SKILL.md": 1040,
    SKILL_DIR / "references" / "rereview-and-resume.md": 400,
    SKILL_DIR / "references" / "posting.md": 300,
    SKILL_DIR / "references" / "report.md": 350,
    SKILL_DIR / "references" / "owner-findings.md": 300,
}


def manifest_agent(agent_id):
    return next(agent for agent in MANIFEST["agent"] if agent["id"] == agent_id)


def test_reused_agents_join_the_group():
    for agent_id in ["context-gatherer", "qa-verifier"]:
        assert GROUP in manifest_agent(agent_id)["groups"], agent_id


def test_new_agents_are_pinned_and_grouped():
    for agent_id, (tier, effort) in NEW_AGENTS.items():
        agent = manifest_agent(agent_id)
        assert agent["tier"] == tier, agent_id
        assert agent["claude"]["effort"] == effort, agent_id
        assert agent["codex"]["model_reasoning_effort"] == effort, agent_id
        assert agent["groups"] == [GROUP], agent_id
    assert manifest_agent("review-comment-drafter")["preload_skills"] == ["writing-in-owner-voice"]


def test_clarity_reviewer_only_reads():
    agent = manifest_agent("clarity-reviewer")
    assert agent["claude"]["tools"] == ["Read", "Glob", "Grep", "Bash"]
    assert agent["codex"]["sandbox_mode"] == "read-only"


def test_reading_limits():
    for path, limit in READING_LIMITS.items():
        words = len(path.read_text().split())
        assert words <= limit, f"{path.name}: {words} words"


def test_pause_script_is_the_sibling_copy():
    sibling = REPO_ROOT / "skills" / "workflows" / "development-workflow" / "scripts" / "agent_pause.py"
    assert filecmp.cmp(SKILL_DIR / "scripts" / "agent_pause.py", sibling, shallow=False)

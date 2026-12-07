"""The PR review workflow and its agents agree on names, tiers, return words, owner rules and limits."""

import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / "agents"
SKILL_DIR = REPO_ROOT / "skills" / "workflows" / "pr-review-workflow"
SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCE_MD = SKILL_DIR / "references" / "rereview-and-resume.md"
MANIFEST = tomllib.loads((AGENTS_DIR / "manifest.toml").read_text())
GROUP = "pr-review-workflow"


def flat(path) -> str:
    return " ".join(path.read_text().split())


def words(path) -> int:
    return len(path.read_text().split())


def manifest_agent(agent_id):
    return next(agent for agent in MANIFEST["agent"] if agent["id"] == agent_id)


def test_gatherer_offers_the_pr_brief_and_the_review_variant():
    text = flat(AGENTS_DIR / "context-gatherer.md")
    for phrase in ["four briefs", "**PR.**", "CI check status", "author's replies", "**Review.**",
                   "<ticket | docs | code | pr | review>"]:
        assert phrase in text, phrase
    assert "pull request" in manifest_agent("context-gatherer")["description"]
    assert words(AGENTS_DIR / "context-gatherer.md") <= 700


def test_reused_agents_join_the_group():
    for agent_id in ["context-gatherer", "qa-verifier"]:
        assert GROUP in manifest_agent(agent_id)["groups"], agent_id

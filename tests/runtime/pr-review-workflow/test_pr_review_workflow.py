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


NEW_AGENTS = {
    "pr-reviewer": ("top", "medium", ["REVIEWED", "BLOCKED"]),
    "pr-question-answerer": ("high", "medium", ["ANSWERED"]),
    "findings-judge": ("top", "medium", ["JUDGED"]),
    "review-comment-drafter": ("mid", "medium", ["DRAFTED", "QUESTIONS"]),
}
HOUSE_SECTIONS = ["## Identity", "## Mandate", "## Inputs You May Receive", "## Output Format", "## Boundaries"]
MODEL_NAMES = sorted({model for tier in MANIFEST["tiers"].values() for model in tier.values()})


def test_new_agents_are_pinned_and_grouped():
    for agent_id, (tier, effort, _) in NEW_AGENTS.items():
        agent = manifest_agent(agent_id)
        assert agent["tier"] == tier, agent_id
        assert agent["claude"]["effort"] == effort, agent_id
        assert agent["codex"]["model_reasoning_effort"] == effort, agent_id
        assert agent["groups"] == [GROUP], agent_id
    assert manifest_agent("review-comment-drafter")["preload_skills"] == ["writing-in-owner-voice"]


def test_new_agents_keep_the_house_shape_and_limits():
    for agent_id, (_, _, return_words) in NEW_AGENTS.items():
        path = AGENTS_DIR / f"{agent_id}.md"
        text = path.read_text()
        positions = [text.find(f"\n{section}\n") for section in HOUSE_SECTIONS]
        assert all(p > 0 for p in positions) and positions == sorted(positions), agent_id
        assert words(path) <= 700, f"{agent_id}: {words(path)} words"
        for word in return_words:
            assert f"`{word}`" in text, f"{agent_id}: {word}"
        for name in MODEL_NAMES:
            assert name.lower() not in text.lower(), f"{agent_id}: {name}"


def test_reviewer_marks_placement_and_scales_detail():
    text = flat(AGENTS_DIR / "pr-reviewer.md")
    for phrase in ["findings.md", "reading-map.md", "placement", "main comment", "blocking", "should fix",
                   "nit", "Appendix", "proposed verdict", "not quoted code"]:
        assert phrase in text, phrase


def test_answerer_writes_one_train_of_thought_and_only_proposes():
    text = flat(AGENTS_DIR / "pr-question-answerer.md")
    for phrase in ["answers.md", "rectifications.md", "one single train of thought", "implications", "terse",
                   "Read your earlier `answers.md` first"]:
        assert phrase in text, phrase
    assert "never edit `findings.md`" in text.lower() or "never edits `findings.md`" in text.lower()


def test_judge_reads_only_what_the_rectifications_name():
    text = flat(AGENTS_DIR / "findings-judge.md")
    for phrase in ["rectifications.md", "accept", "reject", "verdict", "only the affected entries", "## Judgement"]:
        assert phrase in text, phrase


def test_drafter_follows_the_owner_template():
    text = flat(AGENTS_DIR / "review-comment-drafter.md")
    for phrase in ["## Decisions", "placement", "commit hashes", "build numbers", "line numbers",
                   "recommendation", "never adds a claim", "does not read the diff",
                   "Read your existing `drafts.md` first", "## Judgement"]:
        assert phrase in text, phrase

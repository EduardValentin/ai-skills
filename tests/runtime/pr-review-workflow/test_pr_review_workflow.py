"""The PR review workflow and its agents agree on names, tiers, return words, owner rules and limits."""

import filecmp
import re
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
                   "nit", "Appendix", "proposed verdict", "not quoted code", "**Problem**", "**Introduced by**",
                   "**Evidence**", "**Fix**", "maintainable and easy to change", "one cohesive explanation"]:
        assert phrase in text, phrase


def test_answerer_writes_one_train_of_thought_and_only_proposes():
    text = flat(AGENTS_DIR / "pr-question-answerer.md")
    for phrase in ["answers.md", "rectifications.md", "one single train of thought", "implications", "terse",
                   "Read your earlier `answers.md` first", "one bold sentence", "its own subheading"]:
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


def section(path, heading) -> str:
    text = path.read_text()
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    assert match, f"{path.name}: no ## {heading}"
    return " ".join(match.group(1).split())


SKILL_AGENTS = ["context-gatherer", "qa-verifier", *NEW_AGENTS]
POSTING_FILE = SKILL_DIR / "references" / "posting.md"


def posting_text() -> str:
    if POSTING_FILE.exists():
        return flat(POSTING_FILE)
    return section(SKILL_MD, "Posting")


def test_skill_names_every_agent_and_return_word():
    text = flat(SKILL_MD)
    for agent_id in SKILL_AGENTS:
        assert f"`{agent_id}`" in text, agent_id
    for _, _, return_words in NEW_AGENTS.values():
        for word in return_words:
            assert f"`{word}`" in text, word


def test_skill_frontmatter_and_limits():
    text = SKILL_MD.read_text()
    for line in ["name: pr-review-workflow", "ai-skills-invocation: manual", "status: experimental",
                 'allows_tool_references: "true"']:
        assert line in text, line
    assert words(SKILL_MD) <= 1040, words(SKILL_MD)
    assert words(REFERENCE_MD) <= 400, words(REFERENCE_MD)
    if POSTING_FILE.exists():
        assert words(POSTING_FILE) <= 300, words(POSTING_FILE)
    for path in [SKILL_MD, REFERENCE_MD]:
        for name in MODEL_NAMES:
            assert name.lower() not in path.read_text().lower(), f"{path.name}: {name}"


def test_pause_script_is_the_sibling_copy():
    sibling = REPO_ROOT / "skills" / "workflows" / "development-workflow" / "scripts" / "agent_pause.py"
    assert filecmp.cmp(SKILL_DIR / "scripts" / "agent_pause.py", sibling, shallow=False)


def test_pause_rule_and_files_carry_the_loops():
    rules = section(SKILL_MD, "Orchestrator Rules")
    assert "scripts/agent_pause.py" in rules
    questions = section(SKILL_MD, "Reading And Questions")
    assert "answers.md" in questions and "fresh" in questions
    assert "info/exclude" in section(SKILL_MD, "Work Folder")


def test_owner_decisions_bypass_the_judge():
    questions = section(SKILL_MD, "Reading And Questions")
    assert "## Decisions" in questions and "never go to `findings-judge`" in questions
    judgement = section(SKILL_MD, "Findings Judgement")
    assert "rectifications-<k>.md" in judgement and "empty" in judgement


def test_drafter_questions_go_to_the_answerer():
    drafting = section(SKILL_MD, "Drafting")
    assert "`QUESTIONS`" in drafting and "`pr-question-answerer`" in drafting


def test_posting_checks_account_and_head():
    text = posting_text()
    for phrase in ["owner's own account", "github-bot-interaction", "stop", "head commit",
                   "offer a re-review", "## Approvals", "one review"]:
        assert phrase in text, phrase


def test_review_skips_bulk_files_and_warns_on_size():
    review = section(SKILL_MD, "Review")
    for phrase in ["--numstat", "2,000", "lockfiles"]:
        assert phrase in review, phrase


def test_qa_is_asked_once_and_skippable():
    assert "defaulting to yes" in section(SKILL_MD, "Session Start")
    qa = section(SKILL_MD, "QA")
    for phrase in ["start command", "`QA cannot proceed`"]:
        assert phrase in qa, phrase


def test_reference_covers_rereview_and_resume():
    text = flat(REFERENCE_MD)
    for phrase in ["## Re-review", "## Resume", "posted comments", "author's replies", "round-<n>"]:
        assert phrase in text, phrase


def test_unposted_findings_carry_into_a_re_review():
    assert "was not posted" in flat(REFERENCE_MD)
    assert "carry forward" in flat(AGENTS_DIR / "pr-reviewer.md")


def test_judge_does_not_read_the_packet():
    assert "packet.md" not in flat(AGENTS_DIR / "findings-judge.md")


def test_decisions_and_approvals_are_scoped_to_a_round():
    assert "with its round" in section(SKILL_MD, "Work Folder")
    assert "current round" in flat(AGENTS_DIR / "review-comment-drafter.md")


def test_posting_is_recorded_and_resumable():
    assert "record under `## Approvals` what was posted" in posting_text()
    assert "resume at posting" in flat(REFERENCE_MD)


def test_posted_comments_carry_no_local_links():
    assert "local worktree link" in posting_text()


def test_an_overrule_names_the_copy_the_drafter_drafts_from():
    assert "the copy that holds the original" in section(SKILL_MD, "Findings Judgement")
    assert "names a copy" in flat(AGENTS_DIR / "review-comment-drafter.md")


def test_answers_extend_the_findings_for_the_drafter():
    assert "count as support" in flat(AGENTS_DIR / "review-comment-drafter.md")

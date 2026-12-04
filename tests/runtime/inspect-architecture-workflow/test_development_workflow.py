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
    SKILL_MD,
    IMPLEMENTATION_MD,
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


RETURN_WORDS = {
    SKILL_MD: {
        "context-gatherer.md": ["GATHERED", "BLOCKED"],
        "spec-plan-writer.md": ["QUESTIONS", "GATHER", "SPEC WRITTEN", "PLAN WRITTEN"],
        "plan-reviewer.md": ["CLEAN", "CHANGES REQUIRED"],
        "pr-readiness-checker.md": ["PR READY", "PR NOT READY", "PR BLOCKED"],
    },
    IMPLEMENTATION_MD: {
        "implementer.md": ["UNIT DONE", "UNIT BLOCKED"],
        "findings-triager.md": ["FIXES WRITTEN", "NOTHING TO FIX", "NEEDS USER"],
    },
}
LIMITS = {SKILL_MD: 2080, IMPLEMENTATION_MD: 1040}


def test_return_words_match_between_prompt_and_skill():
    for skill_file, prompts in RETURN_WORDS.items():
        for prompt, return_words in prompts.items():
            for word in return_words:
                assert f"`{word}`" in (AGENTS_DIR / prompt).read_text(), f"{prompt}: {word}"
                assert f"`{word}`" in skill_file.read_text(), f"{skill_file.name}: {word}"


def test_reading_limits():
    for path, limit in LIMITS.items():
        assert words(path) <= limit, f"{path.name}: {words(path)} words"
    for path in WORKFLOW_TEXT:
        if path.parent == AGENTS_DIR:
            assert words(path) <= 700 or path.name == "spec-plan-writer.md", f"{path.name}: {words(path)} words"


def test_skill_points_at_the_implementation_file():
    assert "`references/implementation.md`" in SKILL_MD.read_text()


def test_later_rounds_review_the_fix_range_with_every_selected_reviewer():
    text = flat(IMPLEMENTATION_MD)
    assert "every selected reviewer" in text
    assert "never the whole diff again" in text
    assert "A merge conflict is never sent to the triager" in text


def test_follow_up_work_continues_the_agent_that_did_the_earlier_work():
    text = flat(SKILL_MD)
    assert "Send follow-up work to the agent that did the earlier work" in text
    assert "every reviewer, verifier or checker rechecking what it reviewed" in text


REMOVED = ["requirements-gathering", "implementation-planning", "implementation-workflow", "implementation-coordinator"]
READER_FACING = [
    *(REPO_ROOT / "skills").rglob("*.md"), *AGENTS_DIR.glob("*"), *(REPO_ROOT / "docs").glob("*.md"), REPO_ROOT / "README.md",
]


def test_removed_names_are_gone():
    for name in REMOVED[:3]:
        assert not (REPO_ROOT / "skills" / "workflows" / name).exists(), name
    assert not (AGENTS_DIR / "implementation-coordinator.md").exists()
    for path in READER_FACING:
        for name in REMOVED:
            assert name not in path.read_text(), f"{path.relative_to(REPO_ROOT)}: {name}"


PROTOTYPE = REPO_ROOT / "skills" / "workflows" / "prototype-backed-workflow" / "SKILL.md"


def test_parity_verifier_loads_the_prototype_rules_and_prepares_its_own_run():
    assert manifest_agent("parity-verifier")["preload_skills"] == ["visual-parity-verification", "prototype-backed-workflow"]
    text = flat(AGENTS_DIR / "parity-verifier.md")
    for duty in ["start both apps", "viewport set", "every row that is not `MATCH` or `EXPECTED`"]:
        assert duty in text, duty


def test_prototype_workflow_stays_within_its_reading_limit_and_names_no_inner_workflow():
    assert words(PROTOTYPE) <= 2080
    assert "inner implementation workflow" not in flat(PROTOTYPE)

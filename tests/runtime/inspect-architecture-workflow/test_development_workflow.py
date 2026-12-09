"""The development workflow skill and its agents agree on names, return words, limits and model-free text."""

import re
import tomllib

from support import REPO_ROOT

SKILL_DIR = REPO_ROOT / "skills" / "workflows" / "development-workflow"
SKILL_MD = SKILL_DIR / "SKILL.md"
AGENTS_DIR = REPO_ROOT / "agents"
MANIFEST = tomllib.loads((AGENTS_DIR / "manifest.toml").read_text())


def words(path) -> int:
    return len(path.read_text().split())


def flat(path) -> str:
    return " ".join(path.read_text().split())


SKILL_BODY = SKILL_MD.read_text().split("---", 2)[2]


def manifest_agent(agent_id: str) -> dict:
    return next(agent for agent in MANIFEST["agent"] if agent["id"] == agent_id)


def test_high_tier_models():
    assert MANIFEST["tiers"]["high"] == {"codex": "gpt-6.2-sol", "claude": "opus"}


PINNED = {
    "context-gatherer": ("mid", "medium", "medium"),
    "spec-plan-writer": ("top", "high", "high"),
    "spec-plan-reviser": ("top", "medium", "medium"),
    "plan-reviewer": ("high", "high", "high"),
    "architecture-reviewer": ("high", "high", "high"),
    "frontend-designer": ("top", "low", "low"),
    "pr-readiness-checker": ("mid", "medium", "medium"),
}
WORKFLOW_TEXT = [
    AGENTS_DIR / "context-gatherer.md",
    AGENTS_DIR / "spec-plan-writer.md",
    AGENTS_DIR / "plan-reviewer.md",
    AGENTS_DIR / "pr-readiness-checker.md",
    SKILL_MD,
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


def test_writer_follows_the_named_skills_and_carries_no_plan_format():
    text = flat(AGENTS_DIR / "spec-plan-writer.md")
    assert "`superpowers:brainstorming`" in text
    assert "`superpowers:writing-plans`" in text
    for gone in ["## Execution shape", "## Unit U", "Implementer choices", "Loads:", "Done-check:", "## Group G", "work folder as"]:
        assert gone not in text, gone


def test_writer_stops_after_the_spec_and_after_the_plan():
    text = flat(AGENTS_DIR / "spec-plan-writer.md")
    assert "return `SPEC WRITTEN` and stop" in text
    assert "return `PLAN WRITTEN` and stop" in text
    assert "Do not ask how the plan should be executed" in text


def test_writer_adds_what_later_stages_read_to_the_design_doc():
    text = flat(AGENTS_DIR / "spec-plan-writer.md")
    for part in ["Acceptance criteria", "Verification surfaces", "Expected-demand profile",
                 "Prototype-backed: <yes | no>", "UI appearance decision: <new app or page | changes existing UI | none>"]:
        assert part in text, part


def test_readiness_checker_preloads_the_pull_request_rules():
    assert manifest_agent("pr-readiness-checker")["preload_skills"] == ["raising-a-pull-request"]


RETURN_WORDS = {
    SKILL_MD: {
        "context-gatherer.md": ["GATHERED", "BLOCKED"],
        "spec-plan-writer.md": ["QUESTIONS", "GATHER", "SPEC WRITTEN", "PLAN WRITTEN"],
        "plan-reviewer.md": ["CLEAN", "CHANGES REQUIRED"],
        "pr-readiness-checker.md": ["PR READY", "PR NOT READY", "PR BLOCKED"],
    },
}
LIMITS = {SKILL_MD: 2340}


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


def test_nothing_runs_at_the_highest_effort():
    for agent in MANIFEST["agent"]:
        assert agent["claude"]["effort"] != "xhigh", agent["id"]
        assert agent["codex"]["model_reasoning_effort"] != "xhigh", agent["id"]


def test_revisions_go_to_the_reviser_that_shares_the_writer_prompt():
    assert manifest_agent("spec-plan-reviser")["source"] == "spec-plan-writer.md"
    assert "Send `revise spec` and `revise plan` to `spec-plan-reviser`" in flat(SKILL_MD)
    writer = flat(AGENTS_DIR / "spec-plan-writer.md")
    assert "Change only the parts they require and keep every other line as it is" in writer
    assert "never return `GATHER`" in writer
    assert "the summary names every heading you changed" in writer


def test_the_pause_script_decides_whether_an_agent_is_continued():
    skill = flat(SKILL_MD)
    assert "Record every agent reply by running `scripts/agent_pause.py` with `replied" in skill
    assert "Before you go back to an agent, run it with `next" in skill
    assert (SKILL_MD.parent / "scripts" / "agent_pause.py").is_file()
    assert "to the same reviewer" in flat(REPO_ROOT / "skills/workflows/inspect-architecture-workflow/references/flows/plan-review.md")


def test_a_review_round_asks_its_questions_together():
    assert "every question of one review round together" in flat(SKILL_MD)


def test_a_re_review_checks_earlier_findings_and_the_changed_headings_only():
    reviewer = flat(AGENTS_DIR / "plan-reviewer.md")
    assert "look for new problems only under the changed headings" in reviewer
    assert "the earlier findings and the headings the revision changed" in flat(SKILL_MD)


def test_a_revision_that_leaves_the_implementation_alone_skips_the_re_review():
    assert "`Re-review: not needed`, skip the plan re-review" in flat(SKILL_MD)
    assert "A revision needs no re-review only when it changes no task's files" in flat(AGENTS_DIR / "spec-plan-writer.md")


def test_behaviour_edge_cases_are_settled_in_the_spec():
    assert "**Behaviour edge cases.**" in (AGENTS_DIR / "spec-plan-writer.md").read_text()
    assert "report it as a `spec gap`" in flat(AGENTS_DIR / "plan-reviewer.md")
    assert "A spec gap is a change to behaviour" in flat(SKILL_MD)


def test_writers_and_reviewers_know_the_decision_log():
    assert "the project's decision log" in flat(AGENTS_DIR / "context-gatherer.md")
    for prompt in ["spec-plan-writer.md", "plan-reviewer.md", "architecture-reviewer.md"]:
        assert "decision log" in flat(AGENTS_DIR / prompt), prompt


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
    assert words(PROTOTYPE) <= 2181
    assert "inner implementation workflow" not in flat(PROTOTYPE)


def test_plan_reviewer_makes_three_checks_and_knows_no_unit_format():
    text = flat(AGENTS_DIR / "plan-reviewer.md")
    assert "Make three checks" in text
    assert "<ambiguity / conflict / coverage / spec gap>" in text
    for gone in ["Execution shape", "Independence", "Implementer choices", "one unit", "group"]:
        assert gone not in text, gone


def test_readers_take_the_spec_and_the_plan_by_path():
    for prompt in ["plan-reviewer.md", "pr-readiness-checker.md"]:
        text = flat(AGENTS_DIR / prompt)
        assert "The paths of the spec and the plan." in text, prompt
        assert "`spec.md`" not in text and "`plan.md`" not in text, prompt


def test_readiness_evidence_is_the_gate_reports():
    text = flat(AGENTS_DIR / "pr-readiness-checker.md")
    assert "the gate reports in the work folder" in text
    assert "implementation reports" not in text


def test_the_skill_gives_no_execution_method_and_names_no_superpowers_skill():
    skill = flat(SKILL_MD)
    for gone in ["slice-sizer", "findings-triager", "implementer", "sizing.md", "fixes-<n>.md",
                 "references/implementation.md", "You do not judge", "never set either", "`spec.md`", "`plan.md`"]:
        assert gone not in skill, gone
    assert "superpowers:" not in SKILL_BODY
    assert not (SKILL_DIR / "references" / "implementation.md").exists()


def test_compatibility_requires_superpowers_from_the_start():
    skill = flat(SKILL_MD)
    assert "Requires the superpowers plugin" in skill
    assert "Without it, stop at session start and say so" in skill


def test_the_gates_take_the_place_of_the_integration_choice():
    skill = flat(SKILL_MD)
    assert "add the stages after implementation to your task list" in skill
    assert "Do not ask how to integrate the finished branch" in skill


def test_reviewers_default_to_none_selected():
    assert "None is selected by default" in flat(SKILL_MD)


def test_a_gate_finding_is_fixed_by_an_agent_and_rechecked_once():
    skill = flat(SKILL_MD)
    assert "never fix it in this session" in skill
    assert "rechecks its fix once" in skill


def test_the_session_records_and_passes_the_spec_and_plan_paths():
    skill = flat(SKILL_MD)
    assert "record its path under `## Artifacts`" in skill
    assert "give absolute paths in the checkout that holds them" in skill


REMOVED_AGENTS = ["slice-sizer", "implementer-small", "implementer-mid", "implementer-high", "findings-triager"]


def test_execution_agents_are_gone():
    ids = {agent["id"] for agent in MANIFEST["agent"]}
    for agent_id in REMOVED_AGENTS:
        assert agent_id not in ids, agent_id
    for name in ["slice-sizer.md", "implementer.md", "findings-triager.md"]:
        assert not (AGENTS_DIR / name).exists(), name
    for path in READER_FACING:
        if path.is_file():
            for agent_id in REMOVED_AGENTS:
                assert agent_id not in path.read_text(), f"{path.relative_to(REPO_ROOT)}: {agent_id}"


def test_executing_covers_the_pull_request_but_never_a_merge():
    skill = flat(SKILL_MD)
    assert "and pushing the work branch and opening its pull request" in skill
    assert "It never authorizes a merge" in skill


def test_verifiers_get_the_work_checkout_and_share_one_running_app():
    skill = flat(SKILL_MD)
    assert "the path of the checkout that holds the work branch" in skill
    assert "neither starts a second copy on the same port" in skill


def test_the_skill_says_where_the_pause_script_is():
    assert "The script is in this skill's folder." in flat(SKILL_MD)


def test_plan_reviewer_leaves_the_branch_to_execution():
    assert "a plan that names neither is not ambiguous" in flat(AGENTS_DIR / "plan-reviewer.md")


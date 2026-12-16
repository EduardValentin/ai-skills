"""The development workflow's agents are pinned in the manifest and its prompts stay within their reading limits."""

import tomllib

from support import REPO_ROOT

SKILL_DIR = REPO_ROOT / "skills" / "workflows" / "development-workflow"
SKILL_MD = SKILL_DIR / "SKILL.md"
STAGE_REFERENCES = ["references/after-implementation.md", "references/replacing-an-agent.md"]
PROTOTYPE = REPO_ROOT / "skills" / "workflows" / "prototype-backed-workflow" / "SKILL.md"
AGENTS_DIR = REPO_ROOT / "agents"
MANIFEST = tomllib.loads((AGENTS_DIR / "manifest.toml").read_text())
PINNED = {
    "context-gatherer": ("mid", "medium", "medium"),
    "spec-plan-writer": ("top", "high", "high"),
    "plan-reviewer": ("high", "high", "high"),
    "architecture-reviewer": ("high", "high", "high"),
    "frontend-designer": ("top", "low", "low"),
    "pr-readiness-checker": ("small", "medium", "medium"),
    "decision-adviser": ("top", "high", "high"),
}
READING_LIMITS = {
    SKILL_MD: 2410,
    SKILL_DIR / "references" / "after-implementation.md": 790,
    SKILL_DIR / "references" / "replacing-an-agent.md": 400,
    PROTOTYPE: 2510,
    **{AGENTS_DIR / f"{name}.md": 700 for name in ["context-gatherer", "plan-reviewer", "pr-readiness-checker"]},
    AGENTS_DIR / "decision-adviser.md": 700,
}
WORKFLOW_AGENTS_THAT_REPORT = [
    "performance-reviewer", "design-system-reviewer", "security-reviewer", "plan-reviewer", "context-gatherer", "qa-verifier", "frontend-auditor",
    "parity-verifier", "frontend-designer", "pr-readiness-checker", "decision-adviser",
]
REMOVED_SKILLS = ["requirements-gathering", "implementation-planning", "implementation-workflow"]
REMOVED_AGENTS = ["slice-sizer", "implementer-small", "implementer-mid", "implementer-high", "findings-triager", "acceptance-criteria-reviewer", "code-cleanliness-reviewer", "spec-plan-reviser"]
REMOVED_PROMPTS = ["implementation-coordinator.md", "slice-sizer.md", "implementer.md", "findings-triager.md", "acceptance-criteria-reviewer.md", "code-cleanliness-reviewer.md"]


def manifest_agent(agent_id: str) -> dict:
    return next(agent for agent in MANIFEST["agent"] if agent["id"] == agent_id)


def test_high_tier_models():
    assert MANIFEST["tiers"]["high"] == {"codex": "gpt-6.2-sol", "claude": "opus"}


def test_every_workflow_agent_is_pinned():
    for agent_id, (tier, claude_effort, codex_effort) in PINNED.items():
        agent = manifest_agent(agent_id)
        assert agent["tier"] == tier, agent_id
        assert agent["claude"]["effort"] == claude_effort, agent_id
        assert agent["codex"]["model_reasoning_effort"] == codex_effort, agent_id


def test_nothing_runs_at_the_highest_effort():
    for agent in MANIFEST["agent"]:
        assert agent["claude"]["effort"] != "xhigh", agent["id"]
        assert agent["codex"]["model_reasoning_effort"] != "xhigh", agent["id"]


def test_preloaded_skills():
    assert manifest_agent("pr-readiness-checker")["preload_skills"] == ["raising-a-pull-request"]
    assert manifest_agent("parity-verifier")["preload_skills"] == ["visual-parity-verification", "prototype-backed-workflow"]


def test_the_adviser_is_never_continued_on_a_long_cache():
    assert "experimental" not in manifest_agent("decision-adviser")["claude"]


def test_the_adviser_belongs_to_the_workflow():
    assert manifest_agent("decision-adviser")["groups"] == ["development-workflow"]


def test_every_reporting_agent_can_write_its_report():
    for agent_id in WORKFLOW_AGENTS_THAT_REPORT:
        agent = manifest_agent(agent_id)
        assert agent["codex"]["sandbox_mode"] == "workspace-write", agent_id
        claude = agent["claude"]
        assert claude.get("permissionMode") != "plan", agent_id
        assert "Write" not in claude.get("disallowedTools", []), agent_id
        assert "tools" not in claude or "Write" in claude["tools"], agent_id


def test_reading_limits():
    for path, limit in READING_LIMITS.items():
        words = len(path.read_text().split())
        assert words <= limit, f"{path.name}: {words} words"


def test_the_skill_points_at_each_stage_reference():
    skill = SKILL_MD.read_text()
    for reference in STAGE_REFERENCES:
        assert (SKILL_DIR / reference).is_file(), reference
        assert f"`{reference}`" in skill, reference


def test_the_spec_and_plan_stages_stay_in_the_skill():
    assert not (SKILL_DIR / "references" / "spec-and-plan.md").exists()


def test_the_pause_script_is_replaced_by_the_hook():
    assert (REPO_ROOT / "hooks" / "agent_resume_guard.py").is_file()
    assert not (SKILL_DIR / "scripts" / "agent_pause.py").exists()


def test_removed_skills_and_agents_are_gone():
    for name in REMOVED_SKILLS:
        assert not (REPO_ROOT / "skills" / "workflows" / name).exists(), name
    for name in REMOVED_PROMPTS:
        assert not (AGENTS_DIR / name).exists(), name
    assert not (SKILL_DIR / "references" / "implementation.md").exists()
    assert not {agent["id"] for agent in MANIFEST["agent"]} & set(REMOVED_AGENTS)


def test_no_prompt_or_skill_names_a_removed_agent():
    removed = ["acceptance-criteria-reviewer", "code-cleanliness-reviewer"]
    sources = [*AGENTS_DIR.glob("*.md"), AGENTS_DIR / "manifest.toml", *(REPO_ROOT / "skills").rglob("SKILL.md")]
    for path in sources:
        text = path.read_text()
        for name in removed:
            assert name not in text, f"{path.name} names {name}"


PROTOTYPE_WORKFLOW_PATHS = [
    "skills/workflows/prototype-backed-workflow",
    "skills/ui-ux/visual-parity-verification",
    "agents/parity-verifier.md",
    "tests/runtime/prototype-backed-workflow",
    "tests/runtime/visual-parity-verification",
]


def test_the_prototype_workflow_is_gone():
    for path in PROTOTYPE_WORKFLOW_PATHS:
        assert not (REPO_ROOT / path).exists(), path
    assert "parity-verifier" not in {agent["id"] for agent in MANIFEST["agent"]}


def test_no_prompt_or_skill_mentions_a_prototype_or_parity():
    sources = [*AGENTS_DIR.glob("*.md"), AGENTS_DIR / "manifest.toml", *(REPO_ROOT / "skills").rglob("*.md")]
    for path in sources:
        text = path.read_text().lower().replace("prototype pollution", "")
        for word in ["prototype", "parity", "coordinator checkpoint"]:
            assert word not in text, f"{path.relative_to(REPO_ROOT)} mentions {word}"


def test_the_auditor_runs_for_every_rendered_change():
    stage = (SKILL_DIR / "references" / "after-implementation.md").read_text()
    assert "When the work changes a rendered surface, add `frontend-auditor`" in stage
    assert "| the auditor's latest report | a rendered change |" in stage
    assert "checkpoint" not in stage

"""The development workflow, which calls the architecture flows, stops without a baseline and selects no reviewer by default."""

import re

from support import REPO_ROOT

WORKFLOWS = REPO_ROOT / "skills" / "workflows"
DEVELOPMENT = WORKFLOWS / "development-workflow" / "SKILL.md"
CALLERS = [DEVELOPMENT]
NOT_RUN = "`architecture review: not run, no baseline`"
OTHER_REVIEWERS = [
    "`acceptance-criteria-reviewer`", "`design-system-reviewer`", "`security-reviewer`", "`performance-reviewer`",
    "architecture plan review",
]
NO_MODEL_PASSES = re.compile(
    r"no architecture model; run a baseline audit|no-model line|\"no architecture model\" line|baseline audit",
    re.IGNORECASE,
)


def flat(path) -> str:
    return " ".join(path.read_text().split())


def between(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0].strip()


def test_development_workflow_offers_every_reviewer_and_selects_none_by_default():
    offered = between(flat(DEVELOPMENT), "Offer these:", "None is selected by default")
    for reviewer in ["`code-cleanliness-reviewer`", *OTHER_REVIEWERS]:
        assert reviewer in offered, reviewer
    assert "architecture change review" not in offered


def test_no_workflow_preselects_a_reviewer_by_what_the_change_touches():
    for path in [DEVELOPMENT]:
        text = flat(path)
        assert "`design-system-reviewer` selected when" not in text, path.parent.name
        assert "selected when the repository keeps a design system" not in text, path.parent.name


def test_every_caller_stops_at_the_no_baseline_gate_and_records_the_choice():
    for path in CALLERS:
        text = flat(path)
        assert "with `baseline` now and then continue with the" in text, path.parent.name
        assert "or continue without an architecture" in text, path.parent.name
        assert NOT_RUN in text, path.parent.name
        assert "never passed silently" in text or "Never pass that gate silently" in text, path.parent.name
        assert "neither re-enter" in text or "neither re-enters" in text, path.parent.name


def test_no_caller_says_a_missing_model_passes():
    for path in CALLERS:
        match = NO_MODEL_PASSES.search(path.read_text())
        assert not match, f"{path.parent.name}: {match.group(0)}"

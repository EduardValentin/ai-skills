"""Read a review's work folder into one object that the report sections draw from.

A round file that cannot be read or is invalid is left out, and its problems are kept in `Review.problems`.
The reading guide's excerpts are cut from the round's diff here, so a guide whose excerpts do not match the
diff is invalid like any other.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import excerpts, prose, schemas, validation

ROUND_FOLDER = re.compile(r"round-(\d+)")
ROUND_KINDS = tuple(kind for kind in schemas.KINDS if kind != "review")
SHOWN_KINDS = ("reading-guide", "findings", "answers", "qa")
SEVERITY_ORDER = schemas.SEVERITIES
DEFAULTS = {
    "review": {"rounds": list, "decisions": list},
    "reading-guide": {"appendix": list},
    "findings": {"earlier": list, "judgement": list},
    "qa": {"checks": list, "environment": dict},
}
QUESTION_DEFAULTS = {"points": list, "followUps": list}
FINDING_PROSE = ("title", "problem", "introducedBy", "evidence", "fix", "note", "objection")


class LoadError(Exception):
    pass


@dataclass
class Round:
    n: int
    folder: Path
    reading_guide: dict | None = None
    findings: dict | None = None
    answers: dict | None = None
    qa: dict | None = None
    old_format: bool = False
    broken: frozenset = frozenset()


@dataclass(frozen=True)
class Shown:
    finding: dict
    round: int
    severity: str
    anchor: str


@dataclass
class Review:
    work: Path
    review: dict
    rounds: list[Round]
    problems: list[str] = field(default_factory=list)

    @property
    def latest(self) -> Round | None:
        current = [r for r in self.rounds if not r.old_format]
        return current[-1] if current else None

    def round(self, n: int) -> Round | None:
        return next((r for r in self.rounds if r.n == n), None)

    def decision(self, round_n: int, kind: str, finding_id: str | None = None) -> dict | None:
        matches = [
            d for d in self.review["decisions"]
            if d["round"] == round_n and d["kind"] == kind and d.get("finding") == finding_id
        ]
        return matches[-1] if matches else None

    def current_findings(self, source: str) -> list[Shown]:
        latest = self.latest
        if latest is None or latest.findings is None:
            return []
        shown = [
            self._shown(f, latest.n, f["id"])
            for f in latest.findings["findings"]
            if f["source"] == source and not self._dropped(latest.n, f)
        ]
        return sorted(shown, key=_order)

    def earlier_findings(self, state: str) -> list[Shown]:
        shown = [
            self._shown(finding, entry["round"], f"round-{entry['round']}-{entry['id']}")
            for entry in self._earlier(state)
            if (finding := self._finding_in(entry["round"], entry["id"])) is not None
        ]
        return sorted(shown, key=_order)

    def earlier_not_shown(self, state: str) -> list[dict]:
        return [entry for entry in self._earlier(state) if self._finding_in(entry["round"], entry["id"]) is None]

    def dropped_findings(self) -> list[tuple[int, dict]]:
        return [
            (r.n, f)
            for r in self.rounds if r.findings is not None
            for f in r.findings["findings"] if self._dropped(r.n, f)
        ]

    def anchor_of(self, finding_id: str) -> str | None:
        shown = self.current_findings("agent") + self.current_findings("owner")
        shown += self.earlier_findings("standing") + self.earlier_findings("resolved")
        return next((s.anchor for s in shown if s.finding["id"] == finding_id), None)

    def term_anchors(self) -> dict[str, str]:
        latest = self.latest
        if latest is None or latest.reading_guide is None:
            return {}
        appendix = latest.reading_guide["appendix"]
        return {entry["term"]: f"term-{n}" for n, entry in enumerate(appendix, 1) if entry.get("term")}

    def check_anchor(self, number: int) -> str | None:
        latest = self.latest
        if latest is None or latest.qa is None or not 1 <= number <= len(latest.qa["checks"]):
            return None
        return f"check-{number}"

    def covering_findings(self, check_number: int) -> list[Shown]:
        name = re.compile(rf"\bQA check {check_number}\b")
        current = self.current_findings("agent") + self.current_findings("owner")
        return [s for s in current if any(name.search(prose.prose_only(text)) for text in _prose_of(s.finding))]

    def _shown(self, finding, round_n, anchor):
        decided = self.decision(round_n, "severity", finding["id"])
        return Shown(finding, round_n, decided["value"] if decided else finding["severity"], anchor)

    def _earlier(self, state):
        latest = self.latest
        if latest is None or latest.findings is None:
            return []
        return [entry for entry in latest.findings["earlier"] if entry["state"] == state]

    def _dropped(self, round_n, finding):
        return finding["source"] == "agent" and self.decision(round_n, "drop", finding["id"]) is not None

    def _finding_in(self, round_n, finding_id):
        found = self.round(round_n)
        if found is None or found.findings is None:
            return None
        return next((f for f in found.findings["findings"] if f["id"] == finding_id), None)


def _order(shown: Shown):
    number = shown.finding["id"][1:]
    return SEVERITY_ORDER.index(shown.severity), int(number) if number.isdigit() else 0, shown.finding["id"]


def _prose_of(finding: dict) -> list[str]:
    texts = [finding[key] for key in FINDING_PROSE if finding.get(key)]
    return texts + ([finding["related"]["how"]] if finding.get("related") else [])


def read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise LoadError(f"cannot be read: {error}") from error
    except json.JSONDecodeError as error:
        raise LoadError(f"is not valid JSON: {error}") from error


def round_numbers(work: Path, review: dict) -> list[int]:
    on_disk = [int(m[1]) for p in work.iterdir() if p.is_dir() and (m := ROUND_FOLDER.fullmatch(p.name))]
    return sorted(set(on_disk) | {r["n"] for r in review["rounds"]})


def load(work: Path) -> Review:
    review = _review_file(work)
    problems = []
    rounds = [_round(work, review, n, problems) for n in round_numbers(work, review)]
    return Review(work, review, rounds, problems)


def repository(work: Path, review: dict) -> Path:
    worktree = _from_work_folder(work, review["worktree"])
    return worktree if worktree.is_dir() else _from_work_folder(work, review["checkout"])


def _from_work_folder(work: Path, folder: str) -> Path:
    return Path(os.path.abspath(Path(work).absolute() / folder))


def round_diff(work: Path, review: dict, n: int) -> excerpts.Diff | None:
    recorded = next((r for r in review["rounds"] if r["n"] == n), None)
    return excerpts.Diff(repository(work, review), recorded["base"], recorded["head"]) if recorded else None


def excerpt_problems(guide: dict, diff: excerpts.Diff | None) -> list[str]:
    """Cut the guide's excerpts from the diff; a diff that cannot be read leaves them without lines."""
    if diff is None:
        return []
    try:
        return excerpts.attach(guide, diff)
    except excerpts.DiffUnavailable:
        return []


def _review_file(work: Path) -> dict:
    path = work / "review.json"
    if not path.is_file():
        raise LoadError(f"{path}: missing; run init first")
    try:
        review = read_json(path)
    except LoadError as error:
        raise LoadError(f"review.json: {error}") from error
    problems = validation.validate("review", review)
    if problems:
        raise LoadError("\n".join(f"review.json: {problem}" for problem in problems))
    for entry in _filled(review, DEFAULTS["review"])["rounds"]:
        _filled(entry, {"skipped": list})
    return review


def _round(work: Path, review: dict, n: int, problems: list[str]) -> Round:
    folder = work / f"round-{n}"
    shown, broken = {}, set()
    for kind in ROUND_KINDS:
        path = folder / f"{kind}.json"
        if not path.is_file():
            continue
        try:
            document = read_json(path)
            found = validation.validate(kind, document)
            if kind == "reading-guide" and not found:
                found = excerpt_problems(document, round_diff(work, review, n))
        except LoadError as error:
            found = [str(error)]
        if found:
            problems += [f"{path.relative_to(work).as_posix()}: {problem}" for problem in found]
            broken.add(kind)
        elif kind in SHOWN_KINDS:
            shown[kind.replace("-", "_")] = _with_defaults(kind, document)
    old_format = (folder / "findings.md").is_file() and not any(folder.glob("*.json"))
    return Round(n, folder, old_format=old_format, broken=frozenset(broken), **shown)


def _with_defaults(kind: str, document: dict) -> dict:
    _filled(document, DEFAULTS.get(kind, {}))
    for question in document.get("questions") or []:
        _filled(question, QUESTION_DEFAULTS)
        for follow_up in question["followUps"]:
            _filled(follow_up, QUESTION_DEFAULTS)
    return document


def _filled(document: dict, defaults: dict) -> dict:
    for key, empty in defaults.items():
        if document.get(key) is None:
            document[key] = empty()
    return document

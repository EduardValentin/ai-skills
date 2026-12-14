"""Read a review's work folder into one object that the report sections draw from."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import schemas

ROUND_FOLDER = re.compile(r"round-(\d+)")
ROUND_KINDS = tuple(kind for kind in schemas.KINDS if kind != "review")
SHOWN_KINDS = ("reading-map", "findings", "answers", "qa")
SEVERITY_ORDER = ("blocking", "should fix", "nit")


class LoadError(Exception):
    pass


@dataclass
class Round:
    n: int
    folder: Path
    reading_map: dict | None = None
    findings: dict | None = None
    answers: dict | None = None
    qa: dict | None = None
    old_format: bool = False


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
        latest = self.latest
        if latest is None or latest.findings is None:
            return []
        shown = []
        for entry in latest.findings.get("earlier") or []:
            finding = self._finding_in(entry["round"], entry["id"])
            if entry["state"] == state and finding is not None:
                shown.append(self._shown(finding, entry["round"], f"round-{entry['round']}-{entry['id']}"))
        return sorted(shown, key=_order)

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

    def check_anchor(self, number: int) -> str | None:
        latest = self.latest
        if latest is None or latest.qa is None or not 1 <= number <= len(latest.qa.get("checks") or []):
            return None
        return f"check-{number}"

    def _shown(self, finding, round_n, anchor):
        decided = self.decision(round_n, "severity", finding["id"])
        return Shown(finding, round_n, decided["value"] if decided else finding["severity"], anchor)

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


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise LoadError(f"cannot read {path}: {error}") from error
    except json.JSONDecodeError as error:
        raise LoadError(f"{path} is not valid JSON: {error}") from error


def round_numbers(work: Path, review: dict) -> list[int]:
    on_disk = [int(m[1]) for p in work.iterdir() if p.is_dir() and (m := ROUND_FOLDER.fullmatch(p.name))]
    return sorted(set(on_disk) | {r["n"] for r in review.get("rounds", [])})


def json_files(work: Path) -> list[tuple[Path, str]]:
    files = [(work / "review.json", "review")]
    if not (work / "review.json").is_file():
        return files
    for n in round_numbers(work, read_json(work / "review.json")):
        folder = work / f"round-{n}"
        files += [(folder / f"{kind}.json", kind) for kind in ROUND_KINDS if (folder / f"{kind}.json").is_file()]
    return files


def load(work: Path) -> Review:
    review = read_json(work / "review.json")
    rounds = []
    for n in round_numbers(work, review):
        folder = work / f"round-{n}"
        parsed = {
            kind.replace("-", "_"): read_json(folder / f"{kind}.json") if (folder / f"{kind}.json").is_file() else None
            for kind in SHOWN_KINDS
        }
        old_format = (folder / "findings.md").is_file() and not any(folder.glob("*.json"))
        rounds.append(Round(n, folder, old_format=old_format, **parsed))
    return Review(work, review, rounds)

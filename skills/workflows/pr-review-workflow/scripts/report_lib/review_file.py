"""Create and update a work folder's review.json, validating before every write."""

import json
import os
import re
from datetime import date
from pathlib import Path

from . import validation

SEVERITIES = ("blocking", "should fix", "nit")
VERDICTS = ("approve", "request changes", "comment")
ROUND_FOLDER = re.compile(r"round-(\d+)")


class ReviewFileError(Exception):
    pass


def init_review(work, number, title, url, worktree, checkout):
    if _path(work).exists():
        raise ReviewFileError(f"{_path(work)} already exists")
    review = {
        "pr": {"number": number, "title": title, "url": url},
        "worktree": os.path.abspath(worktree),
        "checkout": os.path.abspath(checkout),
        "rounds": [],
        "decisions": [],
    }
    work.mkdir(parents=True, exist_ok=True)
    _write(work, review)


def add_round(work, head, base, skipped):
    review = _read(work)
    on_disk = [int(m[1]) for p in work.iterdir() if (m := ROUND_FOLDER.fullmatch(p.name)) and p.is_dir()]
    number = max([r["n"] for r in review["rounds"]] + on_disk, default=0) + 1
    review["rounds"].append({"n": number, "head": head, "base": base, "skipped": list(skipped)})
    _write(work, review)
    (work / f"round-{number}").mkdir(exist_ok=True)


def record_decision(work, kind, finding, value):
    review = _read(work)
    if not review["rounds"]:
        raise ReviewFileError("record a round with the round command before deciding")
    if kind == "severity" and value not in SEVERITIES:
        raise ReviewFileError(f"severity must be one of: {', '.join(SEVERITIES)}")
    if kind == "verdict" and value not in VERDICTS:
        raise ReviewFileError(f"verdict must be one of: {', '.join(VERDICTS)}")
    latest = review["rounds"][-1]["n"]
    decision = {"round": latest, "kind": kind, "finding": finding, "value": value, "date": date.today().isoformat()}
    review["decisions"] = [
        d for d in review["decisions"]
        if not (d["round"] == latest and d["kind"] == kind and d["finding"] == finding)
    ] + [decision]
    _write(work, review)


def _path(work):
    return work / "review.json"


def _read(work):
    try:
        return json.loads(_path(work).read_text(encoding="utf-8"))
    except OSError as error:
        raise ReviewFileError(f"cannot read {_path(work)}: {error}") from error
    except json.JSONDecodeError as error:
        raise ReviewFileError(f"{_path(work)} is not valid JSON: {error}") from error


def _write(work, review):
    problems = validation.validate("review", review)
    if problems:
        raise ReviewFileError("\n".join(problems))
    _path(work).write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")

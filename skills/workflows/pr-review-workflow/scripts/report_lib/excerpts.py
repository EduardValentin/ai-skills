"""Cut each reading guide excerpt out of the round's real diff, so its lines are git's and never retyped."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import refs

HUNK = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
WHOLE_FILE_CONTEXT = "-U1000000"
MAX_LINES = 30
SIDES = ("head", "base")


class DiffUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Line:
    mark: str
    text: str
    old: int
    new: int

    @property
    def changed(self) -> bool:
        return self.mark != " "


@dataclass(frozen=True)
class Excerpt:
    header: str
    lines: tuple[Line, ...]


class Diff:
    """The changed files of one round, each as every line of the file with its mark."""

    def __init__(self, root: Path, base: str, head: str):
        self._root, self._range = root, f"{base}...{head}"
        self._files: dict[str, list[Line]] | None = None

    def lines_of(self, path: str) -> list[Line] | None:
        if self._files is None:
            self._files = _parse(self._read())
        return self._files.get(path)

    def _read(self) -> str:
        command = ["git", "-c", "core.quotePath=false", "-C", str(self._root), "diff", "--no-color", "--no-ext-diff",
                   "-M", WHOLE_FILE_CONTEXT, self._range]
        try:
            done = subprocess.run(command, capture_output=True, check=False)
        except OSError as error:
            raise DiffUnavailable(f"git could not run: {error}") from error
        if done.returncode != 0:
            reason = done.stderr.decode("utf-8", "replace").strip().splitlines()
            raise DiffUnavailable(reason[-1] if reason else f"git diff exited with {done.returncode}")
        return done.stdout.decode("utf-8", "replace")


def _parse(text: str) -> dict[str, list[Line]]:
    files: dict[str, list[Line]] = {}
    current: list[Line] | None = None
    old_path, old, new, in_hunk = None, 0, 0, False
    for raw in text.split("\n"):
        if raw.startswith("diff --git "):
            current, old_path, in_hunk = None, None, False
        elif not in_hunk and raw.startswith("--- "):
            old_path = _path(raw[4:], "a/")
        elif not in_hunk and raw.startswith("+++ "):
            current = files.setdefault(_path(raw[4:], "b/") or old_path or "", [])
        elif current is not None and (match := HUNK.match(raw)):
            old, new, in_hunk = max(int(match[1]) - 1, 0), max(int(match[2]) - 1, 0), True
        elif current is not None and in_hunk and raw[:1] in (" ", "+", "-"):
            old += raw[0] != "+"
            new += raw[0] != "-"
            current.append(Line(raw[0], raw[1:], old, new))
    return files


def _path(name: str, prefix: str) -> str | None:
    name = name.split("\t")[0]
    return None if name == "/dev/null" else name.removeprefix(prefix)


def cut(lines: list[Line], first: int, last: int, side: str) -> Excerpt:
    """One side's line range, with the other side's lines that the change puts among them.

    A removed line belongs to the head line that follows it, and an added line to the base line it follows.
    """
    if side == "head":
        chosen = [line for line in lines if first <= (line.new + 1 if line.mark == "-" else line.new) <= last]
    else:
        chosen = [line for line in lines if first <= line.old <= last]
    return Excerpt(_header(chosen), tuple(chosen))


def _header(chosen: list[Line]) -> str:
    if not chosen:
        return ""
    old = [l.old for l in chosen if l.mark != "+"]
    new = [l.new for l in chosen if l.mark != "-"]
    return f"@@ -{_span(old, chosen[0].old)} +{_span(new, chosen[0].new)} @@"


def _span(numbers: list[int], before: int) -> str:
    if not numbers:
        return f"{before},0"
    return str(numbers[0]) if len(numbers) == 1 else f"{numbers[0]},{len(numbers)}"


def attach(guide: dict, diff: Diff) -> list[str]:
    """Give every excerpt its lines from the diff and return what is wrong with the excerpts, if anything."""
    problems = []
    for i, item in enumerate(guide["items"]):
        for j, entry in enumerate(item["excerpts"]):
            where = f"items[{i}].excerpts[{j}].ref"
            ref = refs.parse_ref(entry["ref"])
            lines = diff.lines_of(ref.path)
            if lines is None:
                problems.append(f"{where}: {ref.path} is not a changed text file in this round's diff")
                continue
            side = entry.get("side") or "head"
            excerpt = cut(lines, ref.line, ref.end_line or ref.line, side)
            if not any(line.changed for line in excerpt.lines):
                problems.append(f"{where}: {ref.location} has no added or removed line on the {side} side; "
                                "an excerpt shows a change")
            elif len(excerpt.lines) > MAX_LINES:
                problems.append(f"{where}: the excerpt is {len(excerpt.lines)} lines of diff, the limit is "
                                f"{MAX_LINES}; narrow the range to the lines that matter")
            else:
                entry["diff"] = excerpt
    return problems

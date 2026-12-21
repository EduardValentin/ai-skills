"""Code references: a repository path, a line or line range, and an optional label."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

JAVA = ".java"
LOCATION = re.compile(r"^(?P<path>.+?):(?P<line>\d+)(?:-(?P<end>\d+))?$")


@dataclass(frozen=True)
class Ref:
    path: str
    line: int
    end_line: int | None = None
    label: str | None = None

    @property
    def location(self) -> str:
        lines = f"{self.line}-{self.end_line}" if self.end_line else str(self.line)
        return f"{self.path}:{lines}"

    @property
    def text(self) -> str:
        return self.label or f"{os.path.basename(self.path)}:{self.line}"


def parse_ref(token: str) -> Ref:
    location, bar, label = token.partition("|")
    if bar and not label.strip():
        raise ValueError(f"reference {location} has an empty label")
    match = LOCATION.match(location)
    if not match:
        raise ValueError(f"reference {location} has no line")
    path, line = match["path"], int(match["line"])
    end_line = int(match["end"]) if match["end"] else None
    if path.startswith("/") or ".." in Path(path).parts:
        raise ValueError(f"reference {location} must be a path inside the repository")
    if line < 1 or (end_line is not None and end_line < line):
        raise ValueError(f"reference {location} has an invalid line range")
    return Ref(path, line, end_line, label.strip() if bar else None)


def editor_url(root: Path, ref: Ref) -> str:
    """Java opens in IntelliJ IDEA and everything else in VS Code; the page lets the reader choose otherwise."""
    return idea_url(root, ref) if ref.path.endswith(JAVA) else vscode_url(root, ref)


def vscode_url(root: Path, ref: Ref) -> str:
    return f"vscode://file{quote(_absolute(root, ref))}:{ref.line}"


def idea_url(root: Path, ref: Ref) -> str:
    return f"idea://open?file={quote(_absolute(root, ref), safe='')}&line={ref.line}"


def _absolute(root: Path, ref: Ref) -> str:
    return os.path.join(os.path.abspath(root), ref.path)

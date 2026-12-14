"""Assemble the sections of a work folder into one self-contained HTML page."""

import os
from pathlib import Path

from . import loading, refs, sections
from .sections.common import esc

STYLESHEET = Path(__file__).resolve().parents[2] / "assets" / "report.css"
SECTIONS = (
    ("reading-map", "Reading map", sections.reading_map),
    ("findings", "Findings", sections.findings),
    ("your-findings", "Your findings", sections.owner_findings),
    ("qa", "QA", sections.qa),
    ("questions", "Questions and answers", sections.questions),
    ("details", "Details", sections.details),
)
NESTED_IN_CONTENTS = {"your-findings"}


def render_report(work: Path) -> str:
    review = loading.load(work)
    worktree = _from_work_folder(work, review.review["worktree"])
    root = worktree if worktree.is_dir() else _from_work_folder(work, review.review["checkout"])

    def link(ref):
        return refs.vscode_url(root, ref)

    present = [(key, title, markup) for key, title, build in SECTIONS if (markup := build(review, link)) is not None]
    body = "".join(f'<section id="{key}"><h2>{esc(title)}</h2>{markup}</section>' for key, title, markup in present)
    return PAGE.format(
        title=esc(review.review["pr"]["title"]),
        css=STYLESHEET.read_text(encoding="utf-8"),
        header=sections.header(review, link),
        contents=_contents(present),
        body=body,
    )


def _from_work_folder(work: Path, folder: str) -> Path:
    return Path(os.path.abspath(Path(work).absolute() / folder))


def _contents(present) -> str:
    nested = ' class="nested"'
    rows = "".join(
        f'<li{nested if key in NESTED_IN_CONTENTS else ""}><a href="#{key}">{esc(title)}</a></li>'
        for key, title, _ in present)
    return f'<nav class="contents"><details open><summary>On this page</summary><ol>{rows}</ol></details></nav>'


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{title} · review</title>
<style>
{css}</style>
</head>
<body>
<div class="page">
{header}
{contents}
<main>{body}</main>
</div>
</body>
</html>
"""

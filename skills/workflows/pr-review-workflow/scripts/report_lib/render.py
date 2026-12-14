"""Assemble the sections of a work folder into one self-contained HTML page."""

from __future__ import annotations

import os
from pathlib import Path

from . import loading, sections
from .sections.common import Links, esc

STYLESHEET = Path(__file__).resolve().parents[2] / "assets" / "report.css"
SCRIPT = Path(__file__).resolve().parents[2] / "assets" / "report.js"
SECTIONS = (
    ("reading-map", "Reading map", sections.reading_map),
    ("findings", "Findings", sections.findings),
    ("your-findings", "Your findings", sections.owner_findings),
    ("qa", "QA", sections.qa),
    ("questions", "Questions and answers", sections.questions),
    ("details", "Details", sections.details),
)


def render_report(work: Path) -> str:
    return render_page(loading.load(work))


def render_page(review: loading.Review) -> str:
    work = review.work
    worktree = _from_work_folder(work, review.review["worktree"])
    root = worktree if worktree.is_dir() else _from_work_folder(work, review.review["checkout"])
    link = Links(root, review)
    present = [(key, title, markup) for key, title, build in SECTIONS if (markup := build(review, link)) is not None]
    body = "".join(f'<section id="{key}"><h2>{esc(title)}</h2>{markup}</section>' for key, title, markup in present)
    return PAGE.format(
        title=esc(review.review["pr"]["title"]),
        css=STYLESHEET.read_text(encoding="utf-8"),
        script=SCRIPT.read_text(encoding="utf-8"),
        header=sections.header(review, link),
        contents=_contents(present),
        body=body,
    )


def _from_work_folder(work: Path, folder: str) -> Path:
    return Path(os.path.abspath(Path(work).absolute() / folder))


def _contents(present) -> str:
    rows = "".join(f'<li><a href="#{key}">{esc(title)}</a></li>' for key, title, _ in present)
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
<a class="skip" href="#main">Skip to the review</a>
<div class="page">
{header}
{contents}
<main id="main">{body}</main>
</div>
<script>
{script}</script>
</body>
</html>
"""

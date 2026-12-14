"""The QA result: verdict, summary, one entry per check, and a row of screenshot cards."""

from __future__ import annotations

from urllib.parse import quote

from ..loading import Review, Round
from .. import prose
from .common import esc, marked, paragraphs, quiet_line, word


def qa(review: Review, link) -> str:
    latest = review.latest
    report = latest.qa if latest is not None else None
    if latest is not None and "qa" in latest.broken:
        return quiet_line("The QA result is being corrected.")
    if report is None:
        return quiet_line("QA is still running." if review.review.get("qa") else "QA did not run.")
    entries, cards = [], []
    for number, check in enumerate(report["checks"], 1):
        entries.append(_entry(number, check, link))
        if check.get("screenshot"):
            cards.append(_card(number, check, review, latest))
    body = [
        f'<p class="qa-verdict">{word(report["verdict"], "label")}</p>',
        f"<p>{marked(report['summary'], link)}</p>",
        f'<ol class="checks">{"".join(entries)}</ol>',
    ]
    if cards:
        body.append(
            '<div class="carousel" role="region" aria-label="QA screenshots" tabindex="0">'
            f'<ul>{"".join(cards)}</ul></div>{VIEWER}')
    return "".join(body)


def _entry(number: int, check: dict, link) -> str:
    if check.get("screenshot"):
        pointer = f'<a href="#screenshot-{number}">Screenshot</a>'
    else:
        pointer = '<span class="muted">No screenshot</span>'
    observed = f" {marked(check['caption'], link)}" if check.get("caption") else ""
    return (
        f'<li id="check-{number}"><p>{word(check["result"], "label")}</p>'
        f'<p class="criterion">{marked(check["criterion"], link)}</p>'
        f"{paragraphs(check['did'], link, trail=observed)}"
        f'<p class="small">{pointer}</p></li>')


def _card(number: int, check: dict, review: Review, latest: Round) -> str:
    screenshot = check["screenshot"]
    if (latest.folder / screenshot).is_file():
        source = quote(f"{latest.folder.relative_to(review.work).as_posix()}/{screenshot}")
        alt = f"Screenshot {number}: {prose.plain_text(check['criterion'])}"
        shown = f"Check {number}, {check['result']}: {prose.plain_text(check['criterion'])}"
        if check.get("caption"):
            shown += f" — {prose.plain_text(check['caption'])}"
        image = (
            f'<a class="shot" href="{esc(source)}" data-caption="{esc(shown)}">'
            f'<img src="{esc(source)}" alt="{esc(alt)}" loading="lazy"></a>')
    else:
        image = f'<p class="missing">Image not found: {esc(screenshot)}</p>'
    return f'<li id="screenshot-{number}"><figure>{image}<figcaption>Check {number}</figcaption></figure></li>'


VIEWER = (
    '<dialog class="viewer" aria-label="QA screenshot">'
    '<p class="viewer-caption"></p>'
    '<p class="viewer-controls"><button type="button" class="viewer-previous">Previous</button>'
    '<span class="viewer-count"></span>'
    '<button type="button" class="viewer-next">Next</button>'
    '<button type="button" class="viewer-close">Close</button></p></dialog>')

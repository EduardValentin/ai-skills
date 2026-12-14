"""The QA result: verdict, summary, and one entry per check with its screenshot beside it."""

from __future__ import annotations

import struct
from pathlib import Path
from urllib.parse import quote

from ..loading import Review, Round, Shown
from .. import prose
from .common import esc, marked, paragraphs, quiet_line, word

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def qa(review: Review, link) -> str:
    latest = review.latest
    report = latest.qa if latest is not None else None
    if latest is not None and "qa" in latest.broken:
        return quiet_line("The QA result is being corrected.")
    if report is None:
        return quiet_line("QA is still running." if review.review.get("qa") else "QA did not run.")
    checks = list(enumerate(report["checks"], 1))
    screenshots = [_screenshot(number, check, review, latest) for number, check in checks]
    entries = [_entry(number, check, shot, review, link) for (number, check), shot in zip(checks, screenshots)]
    body = [
        f'<p class="qa-verdict">{word(report["verdict"], "label")}</p>',
        f"<p>{marked(report['summary'], link)}</p>",
        f'<ol class="checks">{"".join(entries)}</ol>',
    ]
    if any(thumbnail for thumbnail, _ in screenshots):
        body.append(VIEWER)
    return "".join(body)


def _entry(number: int, check: dict, screenshot: tuple[str, str], review: Review, link) -> str:
    thumbnail, note = screenshot
    observed = f" {marked(check['caption'], link)}" if check.get("caption") else ""
    text = (
        f'<div class="check-text"><p>{word(check["result"], "label")}</p>'
        f'<p class="criterion">{marked(check["criterion"], link)}</p>'
        f'<div class="observed">{paragraphs(check["did"], link, trail=observed)}</div>'
        f"{_covered(review.covering_findings(number), link)}{note}</div>")
    classes = "check with-thumb" if thumbnail else "check"
    return f'<li id="check-{number}"><div class="{classes}">{text}{thumbnail}</div></li>'


def _screenshot(number: int, check: dict, review: Review, latest: Round) -> tuple[str, str]:
    screenshot = check.get("screenshot")
    if not screenshot:
        return "", '<p class="small muted">No screenshot</p>'
    path = latest.folder / screenshot
    if not path.is_file():
        return "", f'<p class="small muted missing">Screenshot not found: {esc(Path(screenshot).name)}</p>'
    source = esc(quote(f"{latest.folder.relative_to(review.work).as_posix()}/{screenshot}"))
    alt = f"Check {number}: {prose.plain_text(check.get('caption') or check['criterion'])}"
    size = _png_size(path)
    dimensions = f' width="{size[0]}" height="{size[1]}"' if size else ""
    thumbnail = (
        f'<figure class="thumb"><a class="shot" href="{source}">'
        f'<img src="{source}" alt="{esc(alt)}"{dimensions} loading="lazy"><span>Screenshot</span></a></figure>')
    return thumbnail, ""


def _png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as image:
            header = image.read(24)
    except OSError:
        return None
    if len(header) < 24 or not header.startswith(PNG_SIGNATURE) or header[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", header[16:24])


def _covered(covering: list[Shown], link) -> str:
    if not covering:
        return ""
    names = [
        f'<a href="#{esc(s.anchor)}">finding {esc(s.finding["id"])}</a>, {marked(s.finding["title"], link)}'
        for s in covering]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + ", and " + names[-1]
    return f'<p class="covered">Covered by {listed}.</p>'


VIEWER = (
    '<dialog class="viewer" aria-labelledby="viewer-criterion">'
    '<div class="viewer-stage"><p class="viewer-missing" hidden></p></div>'
    '<div class="viewer-side">'
    '<div class="viewer-top"><output class="viewer-count"></output>'
    '<button type="button" class="viewer-close">Close</button></div>'
    '<div class="viewer-evidence">'
    '<p class="viewer-check"></p>'
    '<h2 class="viewer-criterion" id="viewer-criterion"></h2>'
    '<div class="viewer-observed"></div>'
    '<p class="viewer-covered covered" hidden></p>'
    '<p class="viewer-open"><a target="_blank">Open image</a></p></div>'
    '<div class="viewer-steps"><button type="button" class="viewer-previous">← Previous</button>'
    '<button type="button" class="viewer-next">Next →</button></div>'
    "</div></dialog>")

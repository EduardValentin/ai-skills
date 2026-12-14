"""The QA result: verdict, summary, one entry per check, and a row of screenshot cards."""

from urllib.parse import quote

from ..loading import Review, Round
from .common import esc, marked, word


def qa(review: Review, link) -> str:
    latest = review.latest
    report = latest.qa if latest is not None else None
    if report is None:
        return '<p class="quiet-line">QA did not run.</p>'
    entries, cards = [], []
    for number, check in enumerate(report["checks"], 1):
        entries.append(_entry(number, check, link))
        if check.get("screenshot"):
            cards.append(_card(number, check, review, latest, link))
    body = [
        f'<p class="qa-verdict">{word(report["verdict"], "label")}</p>',
        f"<p>{marked(report['summary'], link)}</p>",
        f'<ol class="checks">{"".join(entries)}</ol>',
    ]
    if cards:
        body.append(
            '<div class="carousel" role="region" aria-label="QA screenshots" tabindex="0">'
            f'<ul>{"".join(cards)}</ul></div>')
    return "".join(body)


def _entry(number: int, check: dict, link) -> str:
    if check.get("screenshot"):
        pointer = f'<a href="#screenshot-{number}">Screenshot {number}</a>'
    else:
        reason = f" · {marked(check['caption'], link)}" if check.get("caption") else ""
        pointer = f'<span class="muted">No screenshot{reason}</span>'
    return (
        f'<li><p>{word(check["result"], "label")}</p>'
        f'<p class="criterion">{esc(check["criterion"])}</p>'
        f"<p>{marked(check['did'], link)}</p>"
        f'<p class="small">{pointer}</p></li>')


def _card(number: int, check: dict, review: Review, latest: Round, link) -> str:
    screenshot = check["screenshot"]
    if (latest.folder / screenshot).is_file():
        source = quote(f"{latest.folder.relative_to(review.work).as_posix()}/{screenshot}")
        alt = f"Screenshot {number}: {check['criterion']}"
        image = f'<img src="{esc(source)}" alt="{esc(alt)}" loading="lazy">'
    else:
        image = f'<p class="missing">Image not found: {esc(screenshot)}</p>'
    caption = f'{number} · {word(check["result"])} · {marked(check.get("caption") or "", link)}'
    return f'<li id="screenshot-{number}"><figure>{image}<figcaption>{caption}</figcaption></figure></li>'

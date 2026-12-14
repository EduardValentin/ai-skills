"""The agent's findings and the owner's findings, drawn with one finding markup."""

from __future__ import annotations

from ..loading import Review, Shown
from .common import code_ref, esc, marked, paragraphs, quiet_line, word

PARTS = (("problem", "Problem"), ("introducedBy", "Introduced by"), ("evidence", "Evidence"), ("fix", "Fix"))


def findings(review: Review, link) -> str | None:
    latest = review.latest
    if latest is not None and "findings" in latest.broken:
        return quiet_line("The findings are being corrected.")
    if latest is None or latest.findings is None:
        return None
    body = [finding(shown, review, link) for shown in review.current_findings("agent")]
    standing, standing_count = _earlier(review, "standing", link)
    if standing_count:
        body.append(f'<div class="group standing"><h3>Posted earlier and still standing</h3>{standing}</div>')
    resolved, resolved_count = _earlier(review, "resolved", link)
    if resolved_count:
        summary = f"<summary>Resolved ({resolved_count})</summary>"
        body.append(f'<details class="group resolved">{summary}{resolved}</details>')
    return "".join(body)


def _earlier(review: Review, state: str, link) -> tuple[str, int]:
    shown = review.earlier_findings(state)
    not_shown = review.earlier_not_shown(state)
    articles = [finding(s, review, link) for s in shown]
    lines = [quiet_line(f"{e['id']}, from round {e['round']}, is in that round's own files.") for e in not_shown]
    return "".join(articles + lines), len(shown) + len(not_shown)


def owner_findings(review: Review, link) -> str | None:
    shown = review.current_findings("owner")
    return "".join(finding(s, review, link) for s in shown) or None


def finding(shown: Shown, review: Review, link) -> str:
    data = shown.finding
    parts = []
    if data.get("related"):
        parts.append(_related(data["related"], review, link))
    is_nit = shown.severity == "nit" and data.get("note")
    parts.append(_nit_line(shown, link) if is_nit else _full(shown, link))
    if data.get("objection"):
        objection = marked(data["objection"], link)
        parts.append(f'<p class="objection"><span class="label">The judge’s objection</span> {objection}</p>')
    classes = "finding nit" if is_nit else "finding"
    return f'<article class="{classes}" id="{esc(shown.anchor)}">{"".join(parts)}</article>'


def _label(shown: Shown) -> str:
    return f'{word(shown.severity, "severity")} · {esc(shown.finding["id"])}'


def _full(shown: Shown, link) -> str:
    data = shown.finding
    location = code_ref(data["location"], link) if data.get("location") else "The whole pull request"
    parts = [f'<p class="label">{_label(shown)}</p>', f"<h3>{marked(data['title'], link)}</h3>", f'<p class="location">{location}</p>']
    if data.get("note"):
        parts.append(paragraphs(data["note"], link))
    rows = "".join(
        f"<dt>{name}</dt><dd>{marked(data[key], link)}</dd>" for key, name in PARTS if data.get(key))
    if rows:
        parts.append(f'<dl class="parts">{rows}</dl>')
    return "".join(parts)


def _nit_line(shown: Shown, link) -> str:
    data = shown.finding
    location = f"{code_ref(data['location'], link)} — " if data.get("location") else ""
    return paragraphs(data["note"], link, lead=f'<span class="label">{_label(shown)}</span> {location}')


def _related(related: dict, review: Review, link) -> str:
    anchor = review.anchor_of(related["to"])
    target = esc(related["to"])
    pointer = f'<a href="#{esc(anchor)}">See {target}</a>' if anchor else f"({target})"
    return f'<p class="related">{marked(related["how"], link)} {pointer}</p>'

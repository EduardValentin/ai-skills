"""The agent's findings and the owner's findings, drawn with one finding markup."""

from ..loading import Review, Shown
from .common import code_ref, esc, marked, paragraphs, word

PARTS = (("problem", "Problem"), ("introducedBy", "Introduced by"), ("evidence", "Evidence"), ("fix", "Fix"))


def findings(review: Review, link) -> str | None:
    latest = review.latest
    if latest is None or latest.findings is None:
        return None
    body = [finding(shown, review, link) for shown in review.current_findings("agent")]
    standing = review.earlier_findings("standing")
    if standing:
        articles = "".join(finding(shown, review, link) for shown in standing)
        body.append(f'<div class="group standing"><h3>Posted earlier and still standing</h3>{articles}</div>')
    resolved = review.earlier_findings("resolved")
    if resolved:
        articles = "".join(finding(shown, review, link) for shown in resolved)
        body.append(f'<details class="group resolved"><summary>Resolved ({len(resolved)})</summary>{articles}</details>')
    return "".join(body)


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
    parts = [f'<p class="label">{_label(shown)}</p>', f"<h3>{esc(data['title'])}</h3>", f'<p class="location">{location}</p>']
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

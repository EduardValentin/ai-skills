"""The header with the verdict and counts, and the reading map."""

from __future__ import annotations

from ..loading import SEVERITY_ORDER, Review
from .common import code_ref, esc, marked, paragraphs, quiet_line, word


def header(review: Review, link) -> str:
    parts = [f"<h1>{esc(review.review['pr']['title'])}</h1>"]
    latest = review.latest
    if latest is not None and latest.findings is not None:
        proposed = latest.findings["verdict"]
        decided = review.decision(latest.n, "verdict")
        if decided:
            parts.append(f'<p class="verdict">Verdict: {word(decided["value"])}</p>')
        else:
            parts.append(f'<p class="verdict">Proposed verdict: {word(proposed["value"])}</p>')
        if not decided or decided["value"] == proposed["value"]:
            parts.append(f'<p class="verdict-reason">{marked(proposed["reason"], link)}</p>')
    meta = [item for item in (_counts(review), _drafts(review)) if item]
    if meta:
        parts.append(f'<p class="meta">{" · ".join(meta)}</p>')
    return f'<header class="masthead">{"".join(parts)}</header>'


def _drafts(review: Review) -> str:
    latest = review.latest
    if latest is None or not (latest.folder / "drafts.md").is_file():
        return ""
    drafts = f"{latest.folder.relative_to(review.work).as_posix()}/drafts.md"
    return f'<a href="{esc(drafts)}">Drafted comments</a>'


def _counts(review: Review) -> str:
    shown = review.current_findings("agent") + review.current_findings("owner")
    totals = [(severity, sum(s.severity == severity for s in shown)) for severity in SEVERITY_ORDER]
    return " · ".join(word(f"{count} {severity}", "count attention" if severity != "nit" else "count")
                      for severity, count in totals if count)


def reading_map(review: Review, link) -> str | None:
    latest = review.latest
    if latest is not None and "reading-map" in latest.broken:
        return quiet_line("The reading map is being corrected.")
    if latest is None or latest.reading_map is None:
        return None
    files = "".join(
        f"<li>{code_ref(entry['ref'], link)}{paragraphs(entry['summary'], link)}</li>"
        for entry in latest.reading_map["files"])
    body = f'<ol class="reading">{files}</ol>'
    appendix = latest.reading_map["appendix"]
    if appendix:
        items = "".join(
            f"<li><h4>{esc(entry['title'])}</h4>{paragraphs(entry['text'], link)}</li>" for entry in appendix)
        body += f'<h3 class="label">Appendix</h3><ol class="reading appendix">{items}</ol>'
    return body

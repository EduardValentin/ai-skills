"""The header with the verdict and counts, and the reading guide."""

from __future__ import annotations

from .. import prose
from ..loading import SEVERITY_ORDER, Review, Shown
from ..refs import Ref, parse_ref
from .common import code_ref, esc, marked, paragraphs, quiet_line, word

DIFF_TAGS = {" ": "span", "+": "ins", "-": "del"}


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


def reading_guide(review: Review, link) -> str | None:
    latest = review.latest
    if latest is not None and "reading-guide" in latest.broken:
        return quiet_line("The reading guide is being corrected.")
    if latest is None or latest.reading_guide is None:
        return None
    shown = review.current_findings("agent") + review.current_findings("owner")
    items = "".join(_guide_item(item, shown, link) for item in latest.reading_guide["items"])
    body = f'<ol class="reading guide">{items}</ol>'
    appendix = latest.reading_guide["appendix"]
    if appendix:
        terms = review.term_anchors()
        entries = "".join(
            f"<li{_term_id(entry, terms)}><h4>{esc(entry['title'])}</h4>{_entry_text(entry, link)}</li>"
            for entry in appendix)
        body += f'<h3 class="label">Appendix</h3><ol class="reading appendix">{entries}</ol>'
    return body


def _term_id(entry: dict, terms: dict[str, str]) -> str:
    anchor = terms.get(entry.get("term"))
    return f' id="{esc(anchor)}"' if anchor else ""


def _entry_text(entry: dict, link) -> str:
    return paragraphs(entry["text"], link, names=link.anchor.without(entry.get("term")))


def _guide_item(item: dict, shown: list[Shown], link) -> str:
    excerpts = "".join(_excerpt(entry, shown, link) for entry in item["excerpts"])
    return f"<li><details open><summary><h3>{marked(item['title'], link)}</h3></summary>{excerpts}</details></li>"


def _excerpt(entry: dict, shown: list[Shown], link) -> str:
    file = f'<p class="diff-file">{code_ref(entry["ref"], link, full_path=True)}</p>'
    explanation = f"<figcaption>{marked(entry['explanation'], link)}</figcaption>"
    body = f"{file}{_findings_on(entry, shown)}{_diff(entry.get('diff'), link)}"
    return f'<figure class="excerpt"><div class="diff">{body}</div>{explanation}</figure>'


def _findings_on(entry: dict, shown: list[Shown]) -> str:
    """The findings that would change the excerpt's code: those the guide names and those that point into its lines."""
    named = entry.get("findings", [])
    excerpt = None if entry.get("side") == "base" else parse_ref(entry["ref"])
    links = [
        f'<a href="#{esc(s.anchor)}" title="{esc(prose.plain_text(s.finding["title"]))}">{esc(s.finding["id"])}</a>'
        for s in shown
        if s.finding["id"] in named or (excerpt and any(_overlap(excerpt, ref) for ref in _refs_of(s.finding)))]
    return f'<p class="diff-findings">Findings on this code: {", ".join(links)}</p>' if links else ""


def _refs_of(finding: dict) -> list[Ref]:
    location = [parse_ref(finding["location"])] if finding.get("location") else []
    return location + [ref for value in finding.values() if isinstance(value, str) for ref in prose.refs_in(value)]


def _overlap(a: Ref, b: Ref) -> bool:
    return a.path == b.path and a.line <= (b.end_line or b.line) and b.line <= (a.end_line or a.line)


def _diff(excerpt, link) -> str:
    if excerpt is None:
        return quiet_line("The diff could not be read from the repository.")
    rows = [f'<span class="hunk">{esc(excerpt.header)}</span>']
    rows += [f"<{DIFF_TAGS[line.mark]}>{prose.code_to_html(line.mark + line.text, link.anchor)}</{DIFF_TAGS[line.mark]}>"
             for line in excerpt.lines]
    return f'<pre role="group" aria-label="Diff" tabindex="0"><code>{"".join(rows)}</code></pre>'

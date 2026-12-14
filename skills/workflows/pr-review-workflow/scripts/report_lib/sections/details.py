"""Details: every mechanical fact about the review, placed last and kept quiet."""

from __future__ import annotations

from ..loading import Review
from .common import bullet_list, esc, marked, per_round, with_ids_linked


def details(review: Review, link) -> str:
    data = review.review
    pr = data["pr"]
    facts = [("Pull request", f'#{esc(pr["number"])} · {_web_link(pr["url"])}')]
    for r in data["rounds"]:
        facts.append((f"Round {r['n']} head", esc(r["head"])))
        facts.append((f"Round {r['n']} base", esc(r["base"])))
    body = [_facts(facts)]
    latest = review.latest
    if latest is not None and latest.qa is not None and latest.qa.get("environment"):
        body.append("<h3>QA environment</h3>" + _facts([(name, esc(value)) for name, value in latest.qa["environment"].items()]))
    skipped = [(r["n"], esc(path)) for r in data["rounds"] for path in r["skipped"]]
    body.append(bullet_list("Skipped files", per_round(skipped)))
    judged = [
        (r.n, _judgement(j, link)) for r in review.rounds if r.findings is not None for j in r.findings["judgement"]]
    body.append(bullet_list("Judging record", per_round(judged)))
    dropped = [(n, f"{esc(f['id'])} · {marked(f['title'], link)}") for n, f in review.dropped_findings()]
    body.append(bullet_list("Dropped findings", per_round(dropped)))
    body += [
        f"<p>Round {r.n} was written before this report existed and is not shown.</p>"
        for r in review.rounds if r.old_format]
    return "".join(body)


def _judgement(entry: dict, link) -> str:
    decided = f"{entry['outcome'].capitalize()} the proposal to {entry['action']}"
    return f"{esc(decided)} {with_ids_linked(entry['target'], link)}: {marked(entry['reason'], link)}"


def _web_link(url: str) -> str:
    if url.startswith(("http://", "https://")):
        return f'<a href="{esc(url)}">{esc(url)}</a>'
    return esc(url)


def _facts(rows: list[tuple[str, str]]) -> str:
    cells = "".join(f"<dt>{esc(name)}</dt><dd>{value}</dd>" for name, value in rows)
    return f'<dl class="facts">{cells}</dl>'

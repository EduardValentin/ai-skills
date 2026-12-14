"""The owner's questions with their answers, the latest round first and earlier rounds folded."""

from __future__ import annotations

from ..loading import Review
from .common import marked, paragraphs, quiet_line


def questions(review: Review, link) -> str | None:
    latest = review.latest
    current = _owner_questions(latest.answers) if latest is not None else []
    earlier = [
        (r.n, asked) for r in reversed(review.rounds)
        if r is not latest and (asked := _owner_questions(r.answers))
    ]
    being_corrected = latest is not None and "answers" in latest.broken
    if not current and not earlier and not being_corrected:
        return None
    body = [quiet_line("The answers are being corrected.")] if being_corrected else []
    body += [_question(q, f"Question {n}", link, anchor=f"q{n}") for n, q in enumerate(current, 1)]
    for n, asked in earlier:
        articles = "".join(_question(q, f"Question {i}", link) for i, q in enumerate(asked, 1))
        noun = "question" if len(asked) == 1 else "questions"
        body.append(f'<details class="earlier-round"><summary>Round {n} ({len(asked)} {noun})</summary>{articles}</details>')
    return "".join(body)


def _owner_questions(answers: dict | None) -> list[dict]:
    if answers is None:
        return []
    return [q for q in answers["questions"] if q["from"] == "owner"]


def _question(question: dict, label: str, link, anchor: str | None = None, level: int = 3) -> str:
    parts = [
        f'<p class="label">{label}</p>',
        f"<h{level}>{marked(question['question'], link)}</h{level}>",
        f'<p class="answer">{marked(question["lead"], link)}</p>',
        *(paragraphs(paragraph, link) for paragraph in question["body"]),
    ]
    if question["points"]:
        parts.append("<ul>" + "".join(f"<li>{marked(p, link)}</li>" for p in question["points"]) + "</ul>")
    follow_ups = [q for q in question["followUps"] if q["from"] == "owner"]
    if follow_ups:
        parent = label.rsplit(" ", 1)[-1]
        items = "".join(
            f"<li>{_question(q, _follow_up_label(parent, i, len(follow_ups)), link, level=level + 1)}</li>"
            for i, q in enumerate(follow_ups, 1)
        )
        parts.append(f'<ol class="follow-ups">{items}</ol>')
    identity = f' id="{anchor}"' if anchor else ""
    return f'<article class="question"{identity}>{"".join(parts)}</article>'


def _follow_up_label(parent: str, position: int, count: int) -> str:
    return f"Follow-up to {parent}" if count == 1 else f"Follow-up to {parent} · {position}"

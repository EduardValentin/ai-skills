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
    body += [_question(q, 3, link) for q in current]
    for n, asked in earlier:
        articles = "".join(_question(q, 3, link) for q in asked)
        noun = "question" if len(asked) == 1 else "questions"
        body.append(f'<details class="earlier-round"><summary>Round {n} ({len(asked)} {noun})</summary>{articles}</details>')
    return "".join(body)


def _owner_questions(answers: dict | None) -> list[dict]:
    if answers is None:
        return []
    return [q for q in answers["questions"] if q["from"] == "owner"]


def _question(question: dict, level: int, link) -> str:
    label = "Question" if level == 3 else "Follow-up"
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
        items = "".join(f"<li>{_question(q, level + 1, link)}</li>" for q in follow_ups)
        parts.append(f'<ol class="follow-ups">{items}</ol>')
    return f'<article class="question">{"".join(parts)}</article>'

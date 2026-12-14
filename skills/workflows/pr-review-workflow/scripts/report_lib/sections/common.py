"""Markup shared by every section: escaping, prose, code references and attention words."""

import html

from .. import prose
from ..refs import parse_ref

ATTENTION = {"blocking", "should fix", "request changes", "BUGS FOUND", "QA cannot proceed", "failed"}


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def marked(text: str, link) -> str:
    return prose.to_html(text, link)


def word(value: str, kind: str = "") -> str:
    classes = " ".join(c for c in (kind, "attention" if value in ATTENTION else "") if c)
    return f'<span class="{classes}">{esc(value)}</span>' if classes else f"<span>{esc(value)}</span>"


def code_ref(location: str, link) -> str:
    ref = parse_ref(location)
    lines = f"{ref.line}-{ref.end_line}" if ref.end_line else str(ref.line)
    return f'<a class="ref" href="{esc(link(ref))}" title="{esc(f"{ref.path}:{lines}")}">{esc(ref.text)}</a>'


def per_round(entries: list[tuple[int, str]]) -> list[str]:
    rounds = {n for n, _ in entries}
    return [f"Round {n}: {item}" if len(rounds) > 1 else item for n, item in entries]


def bullet_list(heading: str, items: list[str]) -> str:
    if not items:
        return ""
    rows = "".join(f"<li>{item}</li>" for item in items)
    return f"<h3>{esc(heading)}</h3><ul>{rows}</ul>"

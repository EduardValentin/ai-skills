"""Markup shared by every section: escaping, prose, code references and attention words."""

from __future__ import annotations

import html
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from .. import prose
from ..loading import Review
from ..refs import Ref, parse_ref, vscode_url

QA_CHECK = "QA check "
ATTENTION = {"blocking", "should fix", "request changes", "BUGS FOUND", "QA cannot proceed", "failed"}


@dataclass(frozen=True)
class Links:
    root: Path
    review: Review

    def __call__(self, ref: Ref) -> str:
        return vscode_url(self.root, ref)

    @cached_property
    def anchor(self) -> prose.Names:
        return prose.Names(self._id_anchor, self.review.term_anchors())

    def _id_anchor(self, name: str) -> str | None:
        if name.startswith(QA_CHECK):
            return self.review.check_anchor(int(name.removeprefix(QA_CHECK)))
        return self.review.anchor_of(name)


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def marked(text: str, link: Links) -> str:
    return prose.to_html(text, link, link.anchor)


def paragraphs(text: str, link: Links, lead: str = "", trail: str = "", names: prose.Names | None = None) -> str:
    names = names or link.anchor
    blocks = [
        (s.is_code, prose.code_block_html(s.text) if s.is_code else prose.inline_html(s.text, link, names))
        for s in prose.lenient_segments(text)]
    if lead:
        starts_with_prose = blocks and not blocks[0][0]
        blocks[:1] = [(False, lead + blocks[0][1])] if starts_with_prose else [(False, lead.rstrip()), *blocks[:1]]
    if trail:
        ends_with_prose = blocks and not blocks[-1][0]
        blocks[-1:] = [(False, blocks[-1][1] + trail)] if ends_with_prose else [*blocks[-1:], (False, trail.strip())]
    return "".join(markup if is_code else f"<p>{markup}</p>" for is_code, markup in blocks)


def quiet_line(text: str) -> str:
    return f'<p class="quiet-line">{esc(text)}</p>'


def with_ids_linked(text: str, link: Links) -> str:
    return prose.plain_to_html(text, link.anchor)


def word(value: str, kind: str = "") -> str:
    classes = " ".join(c for c in (kind, "attention" if value in ATTENTION else "") if c)
    return f'<span class="{classes}">{esc(value)}</span>' if classes else f"<span>{esc(value)}</span>"


def code_ref(location: str, link, full_path: bool = False) -> str:
    ref = parse_ref(location)
    text = ref.location if full_path else ref.text
    return f'<a class="ref" href="{esc(link(ref))}" title="{esc(ref.location)}">{esc(text)}</a>'


def per_round(entries: list[tuple[int, str]]) -> list[str]:
    rounds = {n for n, _ in entries}
    return [f"Round {n}: {item}" if len(rounds) > 1 else item for n, item in entries]


def bullet_list(heading: str, items: list[str]) -> str:
    if not items:
        return ""
    rows = "".join(f"<li>{item}</li>" for item in items)
    return f"<h3>{esc(heading)}</h3><ul>{rows}</ul>"

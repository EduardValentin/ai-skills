"""Prose: text that may hold only **bold**, `code`, [[code references]] and fenced code blocks.

Names the page can link to, such as finding ids and appendix terms, become links wherever they are mentioned.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Callable, Optional

from .refs import Ref, parse_ref

CODE_OR_REF = re.compile(r"`[^`\n]+`|\[\[(.+?)\]\]")
MARKUP = re.compile(r"`[^`\n]+`|\[\[(.+?)\]\]|\*\*(.+?)\*\*")
IN_PAGE_NAME = re.compile(r"\b(?:[FO][1-9]\d*|QA check [1-9]\d*)\b")
FENCE_OPEN = re.compile(r"```[A-Za-z0-9_+-]*")
FENCE_CLOSE = "```"
Anchors = Callable[[str], Optional[str]]
WORD = "[A-Za-z0-9_]"


class Names:
    """The names a text may link within the page: finding ids, QA checks and the appendix's terms."""

    def __init__(self, anchor_of: Anchors, terms: dict[str, str] | None = None):
        self._anchor_of, self._terms = anchor_of, dict(terms or {})
        longest_first = "|".join(re.escape(term) for term in sorted(self._terms, key=len, reverse=True))
        whole_terms = f"(?<!{WORD})(?:{longest_first})(?!{WORD})"
        self.term_pattern = re.compile(whole_terms) if self._terms else None
        self.pattern = re.compile(f"{whole_terms}|{IN_PAGE_NAME.pattern}") if self._terms else IN_PAGE_NAME

    def __call__(self, name: str) -> Optional[str]:
        return self._terms.get(name) or self._anchor_of(name)

    def without(self, term: str | None) -> Names:
        return Names(self._anchor_of, {name: anchor for name, anchor in self._terms.items() if name != term})


@dataclass(frozen=True)
class Segment:
    text: str
    is_code: bool = False


def segments(text: str) -> list[Segment]:
    lines = text.split("\n")
    found, prose_lines, index = [], [], 0
    while index < len(lines):
        if not FENCE_OPEN.fullmatch(lines[index]):
            prose_lines.append(lines[index])
            index += 1
            continue
        close = next((j for j in range(index + 1, len(lines)) if lines[j] == FENCE_CLOSE), None)
        if close is None:
            raise ValueError("has a ``` fence that is never closed")
        found += _prose_segment(prose_lines) + [Segment("\n".join(lines[index + 1:close]), is_code=True)]
        prose_lines, index = [], close + 1
    return found + _prose_segment(prose_lines)


def _prose_segment(lines: list[str]) -> list[Segment]:
    joined = "\n".join(lines)
    return [Segment(joined)] if joined.strip() else []


def lenient_segments(text: str) -> list[Segment]:
    try:
        return segments(text)
    except ValueError:
        return [Segment(text)]


def prose_only(text: str) -> str:
    return " ".join(s.text for s in lenient_segments(text) if not s.is_code)


def ref_tokens(text: str) -> list[str]:
    return [match[1] for match in CODE_OR_REF.finditer(prose_only(text)) if match[1] is not None]


def refs_in(text: str) -> list[Ref]:
    return [parse_ref(token) for token in ref_tokens(text)]


def word_count(text: str) -> int:
    single = CODE_OR_REF.sub(lambda match: " ref " if match[1] is not None else match[0], prose_only(text))
    return len(single.replace("**", " ").split())


def to_html(text: str, link: Callable[[Ref], str], anchors: Anchors | None = None) -> str:
    return "".join(
        code_block_html(s.text) if s.is_code else inline_html(s.text, link, anchors) for s in lenient_segments(text))


def plain_text(text: str) -> str:
    def unmarked(match):
        if match[2] is not None:
            return plain_text(match[2])
        return match[1] if match[1] is not None else match[0][1:-1]

    return MARKUP.sub(unmarked, text)


def code_block_html(code: str) -> str:
    return f'<pre role="group" aria-label="Code" tabindex="0"><code>{html.escape(code, quote=False)}</code></pre>'


def inline_html(text: str, link: Callable[[Ref], str], anchors: Anchors | None = None) -> str:
    parts, position = [], 0
    for match in MARKUP.finditer(text):
        parts.append(plain_to_html(text[position:match.start()], anchors))
        position = match.end()
        if match[2] is not None:
            parts.append(f"<strong>{inline_html(match[2], link, anchors)}</strong>")
        elif match[1] is not None:
            parts.append(_reference(match[1], match[0], link))
        else:
            parts.append(f"<code>{code_to_html(match[0][1:-1], anchors)}</code>")
    parts.append(plain_to_html(text[position:], anchors))
    return "".join(parts)


def plain_to_html(text: str, anchors: Anchors | None = None) -> str:
    if anchors is None:
        return html.escape(text, quote=False)
    return _with_names_linked(text, getattr(anchors, "pattern", IN_PAGE_NAME), anchors)


def code_to_html(code: str, anchors: Anchors | None = None) -> str:
    """Code links only the appendix's terms: an id inside code is the code's own text."""
    term_pattern = getattr(anchors, "term_pattern", None)
    if term_pattern is None:
        return html.escape(code, quote=False)
    return _with_names_linked(code, term_pattern, anchors)


def _with_names_linked(text: str, names: re.Pattern, anchors: Anchors) -> str:
    parts, position = [], 0
    for match in names.finditer(text):
        anchor = anchors(match[0])
        if anchor is None:
            continue
        parts.append(html.escape(text[position:match.start()], quote=False))
        parts.append(f'<a href="#{html.escape(anchor, quote=True)}">{html.escape(match[0], quote=False)}</a>')
        position = match.end()
    parts.append(html.escape(text[position:], quote=False))
    return "".join(parts)


def _reference(token: str, raw: str, link: Callable[[Ref], str]) -> str:
    try:
        ref = parse_ref(token)
    except ValueError:
        return html.escape(raw, quote=False)
    href, title = html.escape(link(ref), quote=True), html.escape(ref.location, quote=True)
    return f'<a href="{href}" title="{title}">{html.escape(ref.text, quote=False)}</a>'

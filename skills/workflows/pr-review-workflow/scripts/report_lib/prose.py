"""Prose: text that may hold only **bold**, `code` and [[code references]]."""

import html
import re
from typing import Callable

from .refs import Ref, parse_ref

CODE_OR_REF = re.compile(r"`[^`\n]+`|\[\[(.+?)\]\]")
MARKUP = re.compile(r"`[^`\n]+`|\[\[(.+?)\]\]|\*\*(.+?)\*\*")
IN_PAGE_NAME = re.compile(r"\b(?:[FO][1-9]\d*|QA check [1-9]\d*)\b")
Anchors = Callable[[str], str | None]


def ref_tokens(text: str) -> list[str]:
    return [match[1] for match in CODE_OR_REF.finditer(text) if match[1] is not None]


def refs_in(text: str) -> list[Ref]:
    return [parse_ref(token) for token in ref_tokens(text)]


def word_count(text: str) -> int:
    single = CODE_OR_REF.sub(lambda match: " ref " if match[1] is not None else match[0], text)
    return len(single.replace("**", " ").split())


def to_html(text: str, link: Callable[[Ref], str], anchors: Anchors | None = None) -> str:
    parts, position = [], 0
    for match in MARKUP.finditer(text):
        parts.append(plain_to_html(text[position:match.start()], anchors))
        position = match.end()
        if match[2] is not None:
            parts.append(f"<strong>{to_html(match[2], link, anchors)}</strong>")
        elif match[1] is not None:
            parts.append(_reference(match[1], match[0], link))
        else:
            parts.append(f"<code>{html.escape(match[0][1:-1], quote=False)}</code>")
    parts.append(plain_to_html(text[position:], anchors))
    return "".join(parts)


def plain_to_html(text: str, anchors: Anchors | None = None) -> str:
    if anchors is None:
        return html.escape(text, quote=False)
    parts, position = [], 0
    for match in IN_PAGE_NAME.finditer(text):
        anchor = anchors(match[0])
        if anchor is None:
            continue
        parts.append(html.escape(text[position:match.start()], quote=False))
        parts.append(f'<a href="#{html.escape(anchor, quote=True)}">{match[0]}</a>')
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

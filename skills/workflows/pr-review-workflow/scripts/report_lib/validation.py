"""Check a document against its kind's schema and the rules a schema cannot express."""

from __future__ import annotations

import re
from pathlib import Path

from . import prose, refs, schemas
from .schemas import Choice, Flag, Mapping, Nullable, Plain, Reference, Seq, Shape, Text, Whole

HASH = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{7,40}(?![0-9A-Za-z])")
CODE_AND_REFS = re.compile(r"`[^`\n]+`|\[\[.+?\]\]")
LINK = re.compile(r"\[[^\]]*\]\([^)]*\)")
BLOCK_START = re.compile(r"\s*(#{1,6}\s|[-*+]\s|>)")
NUMBERING = {"agent": (re.compile(r"F[1-9]\d*"), "F1, F2"), "owner": (re.compile(r"O[1-9]\d*"), "O1, O2")}
PARTS = ("problem", "introducedBy", "evidence", "fix")
BLOCK_LINES = 12
DECISION_VALUES = {"severity": schemas.SEVERITIES, "verdict": schemas.VERDICTS}
WITH_REFS = "only **bold**, `code` and [[path:line]] references are allowed"
WITHOUT_REFS = "only **bold** and `code` are allowed"


def validate(kind: str, document: object, base_dir: Path | None = None) -> list[str]:
    return _Walker(base_dir).run(schemas.SCHEMAS[kind], document)


def _join(parent: str, key: str) -> str:
    return f"{parent}.{key}" if parent else key


class _Walker:
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.problems = []

    def run(self, schema, document):
        self.check(schema, document, "")
        return self.problems

    def add(self, path, message):
        self.problems.append(f"{path or 'document'}: {message}")

    def check(self, spec, value, path):
        getattr(self, f"_{type(spec).__name__.lower()}")(spec, value, path)

    def _plain(self, spec, value, path):
        if not isinstance(value, str):
            self.add(path, "must be a string")
        elif not value.strip() and not spec.allow_empty:
            self.add(path, "must not be empty")

    def _whole(self, spec, value, path):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            self.add(path, "must be a whole number")

    def _flag(self, spec, value, path):
        if not isinstance(value, bool):
            self.add(path, "must be true or false")

    def _choice(self, spec, value, path):
        if value not in spec.options:
            self.add(path, f"must be one of: {', '.join(spec.options)}")

    def _nullable(self, spec, value, path):
        if value is not None:
            self.check(spec.inner, value, path)

    def _reference(self, spec, value, path):
        if not isinstance(value, str):
            self.add(path, "must be a code reference such as src/a.ts:12")
            return
        try:
            refs.parse_ref(value)
        except ValueError as error:
            self.add(path, str(error))

    def _mapping(self, spec, value, path):
        if not isinstance(value, dict):
            self.add(path, "must be an object")
            return
        for key, item in value.items():
            if not isinstance(item, str):
                self.add(_join(path, key), "must be a string")

    def _seq(self, spec, value, path):
        if not isinstance(value, list):
            self.add(path, "must be a list")
            return
        if len(value) < spec.min or (spec.max is not None and len(value) > spec.max):
            high = "or more" if spec.max is None else f"to {spec.max}"
            self.add(path, f"must have {spec.min} {high} items, found {len(value)}")
        for index, item in enumerate(value):
            self.check(spec.item, item, f"{path}[{index}]")

    def _shape(self, spec, value, path):
        if not isinstance(value, dict):
            self.add(path, "must be an object")
            return
        for key in value:
            if key not in spec.fields:
                self.add(_join(path, key), "unknown field")
        for key, field_spec in spec.fields.items():
            if value.get(key) is None and key in spec.optional:
                continue
            if key not in value:
                self.add(_join(path, key), "required")
            else:
                self.check(field_spec, value[key], _join(path, key))
        if spec.rule:
            getattr(self, "rule_" + spec.rule.replace("-", "_"))(value, path)

    def _text(self, spec, value, path):
        if not isinstance(value, str):
            self.add(path, "must be text")
            return
        if not value.strip():
            self.add(path, "must not be empty")
            return
        try:
            parts = prose.segments(value)
        except ValueError as error:
            self.add(path, str(error))
            return
        blocks = [part.text for part in parts if part.is_code]
        if blocks and not spec.blocks:
            self.add(path, "a code block is not allowed here; this field is a single line")
            return
        for block in blocks:
            lines = block.count("\n") + 1
            if lines > BLOCK_LINES:
                self.add(path, f"a code block has {lines} lines, the limit is {BLOCK_LINES}")
        text = " ".join(part.text for part in parts if not part.is_code)
        words = prose.word_count(text)
        if spec.limit is not None and words > spec.limit:
            self.add(path, f"{words} words, the limit is {spec.limit}")
        self._markup(text, path, spec)
        bare = CODE_AND_REFS.sub(" ", text)
        for match in HASH.finditer(bare):
            run = match[0]
            if any(c.isdigit() for c in run) and any(c.isalpha() for c in run):
                self.add(path, f"looks like a commit hash ({run}); mechanical details belong in the Details section")
                break
        tokens = prose.ref_tokens(text)
        if tokens and not spec.refs:
            self.add(path, "code references are not allowed here; " + WITHOUT_REFS)
            return
        for token in tokens:
            try:
                refs.parse_ref(token)
            except ValueError as error:
                self.add(path, str(error))

    def _markup(self, value, path, spec):
        allowed = WITH_REFS if spec.refs else WITHOUT_REFS
        if "\n" in value:
            where = "has a line break outside a code block; " if spec.blocks else "must be a single line; "
            self.add(path, where + allowed)
            return
        residue = prose.MARKUP.sub(" ", value)
        if BLOCK_START.match(value) or LINK.search(CODE_AND_REFS.sub(" ", value)):
            self.add(path, "headings, lists, quotes and links are not allowed; " + allowed)
        elif any(mark in residue for mark in ("**", "`", "[[", "]]")):
            self.add(path, "has unclosed markup; " + allowed)

    def rule_finding(self, value, path):
        severity, source = value.get("severity"), value.get("source")
        if source in NUMBERING:
            pattern, example = NUMBERING[source]
            if isinstance(value.get("id"), str) and not pattern.fullmatch(value["id"]):
                self.add(_join(path, "id"), f"an {source} finding is numbered {example}, ...")
        if severity == "nit":
            for part in PARTS:
                if value.get(part) is not None:
                    self.add(_join(path, part), "not allowed on a nit; a nit carries only a note")
            if value.get("note") is None:
                self.add(_join(path, "note"), "required for a nit")
        elif severity in ("blocking", "should fix"):
            for part in PARTS:
                if value.get(part) is None:
                    self.add(_join(path, part), "required unless the severity is nit")
            if value.get("note") is not None:
                self.add(_join(path, "note"), "only a nit carries a note")

    def rule_proposal(self, value, path):
        action, finding = value.get("action"), value.get("finding")
        if action == "add" and finding is None:
            self.add(_join(path, "finding"), "required when the action is add")
        elif action == "correct" and finding is None:
            self.add(_join(path, "finding"), "required when the action is correct: the finding as corrected")
        elif action == "withdraw" and finding is not None:
            self.add(_join(path, "finding"), "must be null when the action is withdraw")

    def rule_decision(self, value, path):
        options = DECISION_VALUES.get(value.get("kind"))
        if options is not None and value.get("value") not in options:
            self.add(_join(path, "value"), f"a {value['kind']} decision is one of: {', '.join(options)}")

    def rule_check(self, value, path):
        screenshot = value.get("screenshot")
        if not isinstance(screenshot, str):
            return
        where = _join(path, "screenshot")
        if screenshot.startswith("/") or ".." in Path(screenshot).parts:
            self.add(where, f"{screenshot} must be a path beside the JSON file")
        elif self.base_dir is not None and not (Path(self.base_dir) / screenshot).is_file():
            self.add(where, f"{screenshot} does not exist")
        if not value.get("caption"):
            self.add(_join(path, "caption"), "required when there is a screenshot")

    def rule_reading_guide(self, value, path):
        appendix = value.get("appendix")
        if not isinstance(appendix, list):
            return
        total = sum(
            prose.word_count(entry["text"])
            for entry in appendix
            if isinstance(entry, dict) and isinstance(entry.get("text"), str)
        )
        limit = schemas.LIMITS["appendix.total"]
        if total > limit:
            self.add("appendix", f"{total} words in total, the limit is {limit}")
        terms = [entry["term"] for entry in appendix if isinstance(entry, dict) and isinstance(entry.get("term"), str)]
        for term in sorted({term for term in terms if terms.count(term) > 1}):
            self.add("appendix", f"the term {term} has more than one entry")

    def rule_unique_findings(self, value, path):
        self._unique(_entries(value.get("findings"), "findings"))

    def rule_unique_proposals(self, value, path):
        self._unique(_entries(value.get("proposals"), "proposals"))

    def rule_unique_questions(self, value, path):
        entries = []
        for where, question in _items(value.get("questions"), "questions"):
            entries.append((where, question.get("id")))
            entries.extend((w, q.get("id")) for w, q in _items(question.get("followUps"), f"{where}.followUps"))
        self._unique(entries)

    def _unique(self, entries):
        seen = set()
        for where, identifier in entries:
            if not isinstance(identifier, str):
                continue
            if identifier in seen:
                self.add(f"{where}.id", f"duplicate id {identifier}")
            seen.add(identifier)


def _items(sequence, name):
    if not isinstance(sequence, list):
        return []
    return [(f"{name}[{index}]", item) for index, item in enumerate(sequence) if isinstance(item, dict)]


def _entries(sequence, name):
    return [(where, item.get("id")) for where, item in _items(sequence, name)]

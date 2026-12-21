"""One function per report section; each returns its markup, or None when the section is omitted."""

from .details import details
from .findings import findings, owner_findings
from .overview import header, reading_guide
from .qa import qa
from .questions import questions

__all__ = ["details", "findings", "header", "owner_findings", "qa", "questions", "reading_guide"]

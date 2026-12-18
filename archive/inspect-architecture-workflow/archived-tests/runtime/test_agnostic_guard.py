"""The generic scripts name no concrete tool or language."""

import re

from support import REPO_ROOT, SKILL_DIR

BANNED_WORDS = [
    "dependency-cruiser",
    "depcruise",
    "typescript",
    "tsconfig",
    "jdeps",
    "grimp",
    "madge",
    "knip",
    "eslint",
    "javascript",
    "python",
    "java",
    "golang",
    "lodash",
]

WORD_PATTERN = re.compile(
    "|".join(rf"\b{re.escape(word)}\b" for word in BANNED_WORDS),
    re.IGNORECASE,
)
LANGUAGE_EXTENSION = re.compile(
    r"\.(ts|tsx|js|jsx|mjs|cjs|py|java|kt|go|rb|cs|rs|php|swift|scala|cpp|hpp|c|h)\b"
)
STRING_LITERAL = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`")
IMPORT_LINE = re.compile(r"^\s*(import\b|export\b.*\bfrom\b|\}\s*from\b)|\bimport\(")
GENERIC_SCRIPTS = sorted(
    path for path in (SKILL_DIR / "scripts").rglob("*") if path.is_file() and "__pycache__" not in path.parts
)
LIB_SCRIPTS = sorted((SKILL_DIR / "scripts").rglob("*.mjs"))


def test_generic_scripts_name_no_tool_or_language():
    violations = [
        f"{path.relative_to(REPO_ROOT)}:{index}: {line.strip()}"
        for path in GENERIC_SCRIPTS
        for index, line in enumerate(path.read_text().splitlines(), start=1)
        if WORD_PATTERN.search(line)
    ]
    assert not violations, "tool or language name in a generic script:\n" + "\n".join(violations)


def test_command_messages_name_no_file_extension_of_a_language():
    violations = []
    for path in LIB_SCRIPTS:
        for index, line in enumerate(path.read_text().splitlines(), start=1):
            if IMPORT_LINE.search(line):
                continue
            for literal in STRING_LITERAL.findall(line):
                if LANGUAGE_EXTENSION.search(literal):
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{index}: {literal}")
    assert not violations, "language file extension in a command message:\n" + "\n".join(violations)

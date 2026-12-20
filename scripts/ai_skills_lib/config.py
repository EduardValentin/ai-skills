"""Command-line parsing for the AI skills CLI."""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate repository AI skills.")
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate")
    validation_targets = validate.add_subparsers(dest="target", required=True)
    for target in ("static", "conformance", "runtime", "ci-all"):
        validation_targets.add_parser(target)

    check_local_installs = commands.add_parser("check-local-installs")
    check_local_installs.add_argument("--harness", choices=("codex",), required=True)

    return parser

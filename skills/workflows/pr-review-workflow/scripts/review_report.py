#!/usr/bin/env python3
"""Validate the PR review report's JSON files and print an example of each kind."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_lib import schemas, validation  # noqa: E402


def fail(message):
    print(message, file=sys.stderr)
    return 2


def known_kind(kind):
    if kind in schemas.KINDS:
        return None
    return fail(f"unknown kind {kind}; choose one of: {', '.join(schemas.KINDS)}")


def command_validate(args):
    if (code := known_kind(args.kind)) is not None:
        return code
    try:
        document = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        return fail(f"cannot read {args.file}: {error}")
    except json.JSONDecodeError as error:
        return fail(f"{args.file} is not valid JSON: {error}")
    base_dir = Path(args.file).parent if args.files else None
    problems = validation.validate(args.kind, document, base_dir)
    print("\n".join(problems) if problems else "OK")
    return 1 if problems else 0


def command_example(args):
    if (code := known_kind(args.kind)) is not None:
        return code
    print(json.dumps(schemas.EXAMPLES[args.kind], indent=2))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="check one JSON file against its kind")
    check.add_argument("kind")
    check.add_argument("file")
    check.add_argument("--files", action="store_true", help="also require screenshots beside the file to exist")
    check.set_defaults(run=command_validate)
    example = commands.add_parser("example", help="print a valid example of one kind")
    example.add_argument("kind")
    example.set_defaults(run=command_example)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())

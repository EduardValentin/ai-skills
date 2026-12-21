#!/usr/bin/env python3
"""Validate, record and render the PR review report's JSON files."""

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_lib import loading, render, review_file, schemas, validation  # noqa: E402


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
    if args.kind == "reading-guide" and not problems:
        problems = guide_excerpt_problems(Path(args.file), document)
    print("\n".join(problems) if problems else "OK")
    return 1 if problems else 0


def guide_excerpt_problems(file, guide):
    """Check the excerpts against the diff of the round the file sits in; outside a work folder there is none."""
    folder = file.resolve().parent
    numbered = loading.ROUND_FOLDER.fullmatch(folder.name)
    try:
        review = loading.read_json(folder.parent / "review.json")
    except loading.LoadError:
        return []
    if not numbered or validation.validate("review", review):
        return []
    return loading.excerpt_problems(guide, loading.round_diff(folder.parent, review, int(numbered[1])))


def command_example(args):
    if (code := known_kind(args.kind)) is not None:
        return code
    print(json.dumps(schemas.EXAMPLES[args.kind], indent=2))
    return 0


def recording(action):
    try:
        action()
    except review_file.ReviewFileError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def command_init(args):
    return recording(lambda: review_file.init_review(
        Path(args.work), args.number, args.title, args.url, args.worktree, args.checkout, args.qa == "on"))


def command_round(args):
    return recording(lambda: review_file.add_round(Path(args.work), args.head, args.base, args.skipped))


def command_qa(args):
    return recording(lambda: review_file.set_qa(Path(args.work), args.state == "on"))


def command_decide(args):
    return recording(lambda: review_file.record_decision(Path(args.work), args.kind, args.finding, args.value))


def command_render(args):
    work = Path(args.work)
    try:
        review = loading.load(work)
        page = render.render_page(review)
    except loading.LoadError as error:
        return fail(str(error))
    except Exception as error:
        return fail(f"render could not build the page: {type(error).__name__}: {error}")
    target = work / "report.html"
    target.write_text(page, encoding="utf-8")
    print("\n".join([*review.problems, str(target)]))
    return 1 if review.problems else 0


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
    start = commands.add_parser("init", help="create review.json in a work folder")
    start.add_argument("work")
    start.add_argument("--number", type=int, required=True)
    for name in ("title", "url", "worktree", "checkout"):
        start.add_argument(f"--{name}", required=True)
    start.add_argument("--qa", choices=("on", "off"), required=True, help="whether QA runs in this review")
    start.set_defaults(run=command_init)
    new_round = commands.add_parser("round", help="record a new review round and create its folder")
    new_round.add_argument("work")
    new_round.add_argument("--head", required=True)
    new_round.add_argument("--base", required=True)
    new_round.add_argument("--skipped", nargs="*", default=[])
    new_round.set_defaults(run=command_round)
    switch = commands.add_parser("qa", help="record whether QA runs, after init")
    switch.add_argument("work")
    switch.add_argument("state", choices=("on", "off"))
    switch.set_defaults(run=command_qa)
    decide = commands.add_parser("decide", help="record an owner decision against the latest round")
    decide.add_argument("work")
    kinds = decide.add_subparsers(dest="kind", required=True)
    for kind, takes_finding, takes_value in (("drop", True, False), ("severity", True, True), ("verdict", False, True)):
        sub = kinds.add_parser(kind)
        sub.set_defaults(finding=None, value=None)
        if takes_finding:
            sub.add_argument("finding")
        if takes_value:
            sub.add_argument("value")
        sub.set_defaults(run=command_decide)
    draw = commands.add_parser("render", help="validate a work folder and write its report.html")
    draw.add_argument("work")
    draw.set_defaults(run=command_render)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())

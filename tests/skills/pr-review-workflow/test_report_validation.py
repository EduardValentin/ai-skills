"""The report script validates every JSON kind and renders prose safely."""

import copy
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / "skills" / "workflows" / "pr-review-workflow" / "scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))

from report_lib import prose, refs, schemas, validation  # noqa: E402


def findings_with(parts=True, **changes):
    doc = copy.deepcopy(schemas.EXAMPLES["findings"])
    finding = doc["findings"][0]
    finding.update(changes)
    if not parts:
        for key in ("problem", "introducedBy", "evidence", "fix"):
            finding.pop(key, None)
    return doc


def qa_with(**changes):
    doc = copy.deepcopy(schemas.EXAMPLES["qa"])
    doc["checks"][0].update(changes)
    return doc


def write(folder, name, document):
    path = folder / name
    path.write_text(json.dumps(document))
    return path


def run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "review_report.py"), *map(str, args)],
        capture_output=True,
        text=True,
    )


def test_every_example_is_valid():
    for kind in schemas.KINDS:
        assert validation.validate(kind, schemas.EXAMPLES[kind]) == [], kind


def test_a_finding_needs_all_four_parts_unless_it_is_a_nit():
    doc = findings_with(severity="should fix", fix=None)
    assert validation.validate("findings", doc) == ["findings[0].fix: required unless the severity is nit"]
    assert validation.validate("findings", findings_with(severity="nit", note="Rename it.", parts=False)) == []


def test_a_prose_field_over_its_limit_is_named_with_both_counts():
    doc = findings_with(problem="word " * 71)
    assert validation.validate("findings", doc) == ["findings[0].problem: 71 words, the limit is 70"]


def test_a_commit_hash_in_prose_is_rejected():
    doc = findings_with(evidence="Introduced in aa97917 by the rewrite.")
    assert validation.validate("findings", doc) == [
        "findings[0].evidence: looks like a commit hash (aa97917); mechanical details belong in the Details section"]


def test_a_malformed_reference_is_named():
    doc = findings_with(evidence="See [[src/a.ts]] for the guard.")
    assert validation.validate("findings", doc) == ["findings[0].evidence: reference src/a.ts has no line"]


def test_markup_other_than_bold_code_and_references_is_rejected():
    for text in ["# Heading", "- item", "[link](http://x)", "line one\nline two"]:
        assert validation.validate("findings", findings_with(problem=text)), text


def test_reference_urls_survive_awkward_paths():
    ref = refs.parse_ref("src/my file#1.ts:42-57|the guard")
    assert (ref.path, ref.line, ref.end_line, ref.label) == ("src/my file#1.ts", 42, 57, "the guard")
    assert refs.editor_url(Path("/work/tree"), ref) == "vscode://file/work/tree/src/my%20file%231.ts:42"


def test_java_opens_in_intellij_and_everything_else_in_vs_code():
    java = refs.parse_ref("src/main/My Store.java:7-9")
    assert refs.editor_url(Path("/work/tree"), java) == "idea://open?file=%2Fwork%2Ftree%2Fsrc%2Fmain%2FMy%20Store.java&line=7"
    assert refs.editor_url(Path("/work/tree"), refs.parse_ref("pom.xml:3")) == "vscode://file/work/tree/pom.xml:3"


def test_prose_is_escaped_before_it_is_marked_up():
    html = prose.to_html("<script>x</script> **bold** `a<b` [[src/a.ts:3]]", lambda ref: "vscode://x")
    assert html == ('&lt;script&gt;x&lt;/script&gt; <strong>bold</strong> <code>a&lt;b</code> '
                    '<a href="vscode://x" title="src/a.ts:3">a.ts:3</a>')


def test_finding_ids_and_qa_checks_link_only_where_an_anchor_exists():
    anchors = {"F1": "F1", "O2": "round-1-O2", "QA check 2": "check-2"}.get
    html = prose.to_html("F1, **O2**, QA check 2 and F9 but not `F1`, OF1 or QA check 7", lambda ref: "vscode://x", anchors)
    assert html == ('<a href="#F1">F1</a>, <strong><a href="#round-1-O2">O2</a></strong>, '
                    '<a href="#check-2">QA check 2</a> and F9 but not <code>F1</code>, OF1 or QA check 7')


def test_an_appendix_term_links_as_a_whole_word_in_prose_and_inside_code():
    names = prose.Names({"F1": "F1"}.get, {"log": "term-1", "log.info": "term-2"})
    html = prose.to_html("F1 calls log, never logger: `x = log.info(a<b)`", lambda ref: "vscode://x", names)
    assert html == ('<a href="#F1">F1</a> calls <a href="#term-1">log</a>, never logger: '
                    '<code>x = <a href="#term-2">log.info</a>(a&lt;b)</code>')


def test_code_links_appendix_terms_but_never_finding_ids():
    names = prose.Names({"F1": "F1"}.get, {"log": "term-1"})
    assert prose.code_to_html("+    log(F1)", names) == '+    <a href="#term-1">log</a>(F1)'
    assert prose.code_to_html("log(a<b)", {"F1": "F1"}.get) == "log(a&lt;b)"


def test_a_term_has_one_appendix_entry():
    doc = copy.deepcopy(schemas.EXAMPLES["reading-guide"])
    assert validation.validate("reading-guide", doc) == []
    doc["appendix"].append({"title": "The cache again", "term": "TokenCache", "text": "The same map."})
    assert validation.validate("reading-guide", doc) == ["appendix: the term TokenCache has more than one entry"]


def test_a_judgement_names_the_action_and_target_it_decided():
    doc = copy.deepcopy(schemas.EXAMPLES["findings"])
    del doc["judgement"][0]["target"]
    doc["judgement"][0]["action"] = "remove"
    assert validation.validate("findings", doc) == [
        "judgement[0].action: must be one of: withdraw, correct, add", "judgement[0].target: required"]


BLOCK = "Use this:\n```\nconst x = a <b> && `c` **d** [[src/a.ts:3]] F1;\n```\nThen rerun."


def test_a_code_block_renders_as_pre_with_its_contents_left_alone():
    html = prose.to_html(BLOCK, lambda ref: "vscode://x", {"F1": "F1"}.get)
    assert html == ('Use this:<pre role="group" aria-label="Code" tabindex="0"><code>const x = a &lt;b&gt; &amp;&amp; `c` **d** '
                    '[[src/a.ts:3]] F1;</code></pre>Then rerun.')


def test_a_code_block_is_not_counted_and_escapes_the_prose_rules():
    long_block = "Fix it:\n```\n" + "word aa97917 # heading [x](y) " * 30 + "\n```"
    assert prose.word_count(long_block) == 2
    assert validation.validate("findings", findings_with(fix=long_block)) == []


def test_a_code_block_has_at_most_twelve_lines():
    doc = findings_with(fix="Fix it:\n```\n" + "\n".join(["x"] * 13) + "\n```")
    assert validation.validate("findings", doc) == ["findings[0].fix: a code block has 13 lines, the limit is 12"]


def test_an_unclosed_fence_is_named():
    doc = findings_with(fix="Fix it:\n```\nx = 1")
    assert validation.validate("findings", doc) == ["findings[0].fix: has a ``` fence that is never closed"]


def test_a_code_block_in_a_one_line_field_is_named():
    doc = findings_with(title="Title\n```\nx\n```")
    assert validation.validate("findings", doc) == [
        "findings[0].title: a code block is not allowed here; this field is a single line"]


def test_a_line_break_outside_a_code_block_is_named():
    problems = validation.validate("findings", findings_with(fix="One line\nanother line"))
    assert len(problems) == 1 and problems[0].startswith("findings[0].fix: has a line break outside a code block")


def test_a_reference_counts_as_one_word():
    assert prose.word_count("See [[src/a.ts:3|the long label here]] and **now**") == 4


def test_a_missing_screenshot_is_named_when_a_base_dir_is_given(tmp_path):
    doc = qa_with(screenshot="qa/login.png")
    assert validation.validate("qa", doc, tmp_path) == ["checks[0].screenshot: qa/login.png does not exist"]
    assert validation.validate("qa", doc) == []


def test_ids_are_unique_and_match_their_source():
    assert validation.validate("findings", findings_with(id="O1", source="agent")) == [
        "findings[0].id: an agent finding is numbered F1, F2, ..."]


def test_a_decision_value_must_suit_its_kind():
    doc = copy.deepcopy(schemas.EXAMPLES["review"])
    doc["decisions"] += [
        {"round": 1, "kind": "severity", "finding": "F1", "value": "huge", "date": "2026-12-14"},
        {"round": 1, "kind": "verdict", "finding": None, "value": "ship it", "date": "2026-12-14"},
        {"round": 1, "kind": "drop", "finding": "F2", "value": None, "date": "2026-12-14"},
    ]
    assert validation.validate("review", doc) == [
        "decisions[1].value: a severity decision is one of: blocking, should fix, nit",
        "decisions[2].value: a verdict decision is one of: approve, request changes, comment",
    ]


def test_titles_questions_and_criteria_take_inline_markup_only():
    assert validation.validate("findings", findings_with(title="`refresh` skips **expiry**")) == []
    assert validation.validate("findings", findings_with(title="See [[src/a.ts:3]]")) == [
        "findings[0].title: code references are not allowed here; only **bold** and `code` are allowed"]
    answers = copy.deepcopy(schemas.EXAMPLES["answers"])
    answers["questions"][0]["question"] = "Why does `count()` decide?\nAnd why now?"
    assert validation.validate("answers", answers) == [
        "questions[0].question: must be a single line; only **bold** and `code` are allowed"]
    assert validation.validate("qa", qa_with(criterion="Runs:\n```\nx\n```")) == [
        "checks[0].criterion: a code block is not allowed here; this field is a single line"]


def test_unknown_fields_are_named():
    doc = findings_with(colour="red")
    assert validation.validate("findings", doc) == ["findings[0].colour: unknown field"]


def test_the_command_line_reports_and_exits(tmp_path):
    good, bad = write(tmp_path, "g.json", schemas.EXAMPLES["qa"]), write(tmp_path, "b.json", {"verdict": "FINE"})
    assert run("validate", "qa", good).returncode == 0 and run("validate", "qa", good).stdout.strip() == "OK"
    assert run("validate", "qa", bad).returncode == 1
    assert run("validate", "nope", good).returncode == 2
    assert json.loads(run("example", "findings").stdout) == schemas.EXAMPLES["findings"]


SAMPLE = Path(__file__).parent / "fixtures" / "sample-review"


def test_the_sample_review_is_valid():
    for path in sorted(SAMPLE.rglob("*.json")):
        kind = "review" if path.name == "review.json" else path.stem
        assert validation.validate(kind, json.loads(path.read_text()), path.parent) == [], path.name

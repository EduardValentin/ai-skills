"""The render command turns a work folder into one self-contained HTML page."""

import json
import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parents[3]
SKILL = REPO_ROOT / "skills" / "workflows" / "pr-review-workflow"
SCRIPTS = SKILL / "scripts"
SAMPLE = Path(__file__).parent / "fixtures" / "sample-review"
SAMPLE_PR_URL = "https://example.com/acme/tools/pull/9614"
SEVERITY_DECISION_ID = "F3"
SEVERITY_DECISION_VALUE = "should fix"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))

from report_lib import render as report_render  # noqa: E402

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
PROSE_INLINE = {"a", "code", "strong"}


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    def classes(self):
        return (self.attrs.get("class") or "").split()

    def elements(self):
        return [child for child in self.children if isinstance(child, Node)]

    def walk(self):
        yield self
        for child in self.elements():
            yield from child.walk()

    def ancestors(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def text(self, skip=None):
        if self.tag in ("style", "script") or (skip is not None and self is skip):
            return ""
        return "".join(c if isinstance(c, str) else c.text(skip) for c in self.children)

    def links(self):
        return [n.attrs["href"] for n in self.walk() if n.tag == "a" and "href" in n.attrs]


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = self.current = Node("#root", {}, None)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in VOID:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, attrs, self.current))

    def handle_endtag(self, tag):
        node = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data):
        self.current.children.append(data)


class Page:
    def __init__(self, markup):
        builder = TreeBuilder()
        builder.feed(markup)
        self.root = builder.root

    def all(self, tag):
        return [n for n in self.root.walk() if n.tag == tag]

    def by_id(self, identifier):
        return next(n for n in self.root.walk() if n.attrs.get("id") == identifier)

    def body(self):
        return self.all("body")[0]

    def sections(self):
        return [n.attrs for n in self.all("section") if n.attrs.get("id")]

    def contents_links(self):
        return self.all("nav")[0].links()

    def text_of(self, identifier):
        return self.by_id(identifier).text()

    def text_outside(self, identifier):
        return self.body().text(skip=self.by_id(identifier))

    def text_of_header(self):
        return self.all("header")[0].text()

    def script_text(self):
        return "".join(c for n in self.all("script") for c in n.children if isinstance(c, str))

    def code_links(self):
        return [href for href in self.root.links() if href.startswith(("vscode:", "idea:"))]

    def external_urls(self):
        values = [v for n in self.root.walk() for k, v in n.attrs.items() if k in ("href", "src") and v]
        return [v for v in values if v.startswith(("http://", "https://"))]

    def stylesheet_links(self):
        return [n for n in self.all("link") if "stylesheet" in (n.attrs.get("rel") or "")]

    def script_srcs(self):
        return [n.attrs["src"] for n in self.all("script") if n.attrs.get("src")]

    def images(self):
        return self.all("img")

    def thumbnails(self):
        return [n for n in self.by_id("qa").walk() if n.tag == "a" and "shot" in n.classes()]

    def viewer(self):
        return next((n for n in self.root.walk() if n.tag == "dialog"), None)

    def findings(self):
        return [n for n in self.root.walk() if n.tag == "article" and "finding" in n.classes()]

    def finding(self, finding_id):
        return next(n for n in self.findings() if n.attrs.get("id") == finding_id)

    def finding_ids(self, section_id, group=None, inside=None):
        ids = []
        for node in self.by_id(section_id).walk():
            if node.tag != "article" or "finding" not in node.classes():
                continue
            groups = [a for a in node.ancestors() if "group" in a.classes()]
            if group is None and groups or group is not None and not any(group in a.classes() for a in groups):
                continue
            if inside is not None and not any(a.tag == inside for a in node.ancestors()):
                continue
            ids.append(node.attrs["id"].rsplit("-", 1)[-1])
        return ids

    def severity_of(self, finding_id):
        return next(n for n in self.finding(finding_id).walk() if "severity" in n.classes()).text()

    def shape_of_finding(self, finding_id):
        shape = []

        def visit(node):
            if {"related", "objection"} & set(node.classes()) or node.tag == "pre":
                return
            if not (node.tag in PROSE_INLINE and not node.classes()):
                shape.append((node.tag, tuple(node.classes())))
            for child in node.elements():
                visit(child)

        for child in self.finding(finding_id).elements():
            visit(child)
        return shape

    def first_line_of(self, finding_id):
        return self.finding(finding_id).elements()[0]

    def check(self, number):
        return [n for n in self.by_id("qa").walk() if n.tag == "li" and n.parent.tag == "ol"][number - 1]

    def has_objection(self, finding_id):
        return any("objection" in n.classes() for n in self.finding(finding_id).walk())


def run(*args, env=None, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "review_report.py"), *map(str, args)],
        capture_output=True, text=True, env=env, cwd=cwd,
    )


def edit(path, change):
    document = json.loads(path.read_text())
    change(document)
    path.write_text(json.dumps(document, indent=2))


def copy_sample(tmp_path, worktree=None, checkout=None):
    work = tmp_path / "work"
    shutil.copytree(SAMPLE, work)
    edit(work / "review.json", lambda r: r.update(
        worktree=str(worktree or tmp_path / "absent-tree"), checkout=str(checkout or tmp_path / "absent-main")))
    return work


def render(work, validate=True):
    if not validate:
        return Page(report_render.render_report(work))
    result = run("render", work)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == str(work / "report.html")
    return Page((work / "report.html").read_text())


def with_second_round(work, standing, resolved):
    edit(work / "review.json", lambda r: r["rounds"].append(
        {"n": 2, "head": "a" * 40, "base": "b" * 40, "skipped": []}))
    (work / "round-2").mkdir()
    earlier = [{"id": i, "round": 1, "state": "standing"} for i in standing]
    earlier += [{"id": i, "round": 1, "state": "resolved"} for i in resolved]
    findings = {
        "findings": [{
            "id": "F6", "source": "agent", "severity": "nit", "placement": "inline",
            "title": "A new name is unclear", "location": "src/a.ts:3", "note": "Rename it.",
        }],
        "earlier": earlier,
        "verdict": {"value": "comment", "reason": "Only small points remain."},
        "judgement": [],
    }
    (work / "round-2" / "findings.json").write_text(json.dumps(findings))
    return work


def test_the_sample_renders_every_section_in_order(tmp_path):
    page = render(copy_sample(tmp_path))
    assert [s["id"] for s in page.sections()] == [
        "reading-guide", "findings", "your-findings", "qa", "questions", "details"]
    assert page.contents_links() == ["#" + s["id"] for s in page.sections()]
    assert all(not item.classes() for item in page.all("nav")[0].walk() if item.tag == "li")


def test_mechanical_facts_appear_only_in_details(tmp_path):
    work = copy_sample(tmp_path)
    review = json.loads((work / "review.json").read_text())
    page = render(work)
    for fact in [review["rounds"][0]["head"], review["rounds"][0]["base"], str(review["pr"]["number"])]:
        assert fact in page.text_of("details") and fact not in page.text_outside("details")


def test_links_open_the_worktree_and_fall_back_to_the_checkout(tmp_path):
    work = copy_sample(tmp_path, worktree=tmp_path / "tree", checkout=tmp_path / "main")
    (tmp_path / "tree").mkdir()
    links = render(work).code_links()
    assert links and all(href.startswith("idea://open?file=" + quote(str(tmp_path / "tree"), safe="")) for href in links)
    (tmp_path / "tree").rmdir()
    links = render(work).code_links()
    assert links and all(quote(str(tmp_path / "main"), safe="") in href for href in links)


def test_the_reader_chooses_one_editor_for_every_link(tmp_path):
    form = next(n for n in render(copy_sample(tmp_path)).all("form") if "editors" in n.attrs.get("class", ""))
    chosen = {
        select.attrs["name"]: next(o.attrs["value"] for o in select.elements() if "selected" in o.attrs)
        for select in form.walk() if select.tag == "select"}
    assert chosen == {"editor": "idea"}
    assert "hidden" in form.attrs


def test_relative_folders_resolve_against_the_work_folder_from_any_directory(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "review.json", lambda r: r.update(worktree="../tree", checkout="../main"))
    (tmp_path / "tree").mkdir()
    elsewhere = tmp_path / "elsewhere" / "deeper"
    elsewhere.mkdir(parents=True)
    for argument, cwd in ((work, elsewhere), (Path("work"), tmp_path)):
        result = run("render", argument, cwd=cwd)
        assert result.returncode == 0, result.stderr
        links = Page((work / "report.html").read_text()).code_links()
        assert links and all(href.startswith("idea://open?file=" + quote(str(tmp_path / "tree") + "/", safe="")) for href in links)


def test_code_references_in_prose_carry_their_full_path(tmp_path):
    page = render(copy_sample(tmp_path))
    titles = [n.attrs.get("title") for n in page.all("a") if n.attrs.get("href", "").startswith("idea:")]
    assert "skills/ui-ux/visual-parity-verification/scripts/parity_diff/findings.py:86-96" in titles
    assert all(titles)


def test_a_partial_work_folder_renders_what_exists(tmp_path):
    work = copy_sample(tmp_path)
    for name in ["findings.json", "answers.json", "qa.json"]:
        (work / "round-1" / name).unlink()
    page = render(work)
    assert [s["id"] for s in page.sections()] == ["reading-guide", "qa", "details"]
    assert page.text_of("qa").strip().endswith("QA is still running.")


def test_findings_without_their_optional_lists_still_render(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "findings.json", lambda f: (f.pop("earlier", None), f.update(judgement=None)))
    edit(work / "round-1" / "qa.json", lambda q: q.update(verdict="QA cannot proceed", checks=[]))

    def strip_optional(answers):
        for question in answers["questions"]:
            question.pop("followUps", None)
            question["points"] = None

    edit(work / "round-1" / "answers.json", strip_optional)
    assert [s["id"] for s in render(work).sections()] == [
        "reading-guide", "findings", "your-findings", "qa", "questions", "details"]


def test_qa_is_still_running_until_its_results_arrive_when_qa_is_on(tmp_path):
    work = copy_sample(tmp_path)
    (work / "round-1" / "qa.json").unlink()
    edit(work / "review.json", lambda r: r.update(qa=True))
    assert render(work).text_of("qa").strip().endswith("QA is still running.")
    edit(work / "review.json", lambda r: r.update(qa=False))
    assert render(work).text_of("qa").strip().endswith("QA did not run.")


def test_the_qa_command_switches_the_qa_line_after_init(tmp_path):
    work = copy_sample(tmp_path)
    (work / "round-1" / "qa.json").unlink()
    assert run("qa", work, "off").returncode == 0
    assert render(work).text_of("qa").strip().endswith("QA did not run.")
    assert run("qa", work, "on").returncode == 0
    assert render(work).text_of("qa").strip().endswith("QA is still running.")
    assert run("qa", work, "maybe").returncode == 2


def test_an_invalid_or_half_written_file_is_skipped_and_the_rest_renders(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "findings.json", lambda f: f["findings"][0].pop("fix"))
    (work / "round-1" / "qa.json").write_text('{"verdict": "CLEAN", "summ')
    result = run("render", work)
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    assert "round-1/findings.json: findings[0].fix: required unless the severity is nit" in lines
    assert any(line.startswith("round-1/qa.json: ") for line in lines)
    assert lines[-1] == str(work / "report.html")
    page = Page((work / "report.html").read_text())
    assert page.findings() == [] and "being corrected" in page.text_of("findings")
    assert "being corrected" in page.text_of("qa") and page.images() == []
    assert "questions" in [s["id"] for s in page.sections()]


def test_a_review_file_that_cannot_be_used_stops_the_render_without_a_traceback(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "review.json", lambda r: r["decisions"].append(
        {"round": 1, "kind": "severity", "finding": "F1", "value": "huge", "date": "2026-12-14"}))
    result = run("render", work)
    assert result.returncode == 2 and "Traceback" not in result.stderr
    assert "review.json: decisions[2].value" in result.stderr
    assert not (work / "report.html").exists()


def test_an_unexpected_error_is_a_message_and_exit_2(tmp_path, monkeypatch, capsys):
    import review_report

    def broken(_review):
        raise KeyError("checks")

    monkeypatch.setattr(review_report.render, "render_page", broken)
    assert review_report.main(["render", str(copy_sample(tmp_path))]) == 2
    error = capsys.readouterr().err
    assert "KeyError" in error and "Traceback" not in error


def test_an_earlier_finding_whose_round_has_no_findings_file_is_named(tmp_path):
    work = copy_sample(tmp_path)
    (work / "round-0").mkdir()
    (work / "round-0" / "findings.md").write_text("old")
    edit(work / "round-1" / "findings.json", lambda f: f.update(earlier=[
        {"id": "F3", "round": 0, "state": "standing"}, {"id": "F4", "round": 0, "state": "resolved"}]))
    page = render(work)
    standing = next(n for n in page.by_id("findings").walk() if "standing" in n.classes())
    resolved = next(n for n in page.by_id("findings").walk() if "resolved" in n.classes())
    assert "F3" in standing.text() and "round 0" in standing.text()
    assert "F4" in resolved.text() and "round 0" in resolved.text()


def test_titles_questions_and_criteria_render_inline_code_and_bold(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "findings.json", lambda f: f["findings"][0].update(title="`refresh` skips **expiry**"))
    edit(work / "round-1" / "answers.json", lambda a: a["questions"][0].update(question="Why does `count()` decide?"))
    edit(work / "round-1" / "qa.json", lambda q: q["checks"][0].update(criterion="The `--fast` flag works"))
    page = render(work)
    heading = next(n for n in page.finding("F1").walk() if n.tag == "h3")
    assert [(n.tag, n.text()) for n in heading.elements()] == [("code", "refresh"), ("strong", "expiry")]
    question = next(n for n in page.by_id("questions").walk() if n.tag == "h3" and "count()" in n.text())
    assert [n.tag for n in question.elements()] == ["span", "code"]
    criterion = next(n for n in page.check(1).walk() if "criterion" in n.classes())
    assert [n.tag for n in criterion.elements()] == ["code"]


def test_each_screenshot_is_a_thumbnail_inside_its_check_that_links_to_the_file(tmp_path):
    work = copy_sample(tmp_path)
    checks = json.loads((work / "round-1" / "qa.json").read_text())["checks"]
    page = render(work)
    shots = page.thumbnails()
    assert len(shots) == len(checks) == 5
    for number, (shot, check) in enumerate(zip(shots, checks), 1):
        entry = page.check(number)
        assert shot in list(entry.walk()) and shot.parent.tag == "figure"
        image = next(n for n in shot.walk() if n.tag == "img")
        assert shot.attrs["href"] == image.attrs["src"] == quote(f"round-1/{check['screenshot']}")
        assert image.attrs["alt"] == f"Screenshot of check {number}"
        assert shot.text() == ""
    assert not any(n.tag == "figcaption" for n in page.by_id("qa").walk()) and "carousel" not in page.text_of("qa")
    assert not any(n.attrs.get("id", "").startswith("screenshot-") for n in page.root.walk())


def test_a_thumbnail_carries_the_size_of_its_png(tmp_path):
    work = copy_sample(tmp_path)
    (work / "round-1" / "qa" / "2.png").write_bytes(b"not a png at all, but long enough to read a header")
    page = render(work)
    sizes = [(i.attrs.get("width"), i.attrs.get("height")) for i in page.images()]
    assert sizes == [("1280", "800"), (None, None), ("1280", "800"), ("430", "1400"), ("1800", "420")]


def test_the_viewer_is_a_dialog_named_by_its_criterion_that_announces_the_check(tmp_path):
    page = render(copy_sample(tmp_path))
    viewers = [n for n in page.root.walk() if n.tag == "dialog"]
    assert len(viewers) == 1
    viewer = viewers[0]
    assert "open" not in viewer.attrs
    heading = page.by_id(viewer.attrs["aria-labelledby"])
    assert heading.tag == "h2" and viewer in list(heading.ancestors())
    outputs = [n for n in viewer.walk() if n.tag == "output"]
    assert len(outputs) == 1 and "viewer-check" in outputs[0].classes()
    assert not any("viewer-count" in n.classes() for n in viewer.walk())
    assert [n.text() for n in viewer.walk() if n.tag == "button"] == ["Close", "Previous", "Next"]
    assert all(n.attrs.get("type") == "button" for n in viewer.walk() if n.tag == "button")
    assert [n.text() for n in viewer.walk() if n.tag == "a"] == ["Open image"]
    assert "ol.checks a.shot" in page.script_text() and "showModal" in page.script_text()


def test_a_qa_run_without_screenshots_has_no_viewer(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "qa.json", lambda q: [c.update(screenshot=None) for c in q["checks"]])
    page = render(work)
    assert page.viewer() is None and page.thumbnails() == []
    assert "No screenshot" not in page.text_of("qa")


def test_a_check_names_the_findings_that_cite_it(tmp_path):
    work = copy_sample(tmp_path)
    page = render(work)
    covered = [n for n in page.check(3).walk() if "covered" in n.classes()]
    assert len(covered) == 1
    title = json.loads((work / "round-1" / "findings.json").read_text())["findings"][0]["title"]
    assert covered[0].text() == f"Cited in finding F1: {title}"
    assert covered[0].links() == ["#F1"]
    assert [n.text() for n in covered[0].walk() if n.tag == "a"] == ["finding F1"]
    assert not any("covered" in n.classes() for number in (1, 2, 4, 5) for n in page.check(number).walk())


def test_a_check_covered_by_several_findings_names_each_and_ignores_dropped_ones(tmp_path):
    work = copy_sample(tmp_path)

    def mention(findings):
        by_id = {f["id"]: f for f in findings["findings"]}
        by_id["O1"]["evidence"] += " QA check 3 shows it too."
        by_id["F5"]["note"] += " QA check 2 shows it."
        by_id["F2"]["fix"] += " QA check 30 does not exist."

    edit(work / "round-1" / "findings.json", mention)
    page = render(work)
    covered = next(n for n in page.check(3).walk() if "covered" in n.classes())
    assert covered.links() == ["#F1", "#O1"]
    assert covered.text().startswith("Cited in finding F1: ") and "; finding O1: " in covered.text()
    assert not any("covered" in n.classes() for n in page.check(2).walk())
    review = report_render.loading.load(work)
    assert [s.finding["id"] for s in review.covering_findings(3)] == ["F1", "O1"]
    assert review.covering_findings(2) == []


def test_text_from_the_data_is_never_markup(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "review.json", lambda r: r["pr"].update(title='<script>alert(1)</script> "quoted" & more'))
    page = render(work)
    assert "alert(1)" not in page.script_text()
    assert '<script>alert(1)</script> "quoted" & more' in page.text_of_header()


def test_a_pr_url_that_is_not_web_is_shown_as_text(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "review.json", lambda r: r["pr"].update(url="javascript:alert(1)"))
    page = render(work)
    assert not any(href.startswith("javascript:") for href in page.root.links())
    assert "javascript:alert(1)" in page.text_of("details")


def test_markup_characters_in_titles_criteria_and_captions_stay_text(tmp_path):
    work = copy_sample(tmp_path)
    seed = '<b x="1"> & "'
    edit(work / "round-1" / "findings.json", lambda f: f["findings"][0].update(title="Title " + seed))
    edit(work / "round-1" / "qa.json", lambda q: q["checks"][0].update(criterion="Criterion " + seed, caption="Caption " + seed))
    page = render(work)
    assert page.all("b") == []
    assert ("Title " + seed) in page.finding("F1").text()
    assert ("Criterion " + seed) in page.text_of("qa") and ("Caption " + seed) in page.check(1).text()
    assert page.images()[0].attrs["alt"] == "Screenshot of check 1"
    names = {name for node in page.root.walk() for name in node.attrs}
    assert names <= {"lang", "charset", "name", "content", "class", "id", "href", "title", "open",
                     "role", "aria-label", "aria-labelledby", "tabindex", "src", "alt", "loading",
                     "width", "height", "type", "target", "hidden", "value", "selected"}


def test_decisions_change_what_is_shown(tmp_path):
    page = render(copy_sample(tmp_path))
    assert "F5" not in page.finding_ids("findings") and "F5" in page.text_of("details")
    assert page.severity_of(SEVERITY_DECISION_ID) == SEVERITY_DECISION_VALUE


def test_owner_and_agent_findings_share_one_markup(tmp_path):
    work = copy_sample(tmp_path)
    how = json.loads((work / "round-1" / "findings.json").read_text())["findings"][5]["related"]["how"]
    page = render(work)
    assert page.shape_of_finding("F1") == page.shape_of_finding("O1")
    assert page.shape_of_finding("F4") == page.shape_of_finding("O2")
    first = page.first_line_of("O1")
    assert how in first.text() and "#F2" in first.links()
    assert page.has_objection("O2")


def test_only_a_check_that_did_not_pass_shows_its_result(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "qa.json", lambda q: q["checks"][1].update(result="not run"))
    page = render(work)
    labels = [[n.text() for n in page.check(number).walk() if "label" in n.classes()] for number in range(1, 6)]
    assert labels == [[], ["not run"], ["failed"], [], []]


def test_a_missing_screenshot_keeps_its_caption_and_names_the_file(tmp_path):
    work = copy_sample(tmp_path)
    caption = json.loads((work / "round-1" / "qa.json").read_text())["checks"][1]["caption"]
    (work / "round-1" / "qa" / "2.png").unlink()
    page = render(work, validate=False)
    assert len(page.images()) == 4 and len(page.thumbnails()) == 4
    entry = page.check(2)
    assert not any(n.tag in ("img", "figure") for n in entry.walk())
    assert caption in entry.text() and "Screenshot not found: 2.png" in entry.text()


def test_a_check_without_a_screenshot_takes_the_full_width_and_adds_no_line(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "qa.json", lambda q: q["checks"][0].update(screenshot=None))
    page = render(work)
    entry = page.check(1)
    assert not any(n.tag in ("img", "figure") for n in entry.walk())
    assert "No screenshot" not in entry.text() and "screenshot" not in entry.text().lower()
    assert len(page.thumbnails()) == 4 and page.viewer() is not None


def test_earlier_rounds_fold_and_old_rounds_are_noted(tmp_path):
    work = with_second_round(copy_sample(tmp_path), standing=["F1"], resolved=["F2"])
    (work / "round-0").mkdir()
    (work / "round-0" / "findings.md").write_text("old")
    page = render(work)
    assert page.finding_ids("findings", group="standing") == ["F1"]
    assert page.finding_ids("findings", group="resolved", inside="details") == ["F2"]
    assert "written before this report existed" in page.text_of("details")


def test_the_page_loads_nothing_from_outside(tmp_path):
    page = render(copy_sample(tmp_path))
    assert page.external_urls() == [SAMPLE_PR_URL]
    assert page.stylesheet_links() == [] and page.script_srcs() == []


def test_render_writes_no_bytecode_into_the_skill(tmp_path):
    for cache in SKILL.rglob("__pycache__"):
        shutil.rmtree(cache)
    env = {key: value for key, value in os.environ.items() if key in {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TZ"}}
    result = run("render", copy_sample(tmp_path), env=env)
    assert result.returncode == 0, result.stderr
    assert list(SKILL.rglob("__pycache__")) == []


def test_a_check_says_what_was_observed_before_what_covers_it(tmp_path):
    work = copy_sample(tmp_path)
    check = json.loads((work / "round-1" / "qa.json").read_text())["checks"][2]
    page = render(work)
    entry = page.check(3).text()
    assert entry.index(check["did"].split("\n")[0]) < entry.index(check["caption"]) < entry.index("Cited in")
    assert page.check(3).attrs["id"] == "check-3"
    assert page.check(3).links() == ["#F1", quote(f"round-1/{check['screenshot']}")]


def test_a_qa_check_named_in_prose_links_to_that_check_only_when_it_is_on_the_page(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "findings.json", lambda f: f["findings"][0].update(
        evidence="QA check 3 saw it, and QA check 9 does not exist."))
    page = render(work)
    evidence = next(n for n in page.finding("F1").walk() if n.tag == "dd" and "QA check 9" in n.text())
    assert evidence.links() == ["#check-3"]


def test_finding_ids_in_prose_link_only_to_findings_on_the_page(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "findings.json", lambda f: f["verdict"].update(reason="F1 matters, and F5 was dropped."))
    page = render(work)
    header = page.all("header")[0]
    assert "#F1" in header.links() and not any("F5" in href for href in header.links())
    heading = next(n for n in page.by_id("questions").walk() if n.tag == "h3" and "F2" in n.text())
    assert heading.links() == ["#F2"]


def test_a_judgement_entry_reads_with_its_action_and_target(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "findings.json", lambda f: f.update(judgement=[
        {"proposal": "P7", "action": "add", "target": "O1", "outcome": "accepted", "reason": "It is real."}]))
    details = render(work).by_id("details")
    entry = next(n for n in details.walk() if n.tag == "li" and "It is real." in n.text())
    assert entry.text() == "Accepted the proposal to add O1: It is real."
    assert entry.links() == ["#O1"] and "P7" not in details.text()


def test_a_nit_line_gives_its_location_before_its_note(tmp_path):
    work = copy_sample(tmp_path)
    note = json.loads((work / "round-1" / "findings.json").read_text())["findings"][3]["note"]
    line = render(work).finding("F4").elements()[0]
    label, location = line.elements()[:2]
    assert "label" in label.classes() and "ref" in location.classes()
    assert line.text().index(location.text()) < line.text().index(note.split("`")[0])


def test_the_drafted_comments_link_sits_in_the_header(tmp_path):
    page = render(copy_sample(tmp_path))
    assert "round-1/drafts.md" in page.all("header")[0].links()
    assert "round-1/drafts.md" not in page.by_id("details").links()


def test_a_skip_link_leads_the_page_to_its_main_content(tmp_path):
    page = render(copy_sample(tmp_path))
    first = page.body().elements()[0]
    assert first.tag == "a" and first.attrs["href"] == "#main"
    assert page.by_id("main").tag == "main"
    assert page.all("header")[0].elements()[0].tag == "h1"


def test_a_code_block_in_prose_is_a_focusable_pre_set_off_from_its_paragraphs(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "answers.json", lambda a: a["questions"][0]["body"].__setitem__(
        0, "Before.\n```\n<script>alert(1)</script> **x** F1\n```\nAfter."))
    page = render(work)
    question = page.all("article")[[a.attrs.get("class") for a in page.all("article")].index("question")]
    blocks = [n for n in question.walk() if n.tag == "pre"]
    assert len(blocks) == 1 and blocks[0].attrs["tabindex"] == "0"
    assert blocks[0].parent.tag == "article" and blocks[0].links() == []
    assert blocks[0].text() == "<script>alert(1)</script> **x** F1"
    assert "alert(1)" not in page.script_text()
    assert page.external_urls() == [SAMPLE_PR_URL]


def test_an_excerpt_links_the_findings_that_point_into_its_lines(tmp_path):
    html = (copy_sample(tmp_path) / "report.html")
    render(html.parent)
    marks = re.findall(r'<p class="diff-findings">(.*?)</p>', html.read_text())
    assert len(marks) == 1
    assert re.findall(r'<a href="#([^"]+)"[^>]*>(\w+)</a>', marks[0]) == [("F2", "F2"), ("F4", "F4")]


def test_an_excerpt_links_the_findings_the_guide_names_for_it(tmp_path):
    work = copy_sample(tmp_path)
    edit(work / "round-1" / "reading-guide.json",
         lambda guide: guide["items"][0]["excerpts"][0].update(findings=["F3", "F99"]))
    render(work)
    marks = re.findall(r'<p class="diff-findings">(.*?)</p>', (work / "report.html").read_text())
    assert re.findall(r">(\w+)</a>", marks[0]) == ["F3"]

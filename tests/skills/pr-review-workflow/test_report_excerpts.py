"""A reading guide excerpt is cut from the round's real diff, never typed by the agent."""

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = REPO_ROOT / "skills" / "workflows" / "pr-review-workflow" / "scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))

from report_lib import excerpts, render  # noqa: E402

from test_report_render import Page  # noqa: E402

BASE_FILE = ["def greet(name):", "    text = 'Hello ' + name", "    print(text)", "", "def bye():", "    print('bye')"]
HEAD_FILE = ["def greet(name):", "    text = f'Hello {name}'", "    log(text)", "    print(text)", "", "def bye():",
             "    print('bye')"]


def git(repo, *args):
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
        capture_output=True, text=True, check=True)
    return done.stdout.strip()


def commit(repo, files, removed=()):
    for name, lines in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("\n".join(lines) + "\n")
    for name in removed:
        (repo / name).unlink()
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")
    return git(repo, "rev-parse", "HEAD")


def repo_with_change(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    base = commit(repo, {"src/greet.py": BASE_FILE, "src/old.py": ["gone = True"], "src/same.py": ["same = 1"]})
    head = commit(repo, {"src/greet.py": HEAD_FILE, "src/new file.py": ["fresh = True"]}, removed=["src/old.py"])
    return repo, base, head


def guide_of(*entries):
    return {"items": [{"title": "A step", "excerpts": [
        {"explanation": "It changes.", **entry} for entry in entries]}], "appendix": []}


def work_folder(tmp_path, guide):
    repo, base, head = repo_with_change(tmp_path)
    work = tmp_path / "work"
    (work / "round-1").mkdir(parents=True)
    (work / "review.json").write_text(json.dumps({
        "pr": {"number": 1, "title": "Greet", "url": "https://example.test/pull/1"},
        "worktree": str(repo), "checkout": str(repo), "qa": False,
        "rounds": [{"n": 1, "head": head, "base": base, "skipped": []}], "decisions": []}))
    (work / "round-1" / "reading-guide.json").write_text(json.dumps(guide))
    return work


def run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "review_report.py"), *map(str, args)], capture_output=True, text=True)


def cut(tmp_path, path, first, last, side="head"):
    repo, base, head = repo_with_change(tmp_path)
    excerpt = excerpts.cut(excerpts.Diff(repo, base, head).lines_of(path), first, last, side)
    return [excerpt.header, *(line.mark + line.text for line in excerpt.lines)]


def test_a_head_range_carries_the_lines_the_change_removed_there(tmp_path):
    assert cut(tmp_path, "src/greet.py", 1, 4) == [
        "@@ -1,3 +1,4 @@",
        " def greet(name):",
        "-    text = 'Hello ' + name",
        "+    text = f'Hello {name}'",
        "+    log(text)",
        "     print(text)",
    ]


def test_a_range_of_added_lines_alone_has_an_empty_base_span(tmp_path):
    assert cut(tmp_path, "src/greet.py", 3, 3) == ["@@ -2,0 +3 @@", "+    log(text)"]


def test_a_base_range_shows_removed_code_with_what_replaced_it(tmp_path):
    assert cut(tmp_path, "src/greet.py", 2, 2, side="base") == [
        "@@ -2 +2,2 @@",
        "-    text = 'Hello ' + name",
        "+    text = f'Hello {name}'",
        "+    log(text)",
    ]


def test_every_mention_of_an_appendix_term_links_to_its_entry(tmp_path):
    guide = guide_of({"ref": "src/greet.py:1-4", "explanation": "It now calls `log` first."})
    guide["appendix"] = [{"title": "The logger", "term": "log", "text": "Writes one line to the application log."}]
    work = work_folder(tmp_path, guide)
    result = run("render", work)
    assert result.returncode == 0, result.stdout + result.stderr
    page = Page((work / "report.html").read_text())
    section = page.by_id("reading-guide")
    mentions = [n for n in section.walk() if n.tag == "a" and n.attrs.get("href") == "#term-1"]
    assert [n.text() for n in mentions] == ["log", "log"]
    assert page.by_id("term-1").elements()[0].text() == "The logger"


def test_added_and_deleted_files_are_found_by_their_own_path(tmp_path):
    assert cut(tmp_path / "added", "src/new file.py", 1, 1) == ["@@ -0,0 +1 @@", "+fresh = True"]
    assert cut(tmp_path / "deleted", "src/old.py", 1, 1, side="base") == ["@@ -1 +0,0 @@", "-gone = True"]


def test_the_report_draws_an_excerpt_as_a_diff_inside_a_collapsible_item(tmp_path):
    work = work_folder(tmp_path, guide_of({"ref": "src/greet.py:1-4"}))
    result = run("render", work)
    assert result.returncode == 0, result.stdout + result.stderr
    page = Page((work / "report.html").read_text())
    item = next(n for n in page.by_id("reading-guide").walk() if n.tag == "details")
    assert "open" in item.attrs and item.elements()[0].tag == "summary" and item.elements()[0].text() == "A step"
    block = next(n for n in item.walk() if n.tag == "pre")
    rows = [(n.tag, n.text()) for n in block.elements()[0].elements()]
    assert rows == [
        ("span", "@@ -1,3 +1,4 @@"),
        ("span", " def greet(name):"),
        ("del", "-    text = 'Hello ' + name"),
        ("ins", "+    text = f'Hello {name}'"),
        ("ins", "+    log(text)"),
        ("span", "     print(text)"),
    ]
    assert next(n for n in item.walk() if n.tag == "figcaption").text() == "It changes."


def test_an_excerpt_that_shows_no_change_or_too_much_is_named(tmp_path):
    long_file = {"src/long.py": [f"line_{n} = {n}" for n in range(excerpts.MAX_LINES + 1)]}
    work = work_folder(tmp_path, guide_of(
        {"ref": "src/greet.py:6-7"}, {"ref": "src/same.py:1"}, {"ref": "src/greet.py:1-4", "side": "base"}))
    file = work / "round-1" / "reading-guide.json"
    result = run("validate", "reading-guide", file)
    assert result.returncode == 1
    assert "items[0].excerpts[0].ref: src/greet.py:6-7 has no added or removed line on the head side" in result.stdout
    assert "items[0].excerpts[1].ref: src/same.py is not a changed text file" in result.stdout
    assert "excerpts[2]" not in result.stdout
    rendered = run("render", work)
    assert rendered.returncode == 1 and "round-1/reading-guide.json: items[0].excerpts[0].ref" in rendered.stdout
    assert "The reading guide is being corrected." in (work / "report.html").read_text()

    repo = tmp_path / "repo"
    head = commit(repo, long_file)
    review = json.loads((work / "review.json").read_text())
    review["rounds"][0]["head"] = head
    (work / "review.json").write_text(json.dumps(review))
    file.write_text(json.dumps(guide_of({"ref": f"src/long.py:1-{excerpts.MAX_LINES + 1}"})))
    assert f"is {excerpts.MAX_LINES + 1} lines of diff, the limit is {excerpts.MAX_LINES}" in run(
        "validate", "reading-guide", file).stdout


def test_a_guide_whose_repository_is_gone_still_renders_its_explanations(tmp_path):
    work = work_folder(tmp_path, guide_of({"ref": "src/greet.py:1-4"}))
    review = json.loads((work / "review.json").read_text())
    review.update(worktree=str(tmp_path / "absent"), checkout=str(tmp_path / "absent"))
    (work / "review.json").write_text(json.dumps(review))
    assert run("validate", "reading-guide", work / "round-1" / "reading-guide.json").stdout.strip() == "OK"
    text = Page(render.render_report(work)).text_of("reading-guide")
    assert "The diff could not be read from the repository." in text and "It changes." in text


def test_a_guide_has_at_most_eight_items_of_one_to_three_excerpts(tmp_path):
    from report_lib import validation

    entry = {"ref": "src/a.py:1", "explanation": "It changes."}
    item = {"title": "A step", "excerpts": [entry]}
    assert validation.validate("reading-guide", {"items": [item] * 8, "appendix": []}) == []
    assert validation.validate("reading-guide", {"items": [item] * 9, "appendix": []}) == [
        "items: must have 1 to 8 items, found 9"]
    for count in (0, 4):
        crowded = {"items": [{"title": "A step", "excerpts": [entry] * count}], "appendix": []}
        assert validation.validate("reading-guide", crowded) == [
            f"items[0].excerpts: must have 1 to 3 items, found {count}"]

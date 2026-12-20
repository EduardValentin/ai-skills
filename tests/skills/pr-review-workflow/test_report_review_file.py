"""The review's facts and the owner's decisions are recorded in review.json."""

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "skills" / "workflows" / "pr-review-workflow" / "scripts" / "review_report.py"
INIT_ARGS = ("--number", "1", "--title", "A change", "--url", "https://h/pr/1",
             "--worktree", "/w/tree", "--checkout", "/w/main", "--qa", "on")


def run(*args, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, cwd=cwd)


def init(work):
    assert run("init", work, *INIT_ARGS).returncode == 0


def ready(tmp_path):
    work = tmp_path / "1"
    init(work)
    assert run("round", work, "--head", "a" * 40, "--base", "b" * 40).returncode == 0
    return work


def test_init_then_round_then_decisions(tmp_path):
    work = tmp_path / "482"
    assert run("init", work, "--number", "482", "--title", "Add reset", "--url", "https://h/pr/482",
               "--worktree", "/w/tree", "--checkout", "/w/main", "--qa", "off").returncode == 0
    assert run("round", work, "--head", "a" * 40, "--base", "b" * 40, "--skipped", "package-lock.json").returncode == 0
    assert (work / "round-1").is_dir()
    run("decide", work, "severity", "F2", "nit"); run("decide", work, "severity", "F2", "should fix")
    run("decide", work, "drop", "F3"); run("decide", work, "verdict", "comment")
    review = json.loads((work / "review.json").read_text())
    assert review["qa"] is False
    assert [(d["kind"], d["finding"], d["value"]) for d in review["decisions"]] == [
        ("severity", "F2", "should fix"), ("drop", "F3", None), ("verdict", None, "comment")]
    assert all(d["round"] == 1 for d in review["decisions"])


def test_init_records_that_qa_is_on(tmp_path):
    work = tmp_path / "1"; init(work)
    assert json.loads((work / "review.json").read_text())["qa"] is True


def test_a_round_never_reuses_a_folder_that_exists(tmp_path):
    work = tmp_path / "7"; (work / "round-1").mkdir(parents=True); (work / "round-1" / "findings.md").write_text("old")
    init(work); run("round", work, "--head", "a" * 40, "--base", "b" * 40)
    assert json.loads((work / "review.json").read_text())["rounds"][0]["n"] == 2 and (work / "round-2").is_dir()


def test_init_refuses_to_overwrite_and_decide_needs_a_round(tmp_path):
    work = tmp_path / "1"; init(work)
    assert run("init", work, *INIT_ARGS).returncode == 1
    assert run("decide", work, "drop", "F1").returncode == 1


def test_an_invalid_severity_or_verdict_is_refused(tmp_path):
    work = ready(tmp_path)
    assert run("decide", work, "severity", "F1", "huge").returncode == 1
    assert run("decide", work, "verdict", "ship it").returncode == 1
    assert json.loads((work / "review.json").read_text())["decisions"] == []


def test_dropping_an_owner_finding_is_refused_and_points_at_the_judge(tmp_path):
    work = ready(tmp_path)
    result = run("decide", work, "drop", "O1")
    assert result.returncode == 1 and "findings-judge" in result.stderr
    assert json.loads((work / "review.json").read_text())["decisions"] == []


def test_init_stores_relative_folders_as_absolute_paths(tmp_path):
    assert run("init", "work", "--number", "1", "--title", "A change", "--url", "https://h/pr/1",
               "--worktree", "tree", "--checkout", "../main", "--qa", "off", cwd=tmp_path).returncode == 0
    review = json.loads((tmp_path / "work" / "review.json").read_text())
    assert (review["worktree"], review["checkout"]) == (str(tmp_path / "tree"), str(tmp_path.parent / "main"))

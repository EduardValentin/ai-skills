from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

from scripts import sync_native_agents
from scripts.ai_skills_lib.checkouts import discover_checkouts
from scripts.ai_skills_lib.install import plan_native_install


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), "-c", "core.hooksPath=/dev/null", *args],
        check=True,
        text=True,
        capture_output=True,
    ).stdout


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    home = root / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    outer = root / "outer repo"
    outer.mkdir()
    monkeypatch.setenv("AI_SKILLS_REPO", str(outer))
    git(outer, "init", "-b", "main")
    (outer / "tracked").write_text("baseline\n")
    git(outer, "add", "tracked")
    git(outer, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
        "commit", "-m", "Seed fixture")
    workspace = outer / "workspaces" / "test workspace"
    (workspace / "projects").mkdir(parents=True)
    (workspace / "worktrees").mkdir()
    return workspace


def clone(workspace: Path, name: str) -> Path:
    git(workspace, "clone", "--local", str(workspace.parents[1]), f"projects/{name}")
    return workspace / "projects" / name


def add_worktree(repo: Path, path: Path) -> Path:
    git(repo, "worktree", "add", "--detach", str(path))
    return path


def test_discovers_only_clones_and_their_designated_linked_checkouts(workspace):
    app = clone(workspace, "app with spaces")
    infra = clone(workspace, "infra")
    managed = add_worktree(app, workspace / "worktrees" / app.name / "fix with spaces")
    infra_task = add_worktree(infra, workspace / "worktrees" / infra.name / "infra task")
    outside = add_worktree(app, workspace.parents[2] / "unrelated checkout")
    add_worktree(infra, managed.parent / "wrong project registry")
    add_worktree(app, managed.parent / "nested" / "too deep")
    add_worktree(app, workspace / "projects" / "linked checkout")
    (managed.parent / "redirected task").symlink_to(outside, target_is_directory=True)
    outside_clone = outside.with_name("unrelated clone")
    git(workspace, "clone", "--local", str(app), str(outside_clone))
    (workspace / "projects" / "redirected project").symlink_to(
        outside_clone, target_is_directory=True
    )
    (workspace / "projects" / "plain folder").mkdir()
    git(workspace, "clone", "--local", str(app), "projects/plain folder/nested clone")

    projects = discover_checkouts(workspace)

    assert set(projects) == {app.name, infra.name}
    assert "missing project" not in projects
    assert projects[app.name].clone == app
    assert projects[app.name].worktrees == (managed,)
    assert projects[app.name].exclude == app / ".git" / "info" / "exclude"
    assert projects[infra.name].clone == infra
    assert projects[infra.name].worktrees == (infra_task,)
    assert projects[infra.name].exclude == infra / ".git" / "info" / "exclude"
    assert Path(git(managed, "rev-parse", "--path-format=absolute", "--git-path",
                    "info/exclude").rstrip("\n")) == projects[app.name].exclude


def test_skips_workspace_without_a_projects_directory(workspace):
    (workspace / "projects").rmdir()

    assert discover_checkouts(workspace) == {}


def test_does_not_follow_redirected_discovery_directories(workspace):
    app = clone(workspace, "app")
    outside = workspace.parents[2] / "external"
    add_worktree(app, outside / "task")
    (workspace / "worktrees" / app.name).symlink_to(outside, target_is_directory=True)

    assert discover_checkouts(workspace)[app.name].worktrees == ()

    (workspace / "projects").rename(outside / "projects")
    (workspace / "projects").symlink_to(outside / "projects", target_is_directory=True)
    assert discover_checkouts(workspace) == {}


def test_skips_registry_entry_replaced_by_an_independent_clone(workspace):
    app = clone(workspace, "app")
    task = add_worktree(app, workspace / "worktrees" / app.name / "task")
    task.rename(task.with_name("moved"))
    git(workspace, "clone", "--local", str(app), str(task))

    assert discover_checkouts(workspace)[app.name].worktrees == ()


def test_skips_registry_entry_replaced_by_another_worktree_of_the_same_clone(workspace):
    app = clone(workspace, "app")
    task = add_worktree(app, workspace / "worktrees" / app.name / "task")
    outside = add_worktree(app, workspace.parents[2] / "external worktree")
    task.rename(task.with_name("moved"))
    outside.rename(task)

    assert discover_checkouts(workspace)[app.name].worktrees == ()


def test_plans_native_files_with_checkout_local_preloads(workspace, monkeypatch):
    clone_path = clone(workspace, "app")
    add_worktree(clone_path, workspace / "worktrees" / clone_path.name / "fix")
    project = discover_checkouts(workspace)[clone_path.name]
    skills = {
        name: workspace.parents[1] / "skills" / "fixture" / name
        for name in ("shared-skill", "codex-skill", "claude-skill")
    }
    for source in skills.values():
        source.mkdir(parents=True)
    agent = sync_native_agents.NativeAgent(
        agent_id="demo",
        source=Path("demo.md"),
        description='A "demo" agent.',
        groups=(),
        preload_skills=("shared-skill",),
        codex={
            "model": "codex-fixture",
            "model_reasoning_effort": "high",
            "preload_skills": ["codex-skill"],
        },
        claude={"model": "claude-fixture", "skills": ["claude-skill"]},
    )
    monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "Synthetic instructions.\n")

    for checkout in (project.clone, *project.worktrees):
        plan = plan_native_install(checkout, skills, [agent])
        assert set(plan.links) == {
            checkout / root / name
            for root in (".agents/skills", ".claude/skills")
            for name in skills
        }
        for destination, target in plan.links.items():
            assert not target.is_absolute()
            assert (destination.parent / target).resolve() == skills[destination.name]
        codex_path = checkout / ".codex/agents/demo.toml"
        claude_path = checkout / ".claude/agents/demo.md"
        assert set(plan.files) == {codex_path, claude_path}
        codex = tomllib.loads(plan.files[codex_path])
        assert codex["name"] == agent.agent_id
        assert codex["description"] == agent.description
        assert codex["model"] == "codex-fixture"
        assert codex["model_reasoning_effort"] == "high"
        assert codex["developer_instructions"] == "Synthetic instructions.\n"
        assert codex["skills"]["config"] == [
            {"path": str(checkout / ".agents/skills" / name / "SKILL.md"), "enabled": True}
            for name in ("shared-skill", "codex-skill")
        ]
        _, frontmatter, body = plan.files[claude_path].split("---\n", 2)
        assert yaml.safe_load(frontmatter) == {
            "name": agent.agent_id,
            "description": agent.description,
            "model": "claude-fixture",
            "skills": ["shared-skill", "claude-skill"],
        }
        assert "Synthetic instructions." in body
        assert not any((checkout / path).exists() for path in (".agents", ".claude", ".codex"))
    assert not list(Path.home().iterdir())

    legacy = tomllib.loads(sync_native_agents.render_codex(agent))
    assert "name" not in legacy
    assert "description" not in legacy
    assert legacy["skills"]["config"][0]["path"] == str(
        Path.home() / ".agents/skills/shared-skill/SKILL.md"
    )


@pytest.mark.parametrize("redirect", [".agents", ".claude/skills", ".codex/agents"])
def test_rejects_redirected_installation_directories(workspace, monkeypatch, redirect):
    app = clone(workspace, "app")
    outside = workspace.parents[2] / "external install"
    outside.mkdir()
    destination = app / redirect
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.symlink_to(outside, target_is_directory=True)
    agent = sync_native_agents.NativeAgent("demo", Path("demo.md"), "Demo.", (), (), {}, {})
    monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "Synthetic instructions.")

    with pytest.raises(ValueError, match="symlink"):
        plan_native_install(app, {"demo": workspace / "fixture skill"}, [agent])

    assert not list(outside.iterdir())


@pytest.fixture
def lifecycle(workspace):
    app = clone(workspace, "app")
    git(app, "config", "core.hooksPath", os.devnull)
    (workspace / "workspace.yml").write_text("skills: [demo]\n")
    skill = workspace.parents[1] / "skills/fixture/demo/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.touch()
    manifest = workspace.parents[1] / "agents/manifest.yml"
    manifest.parent.mkdir()
    manifest.write_text(
        "version: 1\nagents:\n  - id: fixture\n    source: fixture.md\n    description: Fixture.\n"
    )
    (manifest.parent / "fixture.md").write_text("Fixture instructions.\n")
    return app, workspace / "worktrees/app/fix"


def run_worktree(*args, call_t3=None):
    from scripts.ai_skills_lib.checkouts import worktree_main

    return worktree_main(list(args), call_t3=call_t3)


def create(*, base="main"):
    return run_worktree("create", "test workspace", "app", "fix", "--base", base)


def remove(*, call_t3=None, confirmation="--confirm-standalone-idle"):
    return run_worktree("remove", "test workspace", "app", "fix", confirmation,
                        call_t3=call_t3)


@pytest.mark.parametrize(("position", "value"), [
    (0, ".."), (1, "/app"), (2, "../fix"), (2, "nested/fix"),
    (2, "-fix"), (2, "fix\\task"),
])
def test_create_rejects_unsafe_identifiers(lifecycle, capsys, position, value):
    ids = ["test workspace", "app", "fix"]
    ids[position] = value

    assert run_worktree("create", "--base", "main", "--", *ids) == 2
    assert "safe path segment" in capsys.readouterr().err
    assert not lifecycle[1].parent.exists()


@pytest.mark.parametrize("problem", ["unborn", "base", "branch", "directory", "symlink"])
def test_create_refuses_unavailable_base_or_occupied_destination(lifecycle, capsys, problem):
    app, task = lifecycle
    base = "main"
    if problem == "unborn":
        app.rename(app.with_name("old-app"))
        git(app.parent, "init", "-b", "main", app.name)
    elif problem == "base":
        base = "missing"
    elif problem == "branch":
        git(app, "branch", "fix")
    else:
        task.parent.mkdir()
        if problem == "directory":
            task.mkdir()
        else:
            task.symlink_to(task.with_name("missing"))
    before = git(app, "worktree", "list", "--porcelain")

    assert create(base=base) == 2
    assert {"unborn": "base", "base": "base", "branch": "branch",
            "directory": "occupied", "symlink": "occupied"}[problem] in capsys.readouterr().err
    assert git(app, "worktree", "list", "--porcelain") == before
    assert task.is_symlink() == (problem == "symlink")
    assert task.exists() == (problem == "directory")


@pytest.mark.parametrize("selection", ["skills", "workflows"])
def test_create_retries_after_invalid_selection(lifecycle, workspace, capsys, selection):
    app, task = lifecycle
    config = workspace / "workspace.yml"
    original = config.read_text()
    config.write_text(f"{selection}: [unknown]\n")

    assert create() == 2
    assert "unknown" in capsys.readouterr().err
    assert git(app, "branch", "--list", "fix") == ""
    assert not task.exists()
    assert task not in discover_checkouts(workspace)["app"].worktrees

    config.write_text(original)
    assert create() == 0
    assert task.is_dir()


def test_remove_refuses_clean_checkout_stopped_at_rebase_edit(lifecycle, workspace, capsys):
    app, task = lifecycle
    assert create() == 0
    git(task, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
        "commit", "--allow-empty", "-m", "Task commit")
    git(task, "-c", "sequence.editor=sed -i.bak 's/^pick /edit /'",
        "rebase", "--interactive", "main")
    assert git(task, "status", "--porcelain") == ""

    assert remove() == 2
    assert "unfinished Git operation" in capsys.readouterr().err
    assert task in discover_checkouts(workspace)["app"].worktrees
    assert (task / ".agents/skills/demo").is_symlink()
    git(task, "rebase", "--continue")
    assert remove() == 0
    assert git(app, "branch", "--list", "fix").strip() == "fix"


@pytest.mark.parametrize("failure", [OSError, KeyboardInterrupt])
def test_remove_resumes_receipt_retirement(lifecycle, workspace, capsys, monkeypatch, failure):
    from scripts.ai_skills_lib import install

    app, task = lifecycle
    assert create() == 0
    receipt = workspace.parents[1] / ".sync/receipt.json"
    relative = str(task.relative_to(workspace.parents[1]))
    original = receipt.read_bytes()
    replace = install.replace_entry

    def fail_receipt(path, *args, **kwargs):
        if path == receipt:
            raise failure("fixture receipt write failed")
        return replace(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(install, "replace_entry", fail_receipt)
        assert remove() == 2
    assert not task.exists()
    assert task not in discover_checkouts(workspace)["app"].worktrees
    assert str(task) in capsys.readouterr().err
    assert receipt.read_bytes() == original
    assert create() == 2
    assert "removal is pending" in capsys.readouterr().err

    assert remove() == 0
    assert relative not in receipt.read_text()
    assert (app / ".agents/skills/demo").is_symlink()
    assert git(app, "branch", "--list", "fix").strip() == "fix"
    assert remove() == 2


def test_create_and_remove_from_an_unrelated_directory(lifecycle, workspace, monkeypatch):
    app, task = lifecycle
    outside = add_worktree(app, workspace.parents[2] / "unrelated")
    script = Path(__file__).resolve().parents[1] / "scripts/worktree"
    monkeypatch.chdir(outside)

    result = subprocess.run([script, "create", workspace.name, "app", task.name, "--base", "main"],
                            capture_output=True, text=True)
    assert (result.returncode, result.stdout, result.stderr) == (0, f"{task}\n", "")
    assert git(task, "status", "--porcelain") == ""
    assert (task / ".agents/skills/demo").is_symlink()
    exclude = app / ".git/info/exclude"
    expected = exclude.read_bytes()
    assert b"/.agents/skills/demo" in expected
    assert remove() == 0
    assert not task.exists()
    assert git(app, "branch", "--list", "fix").strip() == "fix"
    assert outside.exists()
    assert exclude.read_bytes() == expected
    assert (app / ".agents/skills/demo").is_symlink()
    assert str(task.relative_to(workspace.parents[1])) not in (
        workspace.parents[1] / ".sync/receipt.json"
    ).read_text()


def test_create_reports_setup_failure_and_leaves_existing_worktrees(lifecycle, workspace, capsys):
    app, task = lifecycle
    outside = add_worktree(app, workspace.parents[2] / "unrelated")
    (app / ".agents").mkdir()
    (app / ".agents/skills").symlink_to(outside, target_is_directory=True)
    git(app, "branch", "keep")
    previous = git(app, "rev-parse", "keep")

    assert create() == 2

    output = capsys.readouterr()
    assert not output.out
    assert str(task) in output.err
    assert task in discover_checkouts(workspace)["app"].worktrees
    assert git(app, "rev-parse", "keep") == previous
    assert outside.exists()
    assert not (outside / "demo").exists()


@pytest.mark.parametrize("problem", ["dirty", "staged", "ignored", "modified-output", "locked",
                                     "unregistered", "unconfirmed", "local-activity",
                                     "hidden-change", "missing-lsof"])
def test_remove_refuses_unsafe_checkout(lifecycle, capsys, monkeypatch, problem):
    app, task = lifecycle
    assert create() == 0
    local = task / "local"
    if problem in {"dirty", "staged", "ignored"}:
        local.write_text("keep me")
    if problem == "staged":
        git(task, "add", "local")
    if problem == "ignored":
        with (app / ".git/info/exclude").open("a") as exclude:
            exclude.write("/local\n")
    if problem == "modified-output":
        output = task / ".agents/skills/demo"
        output.unlink()
        output.symlink_to("user-link")
    if problem == "hidden-change":
        git(task, "update-index", "--assume-unchanged", "tracked")
        (task / "tracked").write_text("user change\n")
        assert git(task, "status", "--porcelain") == ""
    if problem == "missing-lsof":
        from scripts.ai_skills_lib import checkouts

        run = subprocess.run

        def without_lsof(args, **kwargs):
            if args[0] == "lsof":
                raise FileNotFoundError("lsof unavailable")
            return run(args, **kwargs)

        monkeypatch.setattr(checkouts.subprocess, "run", without_lsof)
    if problem == "locked":
        git(app, "worktree", "lock", str(task))
    if problem == "unregistered":
        (task / ".git").unlink()

    if problem == "local-activity":
        with subprocess.Popen(["cat"], cwd=task, stdin=subprocess.PIPE) as process:
            try:
                assert remove() == 2
            finally:
                process.terminate()
    elif problem == "unconfirmed":
        assert run_worktree("remove", "test workspace", "app", "fix") == 2
    else:
        assert remove() == 2

    assert task.exists()
    assert (task / ".claude/skills/demo").is_symlink()
    assert {"dirty": "changes", "staged": "changes", "ignored": "ignored",
            "modified-output": "modified installation", "locked": "locked",
            "unregistered": "registered", "unconfirmed": "confirmation",
            "local-activity": "local activity", "hidden-change": "hidden index entries",
            "missing-lsof": "local activity is unknown"}[problem] in capsys.readouterr().err


@pytest.mark.parametrize(("evidence", "expected"), [
    ("active-child", "active"), ("missing-path", "unknown"), ("cursor-loop", "unknown"),
    ("detached-other", None), ("root-thread", None), ("unavailable", "unknown"),
    ("standalone-override", "active"), ("settled-detail", None), ("wrong-project", "unknown"),
])
def test_remove_uses_t3_thread_details(lifecycle, capsys, evidence, expected):
    app, task = lifecycle
    assert create() == 0
    alias = app.parent / "alias"
    alias.symlink_to(app)
    worktree_alias = task.with_name("alias")
    worktree_alias.symlink_to(task)
    detached = app.parent / "detached"
    if evidence == "detached-other":
        git(app, "worktree", "add", "--detach", str(detached))
    calls = []

    def call(tool, args):
        calls.append((tool, args))
        if tool == "t3_project_list":
            if not args:
                return {"projects": [], "nextCursor": 1}
            return {"projects": [{"id": "p", "workspaceRoot": str(alias)}], "nextCursor": None}
        if tool == "t3_thread_list":
            assert args["projectId"] == "p"
            assert args["includeSubagents"] is True
            if "cursor" not in args or evidence == "cursor-loop":
                return {"threads": [{"threadId": "parent", "projectId": "p",
                                     "settled": False, "status": "idle"}],
                        "nextCursor": 1, "total": 2}
            return {"threads": [{"threadId": "child", "projectId": "p",
                                 "settled": evidence != "settled-detail", "status": "idle"}],
                    "nextCursor": None, "total": 2}
        assert tool == "t3_thread_read"
        assert args["beforePosition"] == 0
        thread_id = args["threadId"]
        if thread_id == "parent":
            return {"thread": {"threadId": thread_id, "projectId": "p", "status": "idle",
                               "settled": True, "worktreePath": None}}
        if evidence == "unavailable":
            raise OSError("Unavailable")
        detail = {"threadId": thread_id, "projectId": "other" if evidence == "wrong-project" else "p",
                  "status": "idle", "settled": evidence == "settled-detail", "branch": None}
        if evidence != "missing-path":
            detail["worktreePath"] = {
                "root-thread": None, "detached-other": str(detached),
            }.get(evidence, str(worktree_alias))
        return {"thread": detail}

    confirmation = ("--confirm-standalone-idle" if evidence == "standalone-override"
                    else "--confirm-no-external-sessions")
    result = remove(call_t3=call, confirmation=confirmation)
    assert result == (0 if expected is None else 2)
    assert task.exists() == bool(expected)
    if expected:
        assert expected in capsys.readouterr().err
        assert (task / ".agents/skills/demo").is_symlink()
    assert ("t3_project_list", {"cursor": 1}) in calls
    assert all(tool in {"t3_project_list", "t3_thread_list", "t3_thread_read"} for tool, _ in calls)
    if evidence == "detached-other":
        assert detached.is_dir()


def test_remove_preserves_ignored_file_created_during_marker_write(lifecycle, capsys, monkeypatch):
    from scripts.ai_skills_lib import install

    app, task = lifecycle
    assert create() == 0
    with (app / ".git/info/exclude").open("a") as exclude:
        exclude.write("/local.txt\n")

    apply = install.apply_install

    def add_ignored_file(root, changes):
        result = apply(root, changes)
        if any("worktree-removals" in change.path.parts for change in changes):
            (task / "local.txt").write_text("keep this content")
        return result

    monkeypatch.setattr(install, "apply_install", add_ignored_file)
    assert remove() == 2
    assert "ignored user file" in capsys.readouterr().err
    assert (task / "local.txt").read_text() == "keep this content"
    assert str(task) in git(app, "worktree", "list", "--porcelain")
    assert not task.with_name(".retiring-fix").exists()


@pytest.mark.parametrize("resume_at", ["marker", "move", "staged-scan"])
def test_remove_restores_checkout_when_t3_thread_resumes(
    lifecycle, capsys, monkeypatch, resume_at,
):
    from scripts.ai_skills_lib import checkouts, install

    app, task = lifecycle
    assert create() == 0
    resumed = False
    reads = 0

    def call(tool, args):
        nonlocal reads
        if tool == "t3_project_list":
            return {"projects": [{"id": "p", "workspaceRoot": str(app)}], "nextCursor": None}
        if tool == "t3_thread_list":
            return {"threads": [{"threadId": "thread", "projectId": "p"}],
                    "nextCursor": None, "total": 1}
        assert tool == "t3_thread_read"
        reads += 1
        return {"thread": {"threadId": "thread", "projectId": "p",
                           "status": "running" if resumed else "idle",
                           "settled": not resumed, "worktreePath": str(task)}}

    if resume_at == "marker":
        apply = install.apply_install

        def resume_after_marker(root, changes):
            nonlocal resumed
            result = apply(root, changes)
            if any("worktree-removals" in change.path.parts for change in changes):
                resumed = True
            return result

        monkeypatch.setattr(install, "apply_install", resume_after_marker)
    else:
        git_call = checkouts.git
        retired = task.with_name(".retiring-fix") / task.name

        def resume_during_git_call(path, *args, **kwargs):
            nonlocal resumed
            result = git_call(path, *args, **kwargs)
            if resume_at == "move" and args[:2] == ("worktree", "move"):
                resumed = True
            if resume_at == "staged-scan" and path == retired and args[0] == "ls-files":
                resumed = True
            return result

        monkeypatch.setattr(checkouts, "git", resume_during_git_call)
    assert remove(call_t3=call, confirmation="--confirm-no-external-sessions") == 2
    assert "active T3 session" in capsys.readouterr().err
    assert reads >= 2
    assert (task / "tracked").is_file()
    assert str(task) in git(app, "worktree", "list", "--porcelain")
    assert not task.with_name(".retiring-fix").exists()


def test_verify_requires_a_registered_workspace_worktree(lifecycle, workspace, capsys):
    app, task = lifecycle
    outside = add_worktree(app, workspace / "projects/app/.worktrees/fix")
    args = ("verify", "test workspace", "app", "fix")
    assert run_worktree(*args) == 2
    assert "not a registered workspace worktree" in capsys.readouterr().err
    assert create() == 0
    capsys.readouterr()
    assert run_worktree(*args) == 0
    assert capsys.readouterr().out == f"{task}\n"
    assert outside.is_dir()


def test_remove_leaves_preexisting_retirement_path_alone(lifecycle, workspace, capsys):
    from scripts.ai_skills_lib.checkouts import removal_marker

    app, task = lifecycle
    assert create() == 0
    reserved = task.with_name(".retiring-fix")
    other = add_worktree(app, reserved / task.name)
    (other / "local").write_text("unrelated data")
    assert remove() == 2
    assert "retirement path is occupied" in capsys.readouterr().err
    assert not removal_marker(workspace.parents[1], task).exists()
    assert task.is_dir()
    assert (other / "local").read_text() == "unrelated data"

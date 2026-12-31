from __future__ import annotations

import json
import os
import signal
import subprocess
from pathlib import Path

import pytest

from scripts import sync_native_agents
from scripts.ai_skills_lib import install, workspace

CONFIG = "skills: [demo]\nagents: [helper]\n"
SKILL = Path(".agents/skills/demo")
CLAUDE_SKILL = Path(".claude/skills/demo")
AGENT = Path(".codex/agents/helper.toml")


def git(path, *args):
    return subprocess.run(
        ["git", "-C", str(path), "-c", "core.hooksPath=/dev/null", *args],
        capture_output=True,
        check=True,
        text=True,
    ).stdout


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    home = root / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    outer = root / "outer"
    outer.mkdir()
    monkeypatch.setenv("AI_SKILLS_REPO", str(outer))
    git(outer, "init")
    git(outer, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
        "commit", "--allow-empty", "-m", "Seed fixture")
    source = outer / "skills/demo/demo"
    source.mkdir(parents=True)
    (source / "SKILL.md").touch()
    selected = outer / "workspaces/demo"
    (selected / "projects").mkdir(parents=True)
    (selected / "workspace.yml").write_text(CONFIG)
    git(selected, "clone", "--local", str(outer), "projects/app")
    git(selected, "clone", "--local", str(outer), "projects/infra")
    app = selected / "projects/app"
    linked = selected / "worktrees/app/fix"
    git(app, "worktree", "add", "--detach", str(linked))
    agent = sync_native_agents.NativeAgent("helper", Path("helper.md"), "Helper.", (), (), {}, {})
    monkeypatch.setattr(workspace, "load_agents", lambda: [agent])
    monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "Synthetic instructions.\n")
    return outer, selected, app, linked


def sync(*args):
    return workspace.sync_main(list(args))


def test_check_apply_and_repeat_with_exact_shared_exclusions(checkout):
    outer, selected, app, linked = checkout
    exclude = app / ".git/info/exclude"
    original = b"# keep CRLF\r\n/unmanaged-cache\r\n# no trailing newline"
    exclude.write_bytes(original)
    sibling = linked / SKILL.parent / "personal"
    sibling.parent.mkdir(parents=True)
    sibling.touch()

    assert sync("--check") == 1
    assert not (outer / ".sync").exists()
    assert not (app / SKILL.parent).exists()
    assert exclude.read_bytes() == original
    assert sync() == 0
    assert (app / SKILL).is_symlink()
    assert (linked / SKILL).is_symlink()
    assert (linked / AGENT).is_file()
    assert (selected / "projects/infra" / SKILL).is_symlink()
    rules = exclude.read_bytes()
    assert original in rules
    assert rules.count(b"/.agents/skills/demo\r\n") == 1
    assert not rules.replace(b"\r\n", b"").count(b"\n")
    assert git(app, "status", "--porcelain") == ""
    assert git(linked, "status", "--porcelain", "--untracked-files=all") == (
        "?? .agents/skills/personal\n"
    )
    receipt, = (outer / ".sync").glob("*.json")
    assert str(outer) not in receipt.read_text()
    paths = [exclude, app / AGENT, linked / SKILL, receipt]
    snapshots = [path.lstat() for path in paths]
    assert sync("--check") == sync() == 0
    assert [path.lstat().st_ino for path in paths] == [stat.st_ino for stat in snapshots]

    (selected / "workspace.yml").write_text("{}\n")
    assert sync() == 0
    assert exclude.read_bytes() == original
    assert sibling.is_file()
    assert not (linked / SKILL).is_symlink()
    assert not (app / AGENT).exists()
    assert sync("--check") == 0


def test_repairs_missing_link(checkout):
    _, _, app, _ = checkout
    assert sync() == 0
    path = app / SKILL
    target = os.readlink(path)
    path.unlink()

    assert sync("--check") == 1
    assert not path.is_symlink()
    assert sync() == 0
    assert os.readlink(path) == target


@pytest.mark.parametrize("stale", [False, True])
def test_preserves_modified_generated_file_before_any_write(checkout, capsys, stale):
    _, selected, app, linked = checkout
    assert sync() == 0
    (app / AGENT).write_text("personal edit")
    (linked / SKILL).unlink()
    if stale:
        (selected / "workspace.yml").write_text("{}\n")

    assert sync("--check") == sync() == 2
    assert str(app / AGENT) in capsys.readouterr().err
    assert (app / AGENT).read_text() == "personal edit"
    assert not (linked / SKILL).is_symlink()
    assert (app / SKILL).is_symlink()


@pytest.mark.parametrize("same_target", [True, False])
def test_preserves_unmanaged_links_even_with_the_same_target_or_a_broken_target(
    checkout, same_target
):
    outer, _, app, linked = checkout
    path = linked / SKILL
    path.parent.mkdir(parents=True)
    source = outer / "skills/demo/demo" if same_target else outer / "absent"
    target = os.path.relpath(source, path.parent)
    path.symlink_to(target)

    assert sync("--check") == sync() == 2
    assert os.readlink(path) == target
    assert not (app / SKILL.parent).exists()
    assert not (outer / ".sync").exists()


def test_removes_owned_broken_link_and_already_missing_stale_entry(checkout):
    outer, selected, app, _ = checkout
    assert sync() == 0
    (outer / "skills/demo/demo").rename(outer / "removed-skill")
    (app / CLAUDE_SKILL).unlink()
    (selected / "workspace.yml").write_text("{}\n")

    assert (app / SKILL).is_symlink()
    assert not (app / SKILL).exists()
    assert sync() == 0
    assert not (app / SKILL).is_symlink()
    assert not (app / CLAUDE_SKILL).is_symlink()
    assert sync("--check") == 0


def test_rejects_tracked_destination_in_linked_index_even_if_missing(checkout, capsys):
    outer, _, app, linked = checkout
    destination = linked / AGENT
    destination.parent.mkdir(parents=True)
    destination.touch()
    git(linked, "add", str(AGENT))
    destination.unlink()

    assert sync("--check") == sync() == 2
    assert "tracked" in capsys.readouterr().err
    assert not (app / SKILL.parent).exists()
    assert not (outer / ".sync").exists()


def test_rejects_ineffective_exclusion_in_linked_checkout(checkout, capsys):
    outer, _, app, linked = checkout
    rules = linked / ".gitignore"
    original = b"# keep\n!/.agents/skills/demo\n"
    rules.write_bytes(original)
    git(linked, "add", ".gitignore")

    assert sync("--check") == sync() == 2
    assert "exclusion" in capsys.readouterr().err
    assert rules.read_bytes() == original
    assert not (app / SKILL.parent).exists()
    assert not (outer / ".sync").exists()


@pytest.mark.parametrize("edit_during_failure", [False, True])
def test_rolls_back_first_link_after_a_failed_write(checkout, monkeypatch, edit_during_failure):
    outer, _, app, _ = checkout
    original = install.replace_entry
    written = []

    def fail_after_one(path, before, after, **kwargs):
        if written and after is not None:
            if edit_during_failure:
                written[0].unlink()
                written[0].write_text("concurrent edit")
            raise OSError("injected failure")
        result = original(path, before, after, **kwargs)
        if after is not None:
            assert path.is_symlink()
            written.append(path)
        return result

    exclude = app / ".git/info/exclude"
    rules = exclude.read_bytes()
    monkeypatch.setattr(install, "replace_entry", fail_after_one)
    assert sync() == 2
    assert len(written) == 1
    assert exclude.read_bytes() == rules
    assert not (outer / ".sync").exists()
    if edit_during_failure:
        assert written[0].read_text() == "concurrent edit"
    else:
        assert not written[0].is_symlink()
        assert not (app / SKILL.parent).exists()


def test_updates_owned_native_outputs_and_preserves_unmanaged_exclude_lines(checkout, monkeypatch):
    outer, _, app, linked = checkout
    assert sync() == 0
    exclude = app / ".git/info/exclude"
    unrelated = b"# personal edit\r\n/other-cache"
    exclude.write_bytes(exclude.read_bytes() + unrelated)
    assert sync("--check") == 0

    new_source = outer / "skills/relocated/demo"
    new_source.parent.mkdir()
    (outer / "skills/demo/demo").rename(new_source)
    monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "Revised instructions.\n")

    assert sync("--check") == 1
    assert sync() == 0
    assert (app / SKILL).resolve() == (linked / SKILL).resolve() == new_source
    assert "Revised instructions." in (app / AGENT).read_text()
    assert exclude.read_bytes().endswith(unrelated)
    assert sync("--check") == 0


def test_rejects_modified_exclude_block_before_removing_stale_install(checkout, capsys):
    _, selected, app, _ = checkout
    assert sync() == 0
    exclude = app / ".git/info/exclude"
    edited = exclude.read_bytes().replace(b"/.agents/skills/demo", b"/.agents/skills/personal")
    exclude.write_bytes(edited)
    (selected / "workspace.yml").write_text("{}\n")

    assert sync("--check") == sync() == 2
    assert "modified sync block" in capsys.readouterr().err
    assert (app / SKILL).is_symlink()
    assert exclude.read_bytes() == edited


def test_failed_receipt_write_restores_existing_outputs_and_excludes(checkout, monkeypatch):
    outer, selected, app, _ = checkout
    assert sync() == 0
    exclude = app / ".git/info/exclude"
    rules = exclude.read_bytes()
    target = os.readlink(app / SKILL)
    agent = (app / AGENT).read_bytes()
    receipt, = (outer / ".sync").glob("*.json")
    records = receipt.read_bytes()
    (selected / "workspace.yml").write_text("{}\n")
    original = install.replace_entry

    def fail_receipt(path, before, content, **kwargs):
        if path == receipt:
            raise OSError("injected receipt write failure")
        return original(path, before, content, **kwargs)

    monkeypatch.setattr(install, "replace_entry", fail_receipt)

    assert sync() == 2
    assert receipt.read_bytes() == records
    assert exclude.read_bytes() == rules
    assert os.readlink(app / SKILL) == target
    assert (app / AGENT).read_bytes() == agent


def test_shared_exclude_rejects_unmanaged_exact_path_in_unrelated_worktree(checkout, capsys):
    outer, _, app, _ = checkout
    outside = outer.parent / "unrelated worktree"
    git(app, "worktree", "add", "--detach", str(outside))
    unmanaged = outside / SKILL
    unmanaged.parent.mkdir(parents=True)
    unmanaged.write_text("Personal skill")
    exclude = app / ".git/info/exclude"
    original = exclude.read_bytes()

    assert sync("--check") == sync() == 2
    assert str(unmanaged) in capsys.readouterr().err
    assert git(outside, "status", "--porcelain", "--untracked-files=all") == (
        "?? .agents/skills/demo\n"
    )
    assert exclude.read_bytes() == original
    assert not (app / SKILL).is_symlink()
    assert not (outer / ".sync").exists()


def test_preserves_ownership_while_a_clone_is_undiscovered(checkout):
    outer, selected, _, _ = checkout
    assert sync() == 0
    receipt, = (outer / ".sync").glob("*.json")
    original = receipt.read_bytes()
    infra = selected / "projects/infra"
    elsewhere = outer.parent / "temporarily moved"
    infra.rename(elsewhere)

    assert sync("--check") == sync() == 0
    assert receipt.read_bytes() == original
    elsewhere.rename(infra)
    assert sync("--check") == sync() == 0

    (selected / "workspace.yml").write_text("{}\n")
    assert sync() == 0
    assert not (infra / SKILL).is_symlink()


def test_rolls_back_published_link_when_stage_cleanup_fails(checkout, monkeypatch, capsys):
    outer, _, app, _ = checkout
    cleanup = install.shutil.rmtree
    failures = []

    def fail_first_cleanup(directory):
        if not failures:
            assert (app / SKILL).is_symlink()
            failures.append(directory.name)
            cleanup(directory)
            raise OSError("injected post-publication cleanup failure")
        return cleanup(directory)

    monkeypatch.setattr(install.shutil, "rmtree", fail_first_cleanup)

    assert sync() == 2
    assert "injected post-publication cleanup failure" in capsys.readouterr().err
    assert len(failures) == 1
    assert not (app / SKILL).is_symlink()
    assert not (outer / ".sync").exists()


@pytest.mark.parametrize(
    "operation", ["replace", "replace_inode", "replace_twice", "remove", "rollback", "rollback_replace"]
)
def test_preserves_edit_at_the_mutation_boundary(checkout, monkeypatch, capsys, operation):
    outer, selected, app, _ = checkout
    if operation != "rollback":
        assert sync() == 0

    destination = app / AGENT
    receipt = outer / ".sync/receipt.json"
    if operation == "remove":
        (selected / "workspace.yml").write_text("{}\n")
    elif operation.startswith("replace"):
        monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "New instructions.\n")
    else:
        if operation == "rollback_replace":
            monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "New instructions.\n")
        original = install.replace_entry

        def fail_receipt(path, *args, **kwargs):
            if path == receipt:
                raise OSError("injected receipt failure")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(install, "replace_entry", fail_receipt)

    edited = []
    exchange = install.rename_without_overwrite
    applied_replacement = False

    def inject():
        if operation == "replace_inode":
            replacement = destination.with_name("replacement.toml")
            replacement.write_text("Concurrent personal edit")
            replacement.replace(destination)
        else:
            destination.write_text("Concurrent personal edit")
        edited.append(destination.stat().st_ino)

    def exchange_at_boundary(src, dst, **kwargs):
        nonlocal applied_replacement
        if dst == destination and kwargs.get("exchange") and operation == "rollback_replace":
            if applied_replacement:
                inject()
            applied_replacement = True
        if dst == destination and kwargs.get("exchange") and operation.startswith("replace"):
            inject()
            exchange(src, dst, **kwargs)
            if operation == "replace_twice":
                destination.write_text("Second edit during recovery")
        else:
            if src == destination and operation in ("remove", "rollback"):
                inject()
            exchange(src, dst, **kwargs)

    monkeypatch.setattr(install, "rename_without_overwrite", exchange_at_boundary)
    assert sync() == 2
    assert len(edited) == 1
    errors = capsys.readouterr().err
    if operation.startswith("rollback"):
        assert "rollback left changed" in errors
    else:
        assert "changed during sync" in errors
    if operation == "replace_twice":
        saved, = destination.parent.glob(".ai-skills-*/entry")
        assert str(saved.parent) in errors
        assert saved.read_text() == "Concurrent personal edit"
        assert saved.stat().st_ino == edited[0]
        assert destination.read_text() == "Second edit during recovery"
    else:
        assert destination.read_text() == "Concurrent personal edit"
        assert destination.stat().st_ino == edited[0]


@pytest.mark.parametrize("already_synced", [False, True])
def test_shared_exclude_allows_files_that_are_already_ignored(checkout, already_synced):
    outer, _, app, _ = checkout
    outside = outer.parent / "unrelated worktree"
    git(app, "worktree", "add", "--detach", str(outside))
    exclude = app / ".git/info/exclude"
    if already_synced:
        assert sync() == 0
    else:
        (outside / ".gitignore").write_text("/.agents/skills/demo\n")
    unmanaged = outside / SKILL
    unmanaged.parent.mkdir(parents=True)
    unmanaged.write_text("Personal skill")
    assert git(outside, "check-ignore", str(SKILL)) == str(SKILL) + "\n"
    original = exclude.read_bytes()
    inode = exclude.stat().st_ino

    assert sync("--check") == (0 if already_synced else 1)
    assert sync() == sync("--check") == 0
    assert unmanaged.read_text() == "Personal skill"
    if already_synced:
        assert exclude.read_bytes() == original
        assert exclude.stat().st_ino == inode


def test_rollback_preserves_a_directory_replaced_at_the_removal_boundary(
    checkout, monkeypatch, capsys
):
    outer, _, app, _ = checkout
    destination = app / SKILL.parent
    moved = outer.parent / "moved skill directory"
    relocate = install.rename_without_overwrite
    rmdir = os.rmdir
    replace = install.replace_entry
    injected = []

    def fail_receipt(path, *args, **kwargs):
        if path == outer / ".sync/receipt.json":
            raise OSError("injected receipt failure")
        return replace(path, *args, **kwargs)

    def inject_directory():
        destination.rename(moved)
        destination.mkdir()
        injected.append(destination.stat().st_ino)

    def rename_at_boundary(src, dst, **kwargs):
        if Path(src) == destination and not injected:
            inject_directory()
        return relocate(src, dst, **kwargs)

    def rmdir_at_boundary(path, **kwargs):
        if Path(path) == destination and not injected:
            inject_directory()
        return rmdir(path, **kwargs)

    monkeypatch.setattr(install, "replace_entry", fail_receipt)
    monkeypatch.setattr(install, "rename_without_overwrite", rename_at_boundary)
    monkeypatch.setattr(os, "rmdir", rmdir_at_boundary)

    assert sync() == 2
    assert "injected receipt failure" in capsys.readouterr().err
    assert len(injected) == 1
    assert destination.stat().st_ino == injected[0]
    assert list(destination.iterdir()) == []
    assert not (outer / ".sync").exists()


def test_unchanged_shared_exclude_preserves_an_explicitly_visible_unmanaged_file(checkout):
    outer, _, app, _ = checkout
    outside = outer.parent / "unrelated worktree"
    git(app, "worktree", "add", "--detach", str(outside))
    assert sync() == 0
    destination = outside / SKILL
    destination.parent.mkdir(parents=True)
    destination.write_text("Personal skill")
    (outside / ".gitignore").write_text("!/.agents/skills/demo\n")
    status = git(outside, "status", "--porcelain", "--untracked-files=all")
    assert "?? .agents/skills/demo\n" in status

    assert sync("--check") == sync() == 0
    assert git(outside, "status", "--porcelain", "--untracked-files=all") == status
    assert destination.read_text() == "Personal skill"


@pytest.mark.parametrize("occupied_again", [False, True])
def test_sigint_after_directory_capture_preserves_user_files(
    checkout, monkeypatch, capsys, occupied_again
):
    outer, _, app, _ = checkout
    destination = app / SKILL.parent
    relocate = install.rename_without_overwrite
    replace = install.replace_entry
    captures = []

    def fail_receipt(path, *args, **kwargs):
        if path == outer / ".sync/receipt.json":
            raise OSError("injected receipt failure")
        return replace(path, *args, **kwargs)

    def interrupt_capture(src, dst, **kwargs):
        if src != destination or captures:
            return relocate(src, dst, **kwargs)
        (src / "personal").write_text("Personal skill")
        relocate(src, dst, **kwargs)
        captures.append(dst)
        if occupied_again:
            destination.mkdir()
            (destination / "new").write_text("New entry")
        signal.raise_signal(signal.SIGINT)

    previous = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(install, "replace_entry", fail_receipt)
    monkeypatch.setattr(install, "rename_without_overwrite", interrupt_capture)

    assert sync() == 2
    assert signal.getsignal(signal.SIGINT) == previous
    error = capsys.readouterr().err
    assert "injected receipt failure" in error
    assert "sync interrupted" in error
    saved, = captures
    if occupied_again:
        assert (destination / "new").read_text() == "New entry"
        assert (saved / "personal").read_text() == "Personal skill"
        assert str(saved.parent) in error
    else:
        assert (destination / "personal").read_text() == "Personal skill"
        assert not saved.parent.exists()
    assert not (outer / ".sync").exists()


@pytest.mark.parametrize("operation", ["create", "replace", "remove", "receipt"])
def test_sigint_at_file_publication_recovers_the_actual_entry(checkout, monkeypatch, operation):
    outer, selected, app, _ = checkout
    receipt = outer / ".sync/receipt.json"
    destination = {"create": app / SKILL, "receipt": receipt}.get(operation, app / AGENT)
    previous_receipt = None
    if operation in ("replace", "remove"):
        assert sync() == 0
        previous_receipt = receipt.read_bytes()
    if operation == "remove":
        (selected / "workspace.yml").write_text("{}\n")
    elif operation == "replace":
        monkeypatch.setattr(sync_native_agents, "read_agent_body", lambda _: "New instructions.\n")

    injected = []
    link = os.link
    relocate = install.rename_without_overwrite

    def interrupt_link(src, dst, **kwargs):
        link(src, dst, **kwargs)
        if dst == destination and operation in ("create", "receipt"):
            injected.append(dst)
            signal.raise_signal(signal.SIGINT)

    def interrupt_rename(src, dst, **kwargs):
        at_boundary = not injected and (
            (operation == "remove" and src == destination)
            or (operation == "replace" and dst == destination)
        )
        if at_boundary:
            destination.write_text("Concurrent personal edit")
        relocate(src, dst, **kwargs)
        if at_boundary:
            injected.append(destination)
            signal.raise_signal(signal.SIGINT)

    previous = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(os, "link", interrupt_link)
    monkeypatch.setattr(install, "rename_without_overwrite", interrupt_rename)

    assert sync() == 2
    assert signal.getsignal(signal.SIGINT) == previous
    assert injected == [destination]
    if operation in ("create", "receipt"):
        assert not (app / SKILL).is_symlink()
        assert not receipt.exists()
    else:
        assert destination.read_text() == "Concurrent personal edit"
        assert receipt.read_bytes() == previous_receipt


def test_workspace_hook_registration(checkout, monkeypatch):
    outer, *_ = checkout
    home = outer.parent / "custom codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    path = home / "hooks.json"
    assert sync("--check") == 1
    assert not home.exists()
    home.mkdir()
    existing = {"hooks": [{"type": "command", "command": "echo not codex_workspace.py"}]}
    path.write_text(json.dumps({"hooks": {"SessionStart": [existing], "Stop": [existing]}}))
    path.chmod(0o600)

    assert sync() == 0
    saved = path.read_bytes()
    hook = {"type": "command", "command": f"python3 -I {outer}/scripts/codex_workspace.py", "timeout": 5}
    assert json.loads(saved)["hooks"] == {"SessionStart": [existing, {"hooks": [hook]}], "Stop": [existing]}
    assert path.stat().st_mode & 0o777 == 0o600
    assert not (home / "config.toml").exists()
    assert sync("--check") == sync() == 0
    assert path.read_bytes() == saved
    path.unlink()
    assert sync("--check") == 1
    assert not path.exists()
    assert sync() == 0
    assert sync("--check") == 0


@pytest.mark.parametrize("content", [
    "invalid", '{"hooks": {}, "hooks": {}}', '{"hooks":{"SessionStart":{}}}',
    '{"hooks":{"SessionStart":[{"hooks":[{"command":"python3 /old/codex_workspace.py"}]}]}}',
])
def test_invalid_hook_configuration_stops_sync(checkout, content):
    _, _, app, _ = checkout
    path = Path.home() / ".codex/hooks.json"
    path.parent.mkdir()
    path.write_text(content)
    assert sync("--check") == sync() == 2
    assert path.read_text() == content
    assert not (app / SKILL).exists()


def test_symlinked_codex_home_and_custom_timeout(checkout):
    home = Path.home() / ".codex"
    target = Path.home() / "actual"
    target.mkdir()
    home.symlink_to(target, target_is_directory=True)
    path = target / "hooks.json"

    assert sync("--check") == 1
    assert sync() == 0
    assert home.is_symlink()
    config = json.loads(path.read_text())
    group = config["hooks"]["SessionStart"][0]
    group["hooks"][0]["timeout"] = 10
    path.write_text(json.dumps(config))
    assert sync("--check") == sync() == 0
    assert json.loads(path.read_text()) == config

    group["matcher"] = "resume"
    path.write_text(json.dumps(config))
    assert sync("--check") == sync() == 2
    assert json.loads(path.read_text()) == config


def test_sync_refuses_symlinked_hooks_file(checkout):
    path = Path.home() / ".codex/hooks.json"
    path.parent.mkdir()
    target = Path.home() / "personal.json"
    target.write_text("{}")
    path.symlink_to(target)

    assert sync("--check") == sync() == 2
    assert path.is_symlink()
    assert target.read_text() == "{}"


def test_provider_installs_stay_inside_workspace(checkout, monkeypatch):
    import sys
    from scripts.ai_skills_lib import local_skills

    outer, selected, app, linked = checkout
    (selected / "workspace.yml").write_text("discovery: workspace\n" + CONFIG)
    other = outer / "workspaces/another"
    (other / "projects").mkdir(parents=True)
    (other / "workspace.yml").write_text(CONFIG)
    git(other, "clone", "--local", str(outer), "projects/second")
    assert sync() == 0
    monkeypatch.chdir(linked)
    command = """
import os
from pathlib import Path
for key, name in [('HOME', '.agents/skills/shared'), ('CODEX_HOME', 'skills/code'),
                  ('CLAUDE_CONFIG_DIR', 'skills/chat')]:
    target = Path(os.environ[key]) / name
    target.mkdir(parents=True)
    (target / 'SKILL.md').touch()
"""
    monkeypatch.setattr(sys, "argv", ["workspace-skills", "--", sys.executable, "-c", command])
    assert local_skills.main() == 0
    assert not list(local_skills.global_skills(Path.home()))
    for name in ("shared", "code", "chat"):
        for folder in (".claude/skills", ".agents/skills"):
            assert (selected / folder / name).resolve(strict=True) == selected / "skills" / name
            for project in (app, linked, selected / "projects/infra"):
                assert not (project / folder / name).is_symlink()
            assert not (other / "projects/second" / folder / name).is_symlink()
    assert sync("--check") == 0
    assert local_skills.main() == 1
    assert sync("--check") == 0


def test_local_skill_conflict_and_global_detection(checkout):
    from scripts.ai_skills_lib import local_skills

    outer, selected, app, linked = checkout
    skill = Path.home() / ".agents/skills/example"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").touch()
    assert list(local_skills.global_skills(Path.home())) == [skill]
    (app / ".claude/skills/example").mkdir(parents=True)
    with pytest.raises(ValueError, match="conflicting filesystem entry"):
        local_skills.install(outer, selected, [str(skill)])
    assert not (selected / "skills/example").exists()
    assert not (linked / ".agents/skills/example").is_symlink()
    assert not list(selected.glob(".install-*"))

def test_migrate_checkout_defaults_to_workspace_preserves_project_extras(checkout):
    outer, selected, app, linked = checkout
    assert sync() == 0
    assert (linked / AGENT).exists()
    (selected / "workspace.yml").write_text(
        "discovery: workspace\nskills: [demo]\nprojects:\n  app:\n    agents: [helper]\n"
    )
    assert sync() == 0
    assert (selected / SKILL).is_symlink()
    assert (selected / CLAUDE_SKILL).is_symlink()
    for checkout_dir in (app, linked, selected / "projects/infra"):
        assert not (checkout_dir / SKILL).is_symlink()
        assert (checkout_dir / AGENT).exists() == (checkout_dir in (app, linked))
    (selected / "workspace.yml").write_text("discovery: workspace\n" + CONFIG)
    assert sync() == 0
    assert (selected / AGENT).is_file()
    assert not (linked / AGENT).exists()
    assert sync("--check") == 0

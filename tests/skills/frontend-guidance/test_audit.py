import subprocess
from pathlib import Path

import pytest

AUDIT = Path(__file__).resolve().parents[3] / "skills/abilities/frontend-guidance/scripts/audit.mjs"


def audit(tmp_path, content, *args):
    page = tmp_path / "page.html"
    page.write_text(f'<!doctype html><html lang="en"><title>Audit</title><body>{content}</body></html>')
    return subprocess.run(
        ["node", str(AUDIT), str(page), *args],
        capture_output=True, text=True, timeout=45,
    )


def test_compact_controls_and_deliberate_layout_are_allowed(tmp_path):
    result = audit(tmp_path, '<button style="height:32px">Save</button><button>Cancel</button>')
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "PASS"


def test_accessibility_failures(tmp_path):
    result = audit(tmp_path, '<button></button><input><img src="missing"><p style="color:#ddd">Text</p>')
    assert result.returncode == 1
    assert result.stderr.startswith("FAIL")
    for rule in ("button-name", "label", "image-alt", "color-contrast"):
        assert rule in result.stderr, result.stderr


def test_scope_includes_every_match_and_excludes_other_regions(tmp_path):
    result = audit(tmp_path, '<input><section>OK</section><section><button></button></section>',
                   "--scope", "section")
    assert result.returncode == 1
    assert "button-name" in result.stderr
    assert "320 light label " not in result.stderr


def test_each_theme_and_viewport(tmp_path):
    page = """<style>button {display:none}
        @media (min-width:800px) and (prefers-color-scheme:dark) {button {display:block}}
        </style><main>Content<button></button></main>"""
    result = audit(tmp_path, page, "--themes", "light,dark", "--viewports", "375,1024")
    assert result.returncode == 1
    assert "1024 dark button-name" in result.stderr
    assert result.stderr.count("button-name") == 1


@pytest.mark.parametrize("args", [("--scope", "#missing"), ("--viewports", "0"), ("--themes", "unknown")])
def test_unexecuted_checks_fail(tmp_path, args):
    result = audit(tmp_path, "<main>OK</main>", *args)
    assert result.returncode == 1
    assert result.stderr.startswith("FAIL")


@pytest.mark.parametrize("gap,expected", [(0, 1), (32, 0)])
def test_small_touch_targets_depend_on_spacing(tmp_path, gap, expected):
    result = audit(tmp_path, f"""
        <style>button {{width:16px;height:16px;padding:0;margin-right:{gap}px}}</style>
        <button aria-label="Add"></button><button aria-label="Remove"></button>""")
    assert result.returncode == expected, result.stderr
    if expected:
        assert "target-size" in result.stderr

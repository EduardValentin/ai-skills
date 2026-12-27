from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import scripts.sync_native_agents as sync_native_agents


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = REPOSITORY_ROOT / "scripts" / "sync_native_agents.py"


def run_sync(
    repo: Path,
    home: Path,
    *args: str,
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["AI_SKILLS_REPO"] = str(repo)
    environment["HOME"] = str(home)
    return subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), *args],
        check=False,
        env=environment,
        text=True,
        capture_output=True,
    )


class NativeAgentSyncTests(unittest.TestCase):
    def assert_file_contains(self, path: Path, expected: str) -> None:
        self.assertIn(expected, path.read_text(encoding="utf-8"))

    def test_manifest_parser_accepts_standard_toml_comments_and_multiline_strings(
        self,
    ) -> None:
        manifest = sync_native_agents.parse_manifest(
            '''
version = 1

[[agent]]
id = "demo-mapper"
source = "mapper.md"
description = """Read-only mapper
for implementation scoping."""
groups = ["ticket-workflow"] # Standard TOML inline comment.
'''.lstrip()
        )

        self.assertEqual(manifest["version"], 1)
        self.assertEqual(
            manifest["agent"][0]["description"],
            "Read-only mapper\nfor implementation scoping.",
        )
        self.assertEqual(
            manifest["agent"][0]["groups"],
            ["ticket-workflow"],
        )

    def test_manifest_parser_rejects_duplicate_keys_without_echoing_values(
        self,
    ) -> None:
        private_value = "FAKE_PRIVATE_MANIFEST_VALUE"
        with self.assertRaises(ValueError) as raised:
            sync_native_agents.parse_manifest(
                "\n".join(
                    (
                        "version = 1",
                        f'version = "{private_value}"',
                    )
                )
            )

        self.assertEqual(
            str(raised.exception),
            "invalid native agent manifest TOML",
        )
        self.assertNotIn(private_value, str(raised.exception))

    def test_manifest_loader_rejects_non_table_agent_configuration_safely(
        self,
    ) -> None:
        private_value = "FAKE_PRIVATE_MANIFEST_VALUE"
        cases = (
            (
                f'version = 1\nagent = [1, "{private_value}"]\n',
                "agents/manifest.toml agent entries must be tables",
            ),
            (
                "\n".join(
                    (
                        "version = 1",
                        "[[agent]]",
                        'id = "demo-mapper"',
                        'source = "mapper.md"',
                        'description = "Map code."',
                        f'codex = "{private_value}"',
                    )
                ),
                "demo-mapper.codex must be a table",
            ),
            (
                "\n".join(
                    (
                        "version = 1",
                        "[[agent]]",
                        'id = "demo-mapper"',
                        'source = "mapper.md"',
                        'description = "Map code."',
                        f'claude = "{private_value}"',
                    )
                ),
                "demo-mapper.claude must be a table",
            ),
        )

        for manifest, expected in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as directory:
                repo = Path(directory)
                agents = repo / "agents"
                agents.mkdir()
                (agents / "manifest.toml").write_text(
                    manifest,
                    encoding="utf-8",
                )
                with patch.dict(
                    os.environ,
                    {"AI_SKILLS_REPO": str(repo)},
                ):
                    with self.assertRaises(ValueError) as raised:
                        sync_native_agents.load_agents()

                self.assertEqual(str(raised.exception), expected)
                self.assertNotIn(private_value, str(raised.exception))

    def load_manifest(self, manifest: str) -> list[sync_native_agents.NativeAgent]:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            agents = repo / "agents"
            agents.mkdir()
            (agents / "mapper.md").write_text("# Mapper\n", encoding="utf-8")
            (agents / "manifest.toml").write_text(manifest, encoding="utf-8")
            with patch.dict(os.environ, {"AI_SKILLS_REPO": str(repo)}):
                return sync_native_agents.load_agents()

    def test_tier_resolves_to_each_harness_model(self) -> None:
        agents = self.load_manifest(
            """
version = 1

[tiers.top]
codex = "codex-top"
claude = "claude-top"

[[agent]]
id = "demo-mapper"
tier = "top"
source = "mapper.md"
description = "Map code."

[agent.codex]
sandbox_mode = "read-only"

[[agent]]
id = "demo-sized"
source = "mapper.md"
description = "Sized per dispatch."
""".lstrip()
        )

        tiered, untiered = agents
        self.assertEqual(tiered.codex["model"], "codex-top")
        self.assertEqual(tiered.claude["model"], "claude-top")
        self.assertNotIn("model", untiered.codex)
        self.assertNotIn("model", untiered.claude)

    def test_agents_on_different_tiers_can_share_one_source(self) -> None:
        high, small = self.load_manifest(
            """
version = 1

[tiers.high]
codex = "codex-high"
claude = "claude-high"

[tiers.small]
codex = "codex-small"
claude = "claude-small"

[[agent]]
id = "demo-high"
tier = "high"
source = "mapper.md"
description = "Map code on the high tier."

[[agent]]
id = "demo-small"
tier = "small"
source = "mapper.md"
description = "Map code on the small tier."
""".lstrip()
        )

        self.assertEqual(high.codex["model"], "codex-high")
        self.assertEqual(high.claude["model"], "claude-high")
        self.assertEqual(small.codex["model"], "codex-small")
        self.assertEqual(small.claude["model"], "claude-small")

    def test_tier_rejects_unknown_names_conflicts_and_partial_tables(self) -> None:
        agent = (
            "[[agent]]",
            'id = "demo-mapper"',
            'source = "mapper.md"',
            'description = "Map code."',
        )
        top = ("[tiers.top]", 'codex = "codex-top"', 'claude = "claude-top"')
        cases = (
            (
                ("version = 1", *top, *agent, 'tier = "missing"'),
                "demo-mapper.tier must name a tier defined under [tiers]",
            ),
            (
                ("version = 1", *top, *agent, 'tier = "top"', "[agent.claude]", 'model = "sonnet"'),
                "demo-mapper sets both tier and claude.model",
            ),
            (
                ("version = 1", "[tiers.top]", 'codex = "codex-top"', *agent),
                "tiers.top must set exactly: codex, claude",
            ),
        )

        for lines, expected in cases:
            with self.subTest(expected=expected):
                with self.assertRaises(ValueError) as raised:
                    self.load_manifest("\n".join(lines) + "\n")
                self.assertEqual(str(raised.exception), expected)

    def cache_lifetime_manifest(self, value: str) -> str:
        return "\n".join(
            (
                "version = 1",
                "[[agent]]",
                'id = "demo-mapper"',
                'source = "mapper.md"',
                'description = "Map code."',
                "[agent.claude]",
                f"experimental = {value}",
                "",
            )
        )

    def test_claude_cache_lifetime_renders_into_claude_frontmatter_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            (repo / "agents").mkdir()
            (repo / "agents" / "mapper.md").write_text("# Mapper\n", encoding="utf-8")
            (repo / "agents" / "manifest.toml").write_text(
                self.cache_lifetime_manifest('{ cacheTtl = "1h" }'), encoding="utf-8"
            )
            with patch.dict(os.environ, {"AI_SKILLS_REPO": str(repo)}):
                (agent,) = sync_native_agents.load_agents()
                claude_text = sync_native_agents.render_claude(agent)
                codex_text = sync_native_agents.render_codex(agent)

        self.assertIn('experimental: {"cacheTtl": "1h"}', claude_text)
        self.assertNotIn("cacheTtl", codex_text)

    def test_claude_cache_lifetime_rejects_other_keys_and_values(self) -> None:
        for value in ('{ cacheTtl = "2h" }', '{ other = "1h" }', '"1h"'):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as raised:
                    self.load_manifest(self.cache_lifetime_manifest(value))
                self.assertIn("demo-mapper", str(raised.exception))

    def test_push_check_and_drift_detection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temporary_root = Path(directory)
            repo = temporary_root / "repo"
            home = temporary_root / "home"
            agents = repo / "agents"
            agents.mkdir(parents=True)
            home.mkdir()
            codex_home = home / ".codex"
            codex_home.mkdir()
            (codex_home / "config.toml").write_text(
                """
model = "gpt-5.5"

[agents.existing-agent]
description = "An existing unmanaged agent."
config_file = "agents/existing-agent.toml"
""".lstrip(),
                encoding="utf-8",
            )
            (agents / "mapper.md").write_text(
                "# Mapper\n\nMap code precisely.\n",
                encoding="utf-8",
            )
            (agents / "manifest.toml").write_text(
                """
version = 1

[[agent]]
id = "demo-mapper"
source = "mapper.md"
description = "Read-only mapper for implementation scoping."
groups = ["ticket-workflow"]
preload_skills = ["demo-scope-skill"]

[agent.codex]
model = "gpt-5.4-mini"
model_reasoning_effort = "medium"
sandbox_mode = "read-only"

[agent.claude]
model = "sonnet"
effort = "medium"
permissionMode = "plan"
tools = ["Read", "Glob", "Grep", "Bash"]
color = "cyan"
""".lstrip(),
                encoding="utf-8",
            )

            push = run_sync(repo, home, "push", "--group", "ticket-workflow")
            self.assertEqual(push.returncode, 0, push.stderr or push.stdout)

            codex_agent = home / ".codex" / "agents" / "demo-mapper.toml"
            codex_config = home / ".codex" / "config.toml"
            claude_agent = home / ".claude" / "agents" / "demo-mapper.md"
            self.assert_file_contains(codex_agent, 'sandbox_mode = "read-only"')
            self.assert_file_contains(codex_agent, "developer_instructions = ")
            self.assert_file_contains(
                codex_agent,
                str(
                    home
                    / ".agents"
                    / "skills"
                    / "demo-scope-skill"
                    / "SKILL.md"
                ),
            )
            self.assert_file_contains(codex_agent, "enabled = true")
            self.assert_file_contains(codex_config, "[agents.existing-agent]")
            self.assert_file_contains(
                codex_config,
                "# BEGIN ai-skills native agent registration: demo-mapper",
            )
            self.assert_file_contains(codex_config, "[agents.demo-mapper]")
            self.assert_file_contains(
                codex_config,
                'description = "Read-only mapper for implementation scoping."',
            )
            self.assert_file_contains(
                codex_config,
                'config_file = "agents/demo-mapper.toml"',
            )
            self.assert_file_contains(claude_agent, 'name: "demo-mapper"')
            self.assert_file_contains(claude_agent, 'permissionMode: "plan"')
            self.assert_file_contains(claude_agent, '  - "demo-scope-skill"')
            self.assert_file_contains(claude_agent, "Map code precisely.")

            check = run_sync(repo, home, "check", "--group", "ticket-workflow")
            self.assertEqual(check.returncode, 0, check.stderr or check.stdout)

            codex_agent.write_text(
                codex_agent.read_text(encoding="utf-8") + "# drift\n",
                encoding="utf-8",
            )
            drift = run_sync(repo, home, "check", "--group", "ticket-workflow")
            self.assertNotEqual(drift.returncode, 0)
            self.assertIn("out of sync", drift.stderr)


if __name__ == "__main__":
    unittest.main()

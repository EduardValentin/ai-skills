from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "update_codex_models.py"


class UpdateCodexModelsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.agent = self.home / ".codex/agents/reviewer.toml"
        self.agent.parent.mkdir(parents=True)

    def write_catalogue(self, text: str) -> None:
        catalogue = self.home / ".t3/userdata/model-manifest.json"
        catalogue.parent.mkdir(parents=True)
        catalogue.write_text(text)

    def offer(self, *models: str) -> None:
        self.write_catalogue(json.dumps({"manifest": {"currentModels": {"codex": models}}}))

    def model_after_run(self, pinned: str) -> str:
        template = 'name = "reviewer"\nmodel = "{}"\nmodel_reasoning_effort = "high"\n'
        self.agent.write_text(template.format(pinned))
        subprocess.run(
            [sys.executable, str(SCRIPT)],
            check=True,
            env={**os.environ, "HOME": str(self.home)},
            capture_output=True,
        )
        text = self.agent.read_text()
        model = text.split('model = "')[1].split('"')[0]
        self.assertEqual(text, template.format(model))
        return model

    def test_moves_to_the_newest_model_of_the_same_family(self) -> None:
        self.offer("gpt-6.3-astra", "gpt-6.10-sol", "gpt-7-luna")
        self.assertEqual(self.model_after_run("gpt-6.2-sol"), "gpt-6.10-sol")
        self.assertEqual(self.model_after_run("gpt-6-luna"), "gpt-7-luna")

    def test_keeps_a_model_newer_than_the_catalogue(self) -> None:
        self.offer("gpt-6.2-astra")
        self.assertEqual(self.model_after_run("gpt-6.3-astra"), "gpt-6.3-astra")

    def test_keeps_a_model_whose_family_is_not_offered(self) -> None:
        self.offer("gpt-7-astra")
        self.assertEqual(self.model_after_run("gpt-6.2-sol"), "gpt-6.2-sol")

    def test_changes_nothing_without_a_readable_catalogue(self) -> None:
        self.assertEqual(self.model_after_run("gpt-6.2-sol"), "gpt-6.2-sol")
        self.write_catalogue("{")
        self.assertEqual(self.model_after_run("gpt-6.2-sol"), "gpt-6.2-sol")


if __name__ == "__main__":
    unittest.main()

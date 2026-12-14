"""The two architecture agents keep the house structure and return what the command reads."""

import json
import re
import tomllib

from support import REPO_ROOT, SKILL_DIR, run_node
from test_agnostic_guard import WORD_PATTERN

AGENTS_DIR = REPO_ROOT / "agents"
REVIEWER = AGENTS_DIR / "architecture-reviewer.md"
CLASSIFIER = AGENTS_DIR / "architecture-classifier.md"
NEW_AGENTS = ["architecture-reviewer", "architecture-classifier"]
REMOVED_NAMES = [
    "architecture-coordinator", "architecture-evaluator", "architecture-code-auditor",
    "software-architecture-principles", "ticket-requirements-gathering", "ticket-workflow",
    "visual-validation",
]
CALLER_GROUPS = ["development-workflow", "inspect-architecture-workflow"]
READ_ONLY_TOOLS = ["Read", "Glob", "Grep", "Bash"]
JSON_BLOCK = re.compile(r"^```json\n(.*?)^```", re.MULTILINE | re.DOTALL)

SCHEMA_SCRIPT = """
import { JUDGED_SCHEMA } from "./scripts/lib/findings/intake.mjs";
import { proposalSchema } from "./scripts/lib/checks/proposal.mjs";
import { validateShape } from "./scripts/lib/model/validate-shape.mjs";
const documents = JSON.parse(process.argv[1]);
const schemaOf = (document) => ("findings" in document ? JUDGED_SCHEMA : proposalSchema());
console.log(JSON.stringify({
  findingFields: Object.keys(JUDGED_SCHEMA.properties.findings.items.properties),
  problems: documents.map((document) => validateShape(document, schemaOf(document))),
}));
"""


def schema_report(documents: list[dict]) -> dict:
    result = run_node(SCHEMA_SCRIPT, SKILL_DIR, json.dumps(documents))
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def json_blocks(path) -> list[dict]:
    return [json.loads(block) for block in JSON_BLOCK.findall(path.read_text())]


def test_both_agents_name_no_language_or_tool():
    for path in [REVIEWER, CLASSIFIER]:
        for index, line in enumerate(path.read_text().splitlines(), start=1):
            assert not WORD_PATTERN.search(line), f"{path.name}:{index}: {line.strip()}"


def test_reviewer_shapes_are_the_ones_the_command_reads():
    blocks = json_blocks(REVIEWER)
    assert {"findings" in block for block in blocks} == {True, False}, "expected a judged and a proposal shape"
    report = schema_report(blocks)
    assert report["problems"] == [[] for _ in blocks], report["problems"]
    judged = next(block for block in blocks if "findings" in block)
    text = REVIEWER.read_text()
    for field in report["findingFields"]:
        assert f'"{field}"' in text or f"`{field}`" in text, f"the reviewer never names the field {field}"
    assert set(judged["findings"][0]) <= set(report["findingFields"])


def test_reviewer_never_supplies_what_the_judgment_sets():
    for block in json_blocks(REVIEWER):
        for finding in block.get("findings", []):
            assert not {"rules", "defect", "severity"} & set(finding), finding


def test_manifest_declares_the_two_agents_read_only_without_a_preloaded_skill():
    manifest = tomllib.loads((AGENTS_DIR / "manifest.toml").read_text())
    agents = {agent["id"]: agent for agent in manifest["agent"]}
    for name in NEW_AGENTS:
        agent = agents[name]
        assert agent["source"] == f"{name}.md" and (AGENTS_DIR / agent["source"]).is_file()
        assert agent["groups"] == CALLER_GROUPS
        assert "preload_skills" not in agent
        assert agent["claude"]["tools"] == READ_ONLY_TOOLS
        assert agent["codex"]["sandbox_mode"] == "read-only"
    assert not set(REMOVED_NAMES) & set(agents)

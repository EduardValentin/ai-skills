"""The registry's entries cite rules of their own group and name only known knobs."""

import json
import re
from functools import cache

from support import SKILL_DIR, run_node

GROUP_RULES = {
    "cross-cutting": range(1, 4),
    "dependency-direction": range(4, 10),
    "reasons-to-change": range(10, 17),
    "business-rule-placement": range(17, 20),
    "humble-objects": range(20, 23),
    "deferral-and-boundaries": range(23, 27),
    "components-and-stability": range(27, 34),
    "tests": range(34, 38),
    "enforcement-and-organization": range(38, 42),
}
KNOB = re.compile(r"\{([a-z][A-Za-z]*)\}")
REGISTRY_SCRIPT = """
import { CHECKS, JUDGMENTS } from "./scripts/lib/checks/registry.mjs";
import { DEFAULT_THRESHOLDS } from "./scripts/lib/model/defaults.mjs";
const entry = (kind) => (item) => ({
  kind, id: item.id, group: item.group, rules: item.rules, condition: item.condition ?? null,
});
console.log(JSON.stringify({
  entries: [...CHECKS.map(entry("check")), ...JUDGMENTS.map(entry("judgment"))],
  thresholds: DEFAULT_THRESHOLDS,
}));
"""


@cache
def registry() -> dict:
    result = run_node(REGISTRY_SCRIPT, SKILL_DIR)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_every_registry_entry_cites_rules_of_its_own_group():
    misplaced = [
        f"{entry['id']} ({entry['group']}): {rule}"
        for entry in registry()["entries"]
        for rule in entry["rules"]
        if int(rule[1:]) not in GROUP_RULES[entry["group"]]
    ]
    assert not misplaced, "\n".join(misplaced)


def test_judgment_conditions_use_known_knobs():
    knobs = set(registry()["thresholds"])
    for entry in registry()["entries"]:
        if entry["kind"] == "judgment":
            assert set(KNOB.findall(entry["condition"])) <= knobs, entry["id"]

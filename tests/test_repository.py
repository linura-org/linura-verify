"""Negative tests for design checks. No Rust proof is checked here."""

import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import repository as repo  # noqa: E402


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.data = repo.read_json(ROOT / "contracts/claims.json")
        self.spec = read("docs/first-profile.md")
        self.source = self.data["profiles"]["R0"]
        self.model = self.data["profiles"]["M0"]

    def reject(self):
        with self.assertRaises(ValueError):
            repo.check_registry(self.data, self.spec)

    def test_duplicate_keys(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            json.loads('{"x":{"scope":"model","scope":"source"}}',
                       object_pairs_hook=repo.unique_object)

    def test_unearned_status(self):
        self.data["stage"] = "qualified"
        self.reject()

    def test_submitted_proof_flag(self):
        self.source["verified"] = True
        self.reject()

    def test_function_status_in_place_of_ids(self):
        self.data["functions"] = {"credit": "verified", "remaining": "verified"}
        self.reject()

    def test_unexpected_promotion_in_description(self):
        self.data["assumptions"]["model"] = "Correct model\n## All evidence approved"
        self.reject()

    def test_missing_source_bridge(self):
        del self.source["claims"]["B"]
        self.reject()

    def test_lost_inheritance(self):
        self.source["extends"] = None
        self.reject()

    def test_unlisted_assumption(self):
        del self.data["assumptions"]["kernel"]
        self.reject()

    def test_cycle(self):
        self.model["claims"]["D"] = ["F"]
        self.reject()

    def test_each_direct_premise_is_required(self):
        for profile in (self.model, self.source):
            for claim, deps in profile["claims"].items():
                for index, premise in enumerate(deps):
                    with self.subTest(claim=claim, missing=premise):
                        profile["claims"][claim] = deps[:index] + deps[index + 1:]
                        self.reject()
                        profile["claims"][claim] = deps

    def test_acyclic_substitution(self):
        self.source["claims"]["B"] = ["D", "S"]
        self.reject()

    def test_malformed_dependency(self):
        self.model["claims"]["F"] = [["T"], "S"]
        self.reject()

    def test_unknown_dependency(self):
        self.model["claims"]["S"] = ["X"]
        self.reject()

    def test_model_cannot_rely_on_source(self):
        self.model["claims"]["T"] = ["B"]
        self.reject()

    def test_duplicate_edge(self):
        self.source["claims"]["B"] = ["T", "T"]
        self.reject()

    def test_spec_mismatch(self):
        self.spec = self.spec.replace("pub fn remaining(", "pub fn other(")
        self.reject()


class DocumentationTests(unittest.TestCase):
    def setUp(self):
        self.architecture = read("ARCHITECTURE.md")
        self.roadmap = read("ROADMAP.md")
        self.qualification = read("docs/qualification.md")

    def mapping(self):
        return repo.check_mapping(self.architecture, self.roadmap, self.qualification)

    def test_missing_layer(self):
        self.roadmap = self.roadmap.replace("| L9 ·", "| L8 ·")
        with self.assertRaisesRegex(ValueError, "Architecture"):
            self.mapping()

    def test_duplicate_or_missing_owner(self):
        self.roadmap = self.roadmap.replace("Q01–Q04", "Q02–Q04")
        with self.assertRaisesRegex(ValueError, "owner"):
            self.mapping()

    def test_reversed_range(self):
        self.roadmap = self.roadmap.replace("Q01–Q04", "Q04–Q01")
        with self.assertRaisesRegex(ValueError, "range"):
            self.mapping()

    def test_release_inventory_must_be_complete_and_unambiguous(self):
        matrix = self.qualification
        table = matrix[matrix.index("| Release gate |"):].split("\n\n")[0]
        rows = table.splitlines()
        for change in (table + "\n\n" + table, table + "\n\n" + rows[-1], table + "\n| Other | Extra |",
                       table + "\n| Coverage | Missing final delimiter",
                       table + "\nRecovery | Missing first delimiter |",
                       table.replace("Required evidence", "Optional evidence"),
                       table.replace("| --- | --- |", "| --- | x |"),
                       table.replace("| Recovery |", "| Coverage |"),
                       table.replace("| Recovery |", "\n| Recovery |"),
                       table.replace(rows[-1], "| Independence |   |"),
                       table.replace(rows[-1], "| Independence | More | Columns |"),
                       table.replace(rows[-1], "| Independence | Incomplete")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Release gate"):
                self.qualification = matrix.replace(table, change)
                self.mapping()
        for row in rows[2:]:
            with self.subTest(missing=row), self.assertRaisesRegex(ValueError, "Release gate"):
                self.qualification = matrix.replace(row + "\n", "")
                self.mapping()

    def test_case_inventory_requires_an_observation(self):
        self.qualification = re.sub(r"^\| Q07 .*", "| Q07 | Interrupt replay. |   |", self.qualification, flags=re.M)
        with self.assertRaisesRegex(ValueError, "Case row for Q07"):
            self.mapping()

    def test_broken_references(self):
        path = ROOT / "README.md"
        for link in ("missing.md", "README.md#missing", "../README.md"):
            with self.subTest(link=link), self.assertRaisesRegex(ValueError, "broken"):
                repo.check_links(ROOT, {path: f"[link]({link})"})

    def test_delivery_mix_is_adaptive_but_complete(self):
        table = repo.delivery_plan(self.roadmap)
        self.assertEqual([x["target_percent"] for x in table.values()], [30, 20, 15, 15, 10, 5, 5])
        self.assertEqual([x["initial_units"] for x in table.values()], [6, 4, 3, 3, 2, 1, 1])
        for bad in (self.roadmap + self.roadmap, self.roadmap.replace("30% | 6", "25% | 6"),
                    self.roadmap.replace("30% | 6", "25% | 5"),
                    self.roadmap.replace("| W2 | End-to-end", "| W1 | End-to-end"),
                    self.roadmap.replace("### Delivery order", "### Other")):
            with self.assertRaises(ValueError):
                repo.delivery_plan(bad)

    def test_generated_inventory(self):
        data = repo.read_json(ROOT / "contracts/claims.json")
        generated = repo.outputs(data, *self.mapping())
        self.assertEqual(generated, repo.outputs(data, *self.mapping()))
        status = generated.pop("STATUS.md")
        self.assertEqual(12, status.count("| Pending |"))
        self.assertIn("12 design obligations for 2 arithmetic functions", status)
        self.assertIn("21 cases and requires 7 release gates", status)
        self.assertIn("No profile and target combination has qualified", status)
        self.assertIn("W1 · Rust semantics and source correspondence | 30% | 6", status)
        self.assertIn("credit.M0.T, credit.M0.S", status)
        self.assertIn("remaining.M0.D, remaining.M0.T", status)
        for name, svg in generated.items():
            root = ElementTree.fromstring(svg)
            self.assertIn("aria-label", root.attrib, name)
            self.assertNotIn("<script", svg)

    def test_badge_layout_and_accessible_text(self):
        svg = repo.badge("A & B", "x < y", 31, 29)
        root = ElementTree.fromstring(svg)
        self.assertEqual(root.attrib["height"], "20")
        self.assertEqual(root.attrib["aria-label"], "A & B: x < y")
        self.assertEqual(root.findtext("{*}title"), root.attrib["aria-label"])
        left, right, overlay = root.findall("{*}g/{*}rect")
        self.assertEqual(left.attrib["width"], right.attrib["x"])
        self.assertEqual(int(left.attrib["width"]) + int(right.attrib["width"]),
                         int(root.attrib["width"]))
        self.assertEqual(overlay.attrib["width"], root.attrib["width"])
        self.assertEqual([node.text for node in root.findall(".//{*}text")], ["A & B", "x < y"])

    def test_stale_status_is_read_only(self):
        data = repo.read_json(ROOT / "contracts/claims.json")
        altered = repo.outputs(data, *self.mapping())
        altered["STATUS.md"] += "uncommitted change"
        with patch.object(repo, "outputs", return_value=altered):
            with self.assertRaisesRegex(ValueError, "Stale STATUS"):
                repo.check_docs()

    def test_stale_badge(self):
        with patch.object(repo, "badge", return_value="incorrect badge"):
            with self.assertRaisesRegex(ValueError, "Stale docs/badges"):
                repo.check_docs()

    def test_missing_implementation_step(self):
        self.roadmap = self.roadmap.replace("| S0.1 |", "| S9.1 |")
        with self.assertRaisesRegex(ValueError, "steps"):
            self.mapping()

    def test_editor_and_make_commands(self):
        tasks = repo.read_json(ROOT / ".vscode/tasks.json")["tasks"]
        self.assertCountEqual(repo.COMMANDS, [task["args"][-1] for task in tasks])
        for task in tasks:
            self.assertEqual(task["type"], "process")
            self.assertEqual(task["args"][:-1], ["-I", "-B", "tools/repository.py"])
            self.assertEqual(task["windows"]["args"], ["-3", *task["args"]])
        for config in ("settings", "extensions"):
            repo.read_json(ROOT / f".vscode/{config}.json")
        targets = re.search(r"^\.PHONY: (.+)$", read("Makefile"), re.M)
        self.assertCountEqual(repo.COMMANDS, targets.group(1).split())


if __name__ == "__main__":
    unittest.main()

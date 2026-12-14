
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

GRAPH_PATH = ROOT / "output" / "graph.json"
QUESTIONS_PATH = ROOT / "questions" / "manual_questions.json"


class TestQuestionEvidence(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with open(GRAPH_PATH, encoding="utf-8") as file:
            cls.graph = json.load(file)

        with open(QUESTIONS_PATH, encoding="utf-8") as file:
            cls.questions = json.load(file)

        cls.nodes_by_label = {}

        for node in cls.graph["nodes"]:
            file_path = node["file_path"]
            name = node["name"]

            if node["kind"] == "module":
                label = file_path
            else:
                label = f"{file_path}.{name}"

            cls.nodes_by_label[label] = node

        cls.call_edges = {
            (edge["source"], edge["target"])
            for edge in cls.graph["edges"]
            if edge["kind"] in {"call", "calls"}
        }

        cls.import_edges = {
            (edge["source"], edge["target"])
            for edge in cls.graph["edges"]
            if edge["kind"] in {"import", "imports"}
        }

    def resolve_node(self, label):
        self.assertIn(
            label,
            self.nodes_by_label,
            f"Node not found in graph: {label}"
        )
        return self.nodes_by_label[label]

    def test_all_expected_nodes_exist(self):
        for question in self.questions:
            with self.subTest(question=question["id"]):
                for label in question["expected_nodes"]:
                    self.resolve_node(label)

    def test_all_expected_edges_exist(self):
        for question in self.questions:
            with self.subTest(question=question["id"]):
                for source_label, target_label in question["expected_edges"]:
                    source = self.resolve_node(source_label)
                    target = self.resolve_node(target_label)

                    self.assertIn(
                        (source["id"], target["id"]),
                        self.call_edges,
                        f"Missing call edge: {source_label} -> {target_label}"
                    )

    def test_question_ids_are_unique(self):
        ids = [question["id"] for question in self.questions]
        self.assertEqual(len(ids), len(set(ids)))

    def test_all_question_families_are_valid(self):
        valid_families = {
            "impact",
            "edge_traversal",
            "negative_space"
        }

        for question in self.questions:
            self.assertIn(question["family"], valid_families)

    def test_negative_space_question_has_no_expected_edges(self):
        question = next(
            q for q in self.questions if q["id"] == "Q05"
        )

        self.assertTrue(question["negative_space_expected"])
        self.assertEqual(question["expected_edges"], [])

    def test_utils_has_no_call_or_import_relationships(self):
        utils_nodes = {
            node["id"]
            for node in self.graph["nodes"]
            if node["file_path"] == "utils.py"
        }

        self.assertTrue(
            utils_nodes,
            "utils.py nodes were not found in the graph"
        )

        all_relationships = self.call_edges | self.import_edges

        for source, target in all_relationships:
            self.assertFalse(
                source in utils_nodes or target in utils_nodes,
                "utils.py unexpectedly has a call/import relationship"
            )

    def test_exactly_five_questions_exist(self):
        self.assertEqual(len(self.questions), 5)


if __name__ == "__main__":
    unittest.main()


import copy
import json
import unittest
from pathlib import Path

from extractor.correction_engine import GraphCorrectionEngine
from extractor.regeneration_engine import regenerate_affected_questions
from extractor.evidence_validator import validate_question_evidence


ROOT = Path(__file__).resolve().parent.parent

GRAPH_PATH = ROOT / "output" / "graph.json"
QUESTION_PATH = ROOT / "questions" / "final_question_bank.json"

EDGE_TO_REMOVE = "0e0d3c8da13cd29d"


def load_json(path):
    with path.open("r", encoding="utf-8-sig") as file:
        return json.load(file)


class TestPhase3Integration(unittest.TestCase):

    def setUp(self):
        self.original_graph = load_json(GRAPH_PATH)
        self.original_questions = load_json(QUESTION_PATH)

        self.graph_snapshot = copy.deepcopy(self.original_graph)
        self.question_snapshot = copy.deepcopy(self.original_questions)

        self.engine = GraphCorrectionEngine(self.original_graph)

        self.correction = {
            "action": "remove_edge",
            "edge_id": EDGE_TO_REMOVE,
            "reason": "Integration test: verify regeneration after edge removal",
            "corrected_by": "automated_test",
        }

    def prepare_correction(self):
        self.engine.apply_correction(self.correction)

        affected = self.engine.find_affected_questions(
            self.original_questions,
            self.correction,
        )

        affected_ids = [
            item["id"]
            for item in affected
        ]

        corrected_graph = self.engine.get_corrected_graph()

        return corrected_graph, affected, affected_ids

    def test_real_edge_removal_and_affected_detection(self):
        corrected_graph, affected, affected_ids = (
            self.prepare_correction()
        )

        original_edge_ids = {
            edge["id"]
            for edge in self.original_graph["edges"]
        }

        corrected_edge_ids = {
            edge["id"]
            for edge in corrected_graph["edges"]
        }

        self.assertIn(EDGE_TO_REMOVE, original_edge_ids)
        self.assertNotIn(EDGE_TO_REMOVE, corrected_edge_ids)

        self.assertGreater(len(affected), 0)

        self.assertIn("G004", affected_ids)

    def test_real_regeneration_produces_valid_evidence(self):
        corrected_graph, affected, affected_ids = (
            self.prepare_correction()
        )

        result = regenerate_affected_questions(
            corrected_graph=corrected_graph,
            existing_questions=self.original_questions,
            affected_question_ids=affected_ids,
        )

        self.assertEqual(
            len(result["regenerated"]),
            len(set(q["id"] for q in result["regenerated"])),
        )

        for question in result["regenerated"]:
            validation = validate_question_evidence(
                corrected_graph,
                question,
            )

            self.assertTrue(
                validation["valid"],
                msg=f"{question['id']}: {validation['issues']}",
            )

        self.assertEqual(result["rejected_evidence"], [])

    def test_updated_bank_has_unique_ids(self):
        corrected_graph, affected, affected_ids = (
            self.prepare_correction()
        )

        result = regenerate_affected_questions(
            corrected_graph=corrected_graph,
            existing_questions=self.original_questions,
            affected_question_ids=affected_ids,
        )

        question_ids = [
            question["id"]
            for question in result["questions"]
        ]

        self.assertEqual(
            len(question_ids),
            len(set(question_ids)),
        )

    def test_original_graph_and_question_bank_remain_unchanged(self):
        corrected_graph, affected, affected_ids = (
            self.prepare_correction()
        )

        regenerate_affected_questions(
            corrected_graph=corrected_graph,
            existing_questions=self.original_questions,
            affected_question_ids=affected_ids,
        )

        current_graph = load_json(GRAPH_PATH)
        current_questions = load_json(QUESTION_PATH)

        self.assertEqual(current_graph, self.graph_snapshot)
        self.assertEqual(current_questions, self.question_snapshot)


if __name__ == "__main__":
    unittest.main()

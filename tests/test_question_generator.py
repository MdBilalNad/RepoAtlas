
import unittest

from extractor.graph_utils import RepositoryGraph
from extractor.question_generator import (
    generate_candidates,
    select_diverse,
)


class TestQuestionGenerator(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.graph = RepositoryGraph.from_file()
        cls.candidates = generate_candidates(cls.graph)

    def test_candidates_are_generated(self):
        self.assertGreater(len(self.candidates), 0)

    def test_all_three_question_families_exist(self):
        families = {
            candidate["family"]
            for candidate in self.candidates
        }

        self.assertTrue(
            families.issubset({
                "impact",
                "edge_traversal",
                "negative_space",
            })
        )

        self.assertIn("impact", families)
        self.assertIn("edge_traversal", families)
        self.assertIn("negative_space", families)

    def test_every_question_has_evidence(self):
        for candidate in self.candidates:
            self.assertIn("evidence_subgraph", candidate)
            self.assertGreater(
                len(candidate["evidence_subgraph"]["nodes"]),
                0,
            )

    def test_evidence_matches_expected_nodes_and_edges(self):
        for candidate in self.candidates:
            self.assertEqual(
                candidate["evidence_subgraph"]["nodes"],
                candidate["expected_nodes"],
            )

            self.assertEqual(
                candidate["evidence_subgraph"]["edges"],
                candidate["expected_edges"],
            )

    def test_negative_space_questions_have_no_edges(self):
        negative_questions = [
            candidate
            for candidate in self.candidates
            if candidate["family"] == "negative_space"
        ]

        self.assertGreater(len(negative_questions), 0)

        for question in negative_questions:
            self.assertTrue(question["negative_space_expected"])
            self.assertEqual(question["expected_edges"], [])

    def test_question_ids_are_unique(self):
        ids = [
            candidate["id"]
            for candidate in self.candidates
        ]

        self.assertEqual(len(ids), len(set(ids)))

    def test_selection_respects_limit(self):
        selected = select_diverse(self.candidates, 10)

        self.assertLessEqual(len(selected), 10)

    def test_selection_is_deterministic(self):
        first = select_diverse(self.candidates, 10)
        second = select_diverse(self.candidates, 10)

        self.assertEqual(
            [item["id"] for item in first],
            [item["id"] for item in second],
        )

    def test_selected_questions_have_valid_regions(self):
        selected = select_diverse(self.candidates, 10)

        for question in selected:
            self.assertTrue(question["region"])


if __name__ == "__main__":
    unittest.main()

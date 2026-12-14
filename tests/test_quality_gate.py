
import copy
import unittest

from extractor.graph_utils import RepositoryGraph
from extractor.quality_gate import (
    evaluate_candidates,
    select_quality_questions,
)


class TestQuestionQualityGate(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.graph = RepositoryGraph.from_file()

        from extractor.question_generator import generate_candidates

        cls.candidates = generate_candidates(cls.graph)

    def test_valid_candidates_are_accepted(self):
        accepted, rejected = evaluate_candidates(
            self.candidates,
            self.graph,
        )

        self.assertGreater(len(accepted), 0)

    def test_init_module_negative_space_is_rejected(self):
        init_candidates = [
            candidate
            for candidate in self.candidates
            if candidate["family"] == "negative_space"
            and "__init__.py" in candidate["question"]
        ]

        self.assertGreater(len(init_candidates), 0)

        accepted, rejected = evaluate_candidates(
            init_candidates,
            self.graph,
        )

        self.assertEqual(len(accepted), 0)
        self.assertIn(
            "trivial_root_module",
            rejected[0]["reasons"],
        )

    def test_utils_negative_space_is_accepted(self):
        utils_candidates = [
            candidate
            for candidate in self.candidates
            if candidate["family"] == "negative_space"
            and "utils.py" in candidate["question"]
        ]

        self.assertEqual(len(utils_candidates), 1)

        accepted, rejected = evaluate_candidates(
            utils_candidates,
            self.graph,
        )

        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 0)

    def test_fabricated_edge_is_rejected(self):
        candidate = copy.deepcopy(
            next(
                item
                for item in self.candidates
                if item["family"] == "edge_traversal"
            )
        )

        fabricated = "main.py.checkout -> utils.py.utils"

        candidate["expected_edges"].append(fabricated)
        candidate["evidence_subgraph"]["edges"].append(fabricated)

        accepted, rejected = evaluate_candidates(
            [candidate],
            self.graph,
        )

        self.assertEqual(len(accepted), 0)
        self.assertTrue(
            any(
                reason.startswith("edge_not_in_graph:")
                for reason in rejected[0]["reasons"]
            )
        )

    def test_evidence_mismatch_is_rejected(self):
        candidate = copy.deepcopy(self.candidates[0])
        candidate["evidence_subgraph"]["nodes"].append(
            "fake.py.fake_function"
        )

        accepted, rejected = evaluate_candidates(
            [candidate],
            self.graph,
        )

        self.assertEqual(len(accepted), 0)
        self.assertTrue(
            any(
                reason.startswith("unknown_evidence_node:")
                for reason in rejected[0]["reasons"]
            )
        )

    def test_accepted_candidates_have_quality_scores(self):
        accepted, rejected = evaluate_candidates(
            self.candidates,
            self.graph,
        )

        for candidate in accepted:
            self.assertGreaterEqual(candidate["quality_score"], 0)
            self.assertLessEqual(candidate["quality_score"], 100)

    def test_selection_respects_limit(self):
        accepted, rejected = evaluate_candidates(
            self.candidates,
            self.graph,
        )

        selected = select_quality_questions(accepted, limit=10)

        self.assertLessEqual(len(selected), 10)

    def test_selection_is_deterministic(self):
        accepted, rejected = evaluate_candidates(
            self.candidates,
            self.graph,
        )

        first = select_quality_questions(accepted, limit=10)
        second = select_quality_questions(accepted, limit=10)

        self.assertEqual(
            [item["id"] for item in first],
            [item["id"] for item in second],
        )

    def test_selected_questions_have_evidence(self):
        accepted, rejected = evaluate_candidates(
            self.candidates,
            self.graph,
        )

        selected = select_quality_questions(accepted, limit=10)

        for candidate in selected:
            self.assertTrue(candidate["evidence_subgraph"]["nodes"])
            if candidate["family"] != "negative_space":
                self.assertTrue(candidate["evidence_subgraph"]["edges"])


if __name__ == "__main__":
    unittest.main()

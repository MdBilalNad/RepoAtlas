
import copy
import unittest

from extractor.graph_utils import RepositoryGraph
from extractor.quality_gate import evaluate_candidates
from extractor.question_generator import generate_candidates
from extractor.question_bank import (
    deduplicate_candidates,
    select_diverse_questions,
)


class TestQuestionBank(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.graph = RepositoryGraph.from_file()
        generated = generate_candidates(cls.graph)

        cls.accepted, cls.rejected = evaluate_candidates(
            generated[:20],
            cls.graph,
        )

    def test_deduplication_reduces_near_duplicates(self):
        duplicate, rejected = deduplicate_candidates(self.accepted)

        self.assertLessEqual(
            len(duplicate),
            len(self.accepted),
        )

    def test_only_one_question_per_family_and_root(self):
        deduplicated, rejected = deduplicate_candidates(
            self.accepted
        )

        keys = [
            (item["family"], item["quality_root"])
            for item in deduplicated
        ]

        self.assertEqual(len(keys), len(set(keys)))

    def test_higher_scoring_duplicate_is_retained(self):
        original = copy.deepcopy(self.accepted[0])
        duplicate = copy.deepcopy(original)

        original["id"] = "TEST_LOW"
        original["quality_score"] = 50

        duplicate["id"] = "TEST_HIGH"
        duplicate["quality_score"] = 90

        retained, rejected = deduplicate_candidates(
            [original, duplicate]
        )

        self.assertEqual(len(retained), 1)
        self.assertEqual(retained[0]["id"], "TEST_HIGH")
        self.assertEqual(len(rejected), 1)

    def test_root_diversity(self):
        deduplicated, rejected = deduplicate_candidates(
            self.accepted
        )

        selected = select_diverse_questions(
            deduplicated,
            limit=10,
        )

        roots = [
            item["quality_root"]
            for item in selected
        ]

        self.assertEqual(len(roots), len(set(roots)))

    def test_selection_respects_limit(self):
        deduplicated, rejected = deduplicate_candidates(
            self.accepted
        )

        selected = select_diverse_questions(
            deduplicated,
            limit=5,
        )

        self.assertLessEqual(len(selected), 5)

    def test_selection_is_deterministic(self):
        deduplicated, rejected = deduplicate_candidates(
            self.accepted
        )

        first = select_diverse_questions(deduplicated, 10)
        second = select_diverse_questions(deduplicated, 10)

        self.assertEqual(
            [item["id"] for item in first],
            [item["id"] for item in second],
        )

    def test_all_selected_questions_have_evidence(self):
        deduplicated, rejected = deduplicate_candidates(
            self.accepted
        )

        selected = select_diverse_questions(
            deduplicated,
            limit=10,
        )

        for item in selected:
            self.assertTrue(item["expected_nodes"])
            self.assertTrue(item["evidence_subgraph"]["nodes"])


if __name__ == "__main__":
    unittest.main()

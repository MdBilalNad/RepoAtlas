
import unittest
from unittest.mock import patch

from extractor.regeneration_engine import (
    regenerate_affected_questions,
)


class TestRegenerationEngine(unittest.TestCase):

    def test_no_affected_questions_preserves_bank(self):
        existing = [
            {"id": "G001", "question": "Existing question"}
        ]

        result = regenerate_affected_questions(
            corrected_graph={"nodes": [], "edges": []},
            existing_questions=existing,
            affected_question_ids=[],
        )

        self.assertEqual(result["questions"], existing)
        self.assertEqual(result["regenerated"], [])
        self.assertEqual(result["removed"], [])
        self.assertEqual(result["rejected_evidence"], [])

    def test_affected_questions_are_removed_from_old_bank(self):
        existing = [
            {"id": "G001"},
            {"id": "G002"},
        ]

        result = regenerate_affected_questions(
            corrected_graph={"nodes": [], "edges": []},
            existing_questions=existing,
            affected_question_ids=["G001"],
        )

        result_ids = [
            question["id"]
            for question in result["questions"]
        ]

        self.assertNotIn("G001", result_ids)
        self.assertIn("G002", result_ids)
        self.assertEqual(result["removed"], ["G001"])

    def test_empty_graph_does_not_create_fake_replacements(self):
        existing = [
            {"id": "G001", "family": "impact"},
            {"id": "G002", "family": "edge_traversal"},
        ]

        result = regenerate_affected_questions(
            corrected_graph={"nodes": [], "edges": []},
            existing_questions=existing,
            affected_question_ids=["G001"],
        )

        self.assertEqual(len(result["questions"]), 1)
        self.assertEqual(
            [q["id"] for q in result["questions"]],
            ["G002"],
        )
        self.assertEqual(result["regenerated"], [])

    def run_with_mock_candidates(
        self,
        existing,
        affected_ids,
        candidates,
        validation_results=None,
    ):
        """Run regeneration with controlled candidates and validation."""

        accepted = list(candidates)

        if validation_results is None:
            validation_results = [
                {"valid": True, "issues": []}
                for _ in candidates
            ]

        with (
            patch(
                "extractor.regeneration_engine.RepositoryGraph"
            ),
            patch(
                "extractor.regeneration_engine.generate_candidates",
                return_value=candidates,
            ),
            patch(
                "extractor.regeneration_engine.evaluate_candidates",
                return_value=(accepted, []),
            ),
            patch(
                "extractor.regeneration_engine.select_quality_questions",
                side_effect=lambda items, limit: items[:limit],
            ),
            patch(
                "extractor.regeneration_engine.deduplicate_candidates",
                side_effect=lambda items: (items, []),
            ),
            patch(
                "extractor.regeneration_engine.select_diverse_questions",
                side_effect=lambda items, limit: items[:limit],
            ),
            patch(
                "extractor.regeneration_engine.validate_question_evidence",
                side_effect=validation_results,
            ),
        ):
            return regenerate_affected_questions(
                corrected_graph={"nodes": [], "edges": []},
                existing_questions=existing,
                affected_question_ids=affected_ids,
            )

    def test_replacements_do_not_exceed_removed_questions(self):
        existing = [
            {
                "id": "G001",
                "family": "impact",
                "quality_root": "a.py.first",
            },
            {
                "id": "G002",
                "family": "edge_traversal",
                "quality_root": "b.py.second",
            },
            {
                "id": "G003",
                "family": "negative_space",
                "quality_root": "c.py.third",
            },
        ]

        candidates = [
            {
                "id": f"G{i:03d}",
                "family": "impact",
                "quality_root": f"new{i}.py.function",
            }
            for i in range(1, 8)
        ]

        result = self.run_with_mock_candidates(
            existing,
            ["G001", "G002"],
            candidates,
        )

        self.assertEqual(len(result["removed"]), 2)
        self.assertEqual(len(result["regenerated"]), 2)
        self.assertEqual(len(result["questions"]), 3)

    def test_preserved_family_root_combinations_are_excluded(self):
        existing = [
            {
                "id": "G001",
                "family": "impact",
                "quality_root": "database.py.connect",
            },
            {
                "id": "G002",
                "family": "edge_traversal",
                "quality_root": "orders.py.create_order",
            },
        ]

        candidates = [
            {
                "id": "G011",
                "family": "edge_traversal",
                "quality_root": "orders.py.create_order",
            },
            {
                "id": "G012",
                "family": "impact",
                "quality_root": "products.py.reserve_product",
            },
            {
                "id": "G013",
                "family": "impact",
                "quality_root": "database.py.connect",
            },
        ]

        result = self.run_with_mock_candidates(
            existing,
            ["G001"],
            candidates,
        )

        self.assertEqual(len(result["regenerated"]), 1)
        self.assertEqual(
            result["regenerated"][0]["quality_root"],
            "products.py.reserve_product",
        )

    def test_final_question_ids_are_unique(self):
        existing = [
            {
                "id": "G001",
                "family": "impact",
                "quality_root": "old.py.function",
            },
            {
                "id": "R001",
                "family": "edge_traversal",
                "quality_root": "kept.py.function",
            },
        ]

        candidates = [
            {
                "id": "G010",
                "family": "impact",
                "quality_root": "new.py.function",
            }
        ]

        result = self.run_with_mock_candidates(
            existing,
            ["G001"],
            candidates,
        )

        ids = [
            question["id"]
            for question in result["questions"]
        ]

        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("R001", ids)
        self.assertIn("R002", ids)

    def test_final_bank_has_no_duplicate_family_root_pairs(self):
        existing = [
            {
                "id": "G001",
                "family": "impact",
                "quality_root": "database.py.connect",
            },
            {
                "id": "G002",
                "family": "edge_traversal",
                "quality_root": "orders.py.create_order",
            },
        ]

        candidates = [
            {
                "id": "G010",
                "family": "impact",
                "quality_root": "products.py.reserve_product",
            },
            {
                "id": "G011",
                "family": "negative_space",
                "quality_root": "utils.py.utils",
            },
        ]

        result = self.run_with_mock_candidates(
            existing,
            ["G001"],
            candidates,
        )

        keys = [
            (q["family"], q["quality_root"])
            for q in result["questions"]
        ]

        self.assertEqual(len(keys), len(set(keys)))

    def test_invalid_evidence_candidate_is_rejected(self):
        existing = [
            {
                "id": "G001",
                "family": "impact",
                "quality_root": "old.py.function",
            }
        ]

        candidates = [
            {
                "id": "G010",
                "family": "impact",
                "quality_root": "new.py.function",
            }
        ]

        result = self.run_with_mock_candidates(
            existing,
            ["G001"],
            candidates,
            validation_results=[
                {
                    "valid": False,
                    "issues": ["expected_edge_not_in_graph"],
                }
            ],
        )

        self.assertEqual(result["regenerated"], [])
        self.assertEqual(len(result["rejected_evidence"]), 1)
        self.assertEqual(len(result["questions"]), 0)
        self.assertIn(
            "expected_edge_not_in_graph",
            result["rejected_evidence"][0]["issues"],
        )

    def test_valid_candidate_is_accepted_after_invalid_candidate(self):
        existing = [
            {
                "id": "G001",
                "family": "impact",
                "quality_root": "old.py.function",
            }
        ]

        candidates = [
            {
                "id": "G010",
                "family": "impact",
                "quality_root": "invalid.py.function",
            },
            {
                "id": "G011",
                "family": "impact",
                "quality_root": "valid.py.function",
            },
        ]

        result = self.run_with_mock_candidates(
            existing,
            ["G001"],
            candidates,
            validation_results=[
                {
                    "valid": False,
                    "issues": ["unknown_expected_node"],
                },
                {
                    "valid": True,
                    "issues": [],
                },
            ],
        )

        self.assertEqual(len(result["rejected_evidence"]), 1)
        self.assertEqual(len(result["regenerated"]), 1)
        self.assertEqual(
            result["regenerated"][0]["quality_root"],
            "valid.py.function",
        )
        self.assertEqual(result["regenerated"][0]["id"], "R001")


if __name__ == "__main__":
    unittest.main()

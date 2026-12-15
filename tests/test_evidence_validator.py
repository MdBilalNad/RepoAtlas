
import unittest

from extractor.evidence_validator import (
    validate_question_evidence,
    validate_question_bank,
)


def sample_graph():
    return {
        "nodes": [
            {
                "id": "A",
                "kind": "function",
                "name": "alpha",
                "file_path": "alpha.py",
            },
            {
                "id": "B",
                "kind": "function",
                "name": "beta",
                "file_path": "beta.py",
            },
            {
                "id": "C",
                "kind": "function",
                "name": "gamma",
                "file_path": "gamma.py",
            },
        ],
        "edges": [
            {
                "id": "E1",
                "source": "A",
                "target": "B",
                "kind": "call",
            }
        ],
        "repo_metadata": {},
    }


def sample_question():
    return {
        "id": "Q001",
        "expected_nodes": [
            "alpha.py.alpha",
            "beta.py.beta",
        ],
        "expected_edges": [
            "alpha.py.alpha -> beta.py.beta",
        ],
        "evidence_subgraph": {
            "nodes": [
                "alpha.py.alpha",
                "beta.py.beta",
            ],
            "edges": [
                "alpha.py.alpha -> beta.py.beta",
            ],
        },
    }


class TestEvidenceValidator(unittest.TestCase):

    def setUp(self):
        self.graph = sample_graph()
        self.question = sample_question()

    def test_valid_evidence_is_accepted(self):
        result = validate_question_evidence(
            self.graph,
            self.question,
        )

        self.assertTrue(result["valid"])
        self.assertEqual(result["issues"], [])

    def test_unknown_expected_node_is_rejected(self):
        self.question["expected_nodes"].append(
            "unknown.py.missing"
        )

        result = validate_question_evidence(
            self.graph,
            self.question,
        )

        self.assertFalse(result["valid"])
        self.assertTrue(
            any(
                "expected_unknown_node" in issue
                for issue in result["issues"]
            )
        )

    def test_unknown_expected_edge_is_rejected(self):
        self.question["expected_edges"].append(
            "beta.py.beta -> gamma.py.gamma"
        )

        result = validate_question_evidence(
            self.graph,
            self.question,
        )

        self.assertFalse(result["valid"])
        self.assertTrue(
            any(
                "edge_not_in_graph" in issue
                for issue in result["issues"]
            )
        )

    def test_reversed_edge_is_rejected(self):
        self.question["expected_edges"] = [
            "beta.py.beta -> alpha.py.alpha"
        ]

        result = validate_question_evidence(
            self.graph,
            self.question,
        )

        self.assertFalse(result["valid"])

    def test_evidence_node_not_in_expected_nodes_is_rejected(self):
        self.question["evidence_subgraph"]["nodes"].append(
            "gamma.py.gamma"
        )

        result = validate_question_evidence(
            self.graph,
            self.question,
        )

        self.assertFalse(result["valid"])
        self.assertTrue(
            any(
                "evidence_node_not_expected" in issue
                for issue in result["issues"]
            )
        )

    def test_evidence_edge_endpoint_must_exist_in_evidence_nodes(self):
        self.question["evidence_subgraph"]["nodes"].remove(
            "beta.py.beta"
        )

        result = validate_question_evidence(
            self.graph,
            self.question,
        )

        self.assertFalse(result["valid"])
        self.assertTrue(
            any(
                "edge_target_missing_from_nodes" in issue
                for issue in result["issues"]
            )
        )

    def test_invalid_edge_format_is_rejected(self):
        self.question["expected_edges"] = [
            "alpha.py.alpha calls beta.py.beta"
        ]

        result = validate_question_evidence(
            self.graph,
            self.question,
        )

        self.assertFalse(result["valid"])
        self.assertTrue(
            any(
                "invalid_edge_format" in issue
                for issue in result["issues"]
            )
        )

    def test_question_bank_summary(self):
        questions = [
            sample_question(),
            {
                "id": "Q002",
                "expected_nodes": ["missing.py.function"],
                "expected_edges": [],
                "evidence_subgraph": {
                    "nodes": ["missing.py.function"],
                    "edges": [],
                },
            },
        ]

        report = validate_question_bank(
            self.graph,
            questions,
        )

        self.assertEqual(report["total_questions"], 2)
        self.assertEqual(report["valid_questions"], 1)
        self.assertEqual(report["invalid_questions"], 1)
        self.assertFalse(report["all_valid"])


if __name__ == "__main__":
    unittest.main()

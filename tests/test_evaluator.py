
import unittest
from pathlib import Path

from extractor.evaluator import (
    build_graph_call_edges,
    build_symbol_index,
    evaluate,
    find_mentioned_edges,
)


ROOT = Path(__file__).resolve().parents[1]


def load_json(path):
    import json

    with open(path, encoding="utf-8-sig") as file:
        return json.load(file)


class TestEvaluator(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.graph = load_json(ROOT / "output" / "graph.json")
        cls.questions = load_json(
            ROOT / "questions" / "manual_questions.json"
        )
        cls.sample_answers = load_json(
            ROOT / "questions" / "sample_answers.json"
        )

        cls.nodes_by_label, cls.aliases = build_symbol_index(
            cls.graph
        )

        cls.graph_edges = build_graph_call_edges(cls.graph)

    def evaluate_q02(self, answer, reasoning=""):
        answers = [
            dict(item) for item in self.sample_answers
        ]

        q02 = next(
            item for item in answers if item["id"] == "Q02"
        )

        q02["answer"] = answer
        q02["reasoning"] = reasoning

        report = evaluate(
            self.graph,
            self.questions,
            answers
        )

        return next(
            result for result in report["results"]
            if result["id"] == "Q02"
        )

    def test_correct_relationship_is_extracted(self):
        edges = find_mentioned_edges(
            "main.py.checkout calls authentication.py.authenticate.",
            self.aliases
        )

        self.assertIn(
            (
                "main.py.checkout",
                "authentication.py.authenticate"
            ),
            edges
        )

    def test_missing_relationship_is_detected(self):
        result = self.evaluate_q02(
            "orders.py.create_order calls products.py.reserve_product; "
            "main.py.main calls main.py.checkout."
        )

        self.assertIn(
            [
                "main.py.checkout",
                "orders.py.create_order"
            ],
            result["missing_edges"]
        )

    def test_extra_valid_graph_edge_is_classified(self):
        result = self.evaluate_q02(
            "orders.py.create_order calls products.py.reserve_product; "
            "main.py.checkout calls authentication.py.authenticate; "
            "main.py.checkout calls orders.py.create_order; "
            "main.py.main calls main.py.checkout."
        )

        expected = [
            "main.py.checkout",
            "authentication.py.authenticate"
        ]

        self.assertIn(
            expected,
            result["extra_valid_graph_edges"]
        )

        self.assertNotIn(
            expected,
            result["fabricated_edges"]
        )

    def test_fabricated_relationship_is_classified(self):
        result = self.evaluate_q02(
            "orders.py.create_order calls products.py.reserve_product; "
            "main.py.checkout calls users.py.create_user; "
            "main.py.checkout calls orders.py.create_order; "
            "main.py.main calls main.py.checkout."
        )

        fabricated = [
            "main.py.checkout",
            "users.py.create_user"
        ]

        self.assertIn(
            fabricated,
            result["fabricated_edges"]
        )

        self.assertNotIn(
            fabricated,
            result["extra_valid_graph_edges"]
        )

    def test_reasoning_does_not_affect_scoring(self):
        answer = (
            "orders.py.create_order calls products.py.reserve_product; "
            "main.py.main calls main.py.checkout."
        )

        reasoning = (
            "main.py.checkout calls orders.py.create_order."
        )

        result_with_reasoning = self.evaluate_q02(
            answer,
            reasoning
        )

        result_without_reasoning = self.evaluate_q02(
            answer,
            ""
        )

        self.assertEqual(
            result_with_reasoning["score_percent"],
            result_without_reasoning["score_percent"]
        )

        self.assertIn(
            [
                "main.py.checkout",
                "orders.py.create_order"
            ],
            result_with_reasoning["missing_edges"]
        )


if __name__ == "__main__":
    unittest.main()

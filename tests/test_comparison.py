
import unittest

from extractor.comparison import (
    calculate_metrics,
    classify_automated,
    compare_evaluations,
    is_unanswered,
)


class TestComparison(unittest.TestCase):

    def test_unanswered_detection(self):
        self.assertTrue(is_unanswered("I don't know"))
        self.assertTrue(is_unanswered(""))
        self.assertTrue(is_unanswered("   "))
        self.assertFalse(is_unanswered("Yes"))

    def test_automated_unanswered_classification(self):
        result = classify_automated(
            "I don't know",
            {"status": "scored", "score_percent": 0}
        )

        self.assertEqual(result, "unanswered")

    def test_automated_review_classification(self):
        result = classify_automated(
            "Yes",
            {"status": "review", "score_percent": 0}
        )

        self.assertEqual(result, "needs_review")

    def test_automated_correct_classification(self):
        result = classify_automated(
            "Complete answer",
            {"status": "scored", "score_percent": 100}
        )

        self.assertEqual(result, "correct")

    def test_automated_partial_classification(self):
        result = classify_automated(
            "Some answer",
            {"status": "scored", "score_percent": 50}
        )

        self.assertEqual(result, "partially_correct")

    def test_automated_incorrect_classification(self):
        result = classify_automated(
            "Wrong answer",
            {"status": "scored", "score_percent": 0}
        )

        self.assertEqual(result, "incorrect")

    def test_agreement_metrics(self):
        results = [
            {
                "human_label": "unanswered",
                "automated_label": "unanswered",
            },
            {
                "human_label": "incorrect",
                "automated_label": "needs_review",
            },
        ]

        metrics = calculate_metrics(results)

        self.assertEqual(metrics["total_questions"], 2)
        self.assertEqual(metrics["agreement_count"], 1)
        self.assertEqual(metrics["disagreement_count"], 1)
        self.assertEqual(metrics["agreement_rate_percent"], 50.0)

    def test_complete_comparison(self):
        answers = [
            {"id": "Q01", "answer": "I don't know"},
            {"id": "Q02", "answer": "Yes"},
        ]

        judgments = [
            {
                "id": "Q01",
                "human_label": "unanswered",
                "human_reason": "No answer provided."
            },
            {
                "id": "Q02",
                "human_label": "incorrect",
                "human_reason": "Incorrect claim."
            },
        ]

        evaluation = {
            "results": [
                {
                    "id": "Q01",
                    "status": "scored",
                    "score_percent": 0
                },
                {
                    "id": "Q02",
                    "status": "review",
                    "score_percent": 0
                },
            ]
        }

        report = compare_evaluations(
            answers,
            judgments,
            evaluation
        )

        self.assertEqual(
            report["metrics"]["agreement_count"],
            1
        )

        self.assertEqual(
            report["results"][0]["automated_label"],
            "unanswered"
        )

        self.assertEqual(
            report["results"][1]["automated_label"],
            "needs_review"
        )

    def test_mismatched_question_ids(self):
        with self.assertRaises(ValueError):
            compare_evaluations(
                [{"id": "Q01", "answer": "Yes"}],
                [{"id": "Q02", "human_label": "incorrect"}],
                {"results": [{"id": "Q01", "score_percent": 0}]}
            )

    def test_invalid_human_label(self):
        with self.assertRaises(ValueError):
            compare_evaluations(
                [{"id": "Q01", "answer": "Yes"}],
                [{
                    "id": "Q01",
                    "human_label": "unknown_category"
                }],
                {
                    "results": [{
                        "id": "Q01",
                        "status": "scored",
                        "score_percent": 0
                    }]
                }
            )


if __name__ == "__main__":
    unittest.main()

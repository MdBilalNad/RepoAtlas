
import argparse
import json
import re
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_ANSWERS = ROOT / "questions" / "blind_human_answers.json"
DEFAULT_JUDGMENTS = ROOT / "questions" / "human_judgments.json"
DEFAULT_EVALUATION = ROOT / "output" / "evaluation_human.json"
DEFAULT_OUTPUT = ROOT / "output" / "human_comparison.json"

VALID_LABELS = {
    "correct",
    "partially_correct",
    "incorrect",
    "unanswered",
    "needs_review",
}

UNKNOWN_PATTERNS = [
    r"^\s*i\s+don't\s+know\s*$",
    r"^\s*i\s+do\s+not\s+know\s*$",
    r"^\s*don't\s+know\s*$",
    r"^\s*not\s+sure\s*$",
    r"^\s*no\s+idea\s*$",
]


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as file:
        return json.load(file)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)


def is_unanswered(answer):
    text = str(answer or "").strip()

    if not text:
        return True

    return any(
        re.fullmatch(pattern, text, re.IGNORECASE)
        for pattern in UNKNOWN_PATTERNS
    )


def classify_automated(answer, evaluation):
    """
    Convert evaluator output into a comparison category.

    This is a conservative baseline, not a complete
    natural-language understanding system.
    """

    answer = str(answer or "").strip()

    if is_unanswered(answer):
        return "unanswered"

    if evaluation.get("status") == "review":
        return "needs_review"

    score = float(evaluation.get("score_percent", 0))

    if score >= 100:
        return "correct"

    if score > 0:
        return "partially_correct"

    return "incorrect"


def build_confusion_matrix(results):
    matrix = {
        label: {predicted: 0 for predicted in sorted(VALID_LABELS)}
        for label in sorted(VALID_LABELS)
    }

    for result in results:
        actual = result["human_label"]
        predicted = result["automated_label"]

        matrix[actual][predicted] += 1

    return matrix


def calculate_metrics(results):
    total = len(results)

    if total == 0:
        return {
            "total_questions": 0,
            "agreement_count": 0,
            "disagreement_count": 0,
            "agreement_rate_percent": 0.0,
        }

    agreement_count = sum(
        result["human_label"] == result["automated_label"]
        for result in results
    )

    disagreement_count = total - agreement_count

    return {
        "total_questions": total,
        "agreement_count": agreement_count,
        "disagreement_count": disagreement_count,
        "agreement_rate_percent": round(
            agreement_count / total * 100,
            2
        ),
    }


def compare_evaluations(answers, judgments, evaluation_report):
    answers_by_id = {
        item["id"]: item
        for item in answers
    }

    judgments_by_id = {
        item["id"]: item
        for item in judgments
    }

    evaluations_by_id = {
        item["id"]: item
        for item in evaluation_report.get("results", [])
    }

    answer_ids = set(answers_by_id)
    judgment_ids = set(judgments_by_id)
    evaluation_ids = set(evaluations_by_id)

    if answer_ids != judgment_ids:
        raise ValueError(
            "Answer and human judgment IDs do not match."
        )

    if answer_ids != evaluation_ids:
        raise ValueError(
            "Answer and evaluator report IDs do not match."
        )

    results = []

    for question_id in sorted(answer_ids):
        answer = answers_by_id[question_id]
        judgment = judgments_by_id[question_id]
        evaluation = evaluations_by_id[question_id]

        human_label = judgment["human_label"]

        if human_label not in VALID_LABELS:
            raise ValueError(
                f"Invalid human label for {question_id}: {human_label}"
            )

        automated_label = classify_automated(
            answer.get("answer", ""),
            evaluation
        )

        results.append({
            "id": question_id,
            "human_label": human_label,
            "automated_label": automated_label,
            "agreement": human_label == automated_label,
            "human_reason": judgment.get("human_reason", ""),
            "automated_score_percent": evaluation.get(
                "score_percent", 0
            ),
        })

    metrics = calculate_metrics(results)

    return {
        "experiment": "RepoAtlas Human vs Automated Evaluation",
        "version": "1.0",
        "metrics": metrics,
        "confusion_matrix": build_confusion_matrix(results),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Compare human judgments with RepoAtlas evaluations."
    )

    parser.add_argument(
        "--answers",
        type=Path,
        default=DEFAULT_ANSWERS
    )

    parser.add_argument(
        "--judgments",
        type=Path,
        default=DEFAULT_JUDGMENTS
    )

    parser.add_argument(
        "--evaluation",
        type=Path,
        default=DEFAULT_EVALUATION
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT
    )

    args = parser.parse_args()

    answers = load_json(args.answers)
    judgments = load_json(args.judgments)
    evaluation_report = load_json(args.evaluation)

    report = compare_evaluations(
        answers,
        judgments,
        evaluation_report
    )

    save_json(args.output, report)

    print("\nREPOATLAS HUMAN COMPARISON")
    print("=" * 45)

    for result in report["results"]:
        status = "AGREE" if result["agreement"] else "DISAGREE"

        print(
            f'{result["id"]} | '
            f'Human: {result["human_label"]} | '
            f'Automated: {result["automated_label"]} | '
            f'{status}'
        )

    metrics = report["metrics"]

    print("=" * 45)
    print(
        f'Agreement: {metrics["agreement_count"]}/'
        f'{metrics["total_questions"]}'
    )
    print(
        f'Agreement rate: '
        f'{metrics["agreement_rate_percent"]}%'
    )
    print(f"Report saved to: {args.output}")


if __name__ == "__main__":
    main()

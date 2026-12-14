
import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_GRAPH = ROOT / "output" / "graph.json"
DEFAULT_QUESTIONS = ROOT / "questions" / "manual_questions.json"
DEFAULT_ANSWERS = ROOT / "questions" / "sample_answers.json"
DEFAULT_REPORT = ROOT / "output" / "evaluation.json"


def load_json(path):
    with open(path, encoding="utf-8-sig") as file:
        return json.load(file)


def build_symbol_index(graph):
    nodes_by_label = {}
    aliases = {}

    for node in graph["nodes"]:
        file_path = node["file_path"]

        if node["kind"] == "module":
            label = file_path
        else:
            label = f"{file_path}.{node['name']}"

        nodes_by_label[label] = node

        aliases.setdefault(label, set()).add(label)

        if node["kind"] != "module":
            aliases.setdefault(node["name"], set()).add(label)

    # Only use short names when they identify one unique symbol.
    unique_aliases = {
        alias: next(iter(labels))
        for alias, labels in aliases.items()
        if len(labels) == 1
    }

    return nodes_by_label, unique_aliases


def find_mentioned_symbols(text, aliases):
    mentioned = set()

    for alias, label in aliases.items():
        pattern = (
            r"(?<![A-Za-z0-9_])"
            + re.escape(alias)
            + r"(?![A-Za-z0-9_])"
        )

        if re.search(pattern, text):
            mentioned.add(label)

    return mentioned


def calculate_metrics(expected, mentioned):
    true_positive = expected & mentioned
    false_positive = mentioned - expected
    false_negative = expected - mentioned

    precision = (
        len(true_positive) / len(mentioned)
        if mentioned else 0.0
    )

    recall = (
        len(true_positive) / len(expected)
        if expected else 0.0
    )

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0.0
    )

    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "score_percent": round(f1 * 100, 1),
        "matched": sorted(true_positive),
        "missing": sorted(false_negative),
        "extra": sorted(false_positive)
    }


def evaluate(graph, questions, answers):
    nodes_by_label, aliases = build_symbol_index(graph)

    answers_by_id = {
        answer["id"]: answer
        for answer in answers
    }

    results = []

    for question in questions:
        question_id = question["id"]

        if question_id not in answers_by_id:
            raise ValueError(
                f"Missing answer for question {question_id}"
            )

        answer_data = answers_by_id[question_id]

        answer_text = answer_data.get("answer", "")
        reasoning = answer_data.get("reasoning", "")

        combined_text = f"{answer_text} {reasoning}"

        if question["family"] == "negative_space":
            negative_claim = bool(
                re.search(
                    r"\b(no|not|none|neither|doesn't|don't|isn't|aren't|cannot|can't)\b",
                    combined_text,
                    re.IGNORECASE
                )
            )

            results.append({
                "id": question_id,
                "family": question["family"],
                "negative_claim_detected": negative_claim,
                "score_percent": 100.0 if negative_claim else 0.0,
                "status": "pass" if negative_claim else "review"
            })

            continue

        expected = set(question["expected_nodes"])

        for label in expected:
            if label not in nodes_by_label:
                raise ValueError(
                    f"{question_id}: Expected node not found: {label}"
                )

        mentioned = find_mentioned_symbols(
            combined_text,
            aliases
        )

        metrics = calculate_metrics(expected, mentioned)

        results.append({
            "id": question_id,
            "family": question["family"],
            **metrics
        })

    scored_results = [
        result["score_percent"]
        for result in results
    ]

    average_score = (
        round(sum(scored_results) / len(scored_results), 1)
        if scored_results else 0.0
    )

    return {
        "total_questions": len(results),
        "average_score_percent": average_score,
        "results": results
    }


def main():
    parser = argparse.ArgumentParser(
        description="RepoAtlas deterministic answer evaluator"
    )

    parser.add_argument("--graph", type=Path, default=DEFAULT_GRAPH)
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--answers", type=Path, default=DEFAULT_ANSWERS)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)

    args = parser.parse_args()

    graph = load_json(args.graph)
    questions = load_json(args.questions)
    answers = load_json(args.answers)

    report = evaluate(graph, questions, answers)

    args.output.parent.mkdir(parents=True, exist_ok=True)

    with open(args.output, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\nREPOATLAS EVALUATION")
    print("=" * 45)

    for result in report["results"]:
        print(
            f"{result['id']} | "
            f"{result['score_percent']:.1f}% | "
            f"{result.get('status', 'scored')}"
        )

        if "missing" in result:
            print("  Missing:", result["missing"])
            print("  Extra:", result["extra"])

    print("=" * 45)
    print(f"Average score: {report['average_score_percent']}%")
    print(f"Report saved to: {args.output}")


if __name__ == "__main__":
    main()

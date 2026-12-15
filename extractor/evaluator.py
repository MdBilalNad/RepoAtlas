
import argparse
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_GRAPH = ROOT / "output" / "graph.json"
DEFAULT_QUESTIONS = ROOT / "questions" / "manual_questions.json"
DEFAULT_ANSWERS = ROOT / "questions" / "sample_answers.json"
DEFAULT_REPORT = ROOT / "output" / "evaluation.json"

NODE_WEIGHT = 0.40
EDGE_WEIGHT = 0.60

CALL_EDGE_KINDS = {"call", "calls"}

RELATION_PATTERN = re.compile(
    r"\s*(?:calls?\s+into|calls?|invokes?|uses?|depends\s+on|"
    r"has\s+a\s+dependency\s+on|imports?|contains?|->|→)\s*",
    re.IGNORECASE,
)


def load_json(path):
    with open(path, encoding="utf-8-sig") as file:
        return json.load(file)


def label_for_node(node):
    if node["kind"] == "module":
        return node["file_path"]
    return f"{node['file_path']}.{node['name']}"


def build_symbol_index(graph):
    nodes_by_label = {}
    aliases = {}

    for node in graph["nodes"]:
        label = label_for_node(node)
        nodes_by_label[label] = node

        aliases.setdefault(label, set()).add(label)

        if node["kind"] != "module":
            aliases.setdefault(node["name"], set()).add(label)

        if node["kind"] == "module":
            aliases.setdefault(node["file_path"], set()).add(label)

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

        if re.search(pattern, text, re.IGNORECASE):
            mentioned.add(label)

    return mentioned


def find_symbol_occurrences(text, aliases):
    occurrences = []

    for alias, label in aliases.items():
        pattern = (
            r"(?<![A-Za-z0-9_])"
            + re.escape(alias)
            + r"(?![A-Za-z0-9_])"
        )

        for match in re.finditer(pattern, text, re.IGNORECASE):
            occurrences.append({
                "start": match.start(),
                "end": match.end(),
                "label": label,
                "length": match.end() - match.start(),
            })

    occurrences.sort(
        key=lambda item: (item["start"], -item["length"])
    )

    filtered = []

    for occurrence in occurrences:
        overlaps = any(
            occurrence["start"] < existing["end"]
            and occurrence["end"] > existing["start"]
            for existing in filtered
        )

        if not overlaps:
            filtered.append(occurrence)

    return sorted(filtered, key=lambda item: item["start"])


def find_mentioned_edges(text, aliases):
    mentioned = set()

    sentences = re.split(
        r"(?<=[.!?])\s+|[;\n]+",
        text,
    )

    for sentence in sentences:
        occurrences = find_symbol_occurrences(sentence, aliases)

        for index in range(len(occurrences) - 1):
            source = occurrences[index]
            target = occurrences[index + 1]

            if source["label"] == target["label"]:
                continue

            connector = sentence[source["end"]:target["start"]]

            if RELATION_PATTERN.fullmatch(connector):
                mentioned.add((source["label"], target["label"]))

    return mentioned


def build_graph_edges(graph):
    labels = {
        node["id"]: label_for_node(node)
        for node in graph["nodes"]
    }

    result = set()

    for edge in graph["edges"]:
        source = labels.get(edge.get("source"))
        target = labels.get(edge.get("target"))

        if source and target:
            result.add((source, target))

    return result


def build_graph_call_edges(graph):
    """Backward-compatible helper returning only function call edges."""
    labels = {
        node["id"]: label_for_node(node)
        for node in graph["nodes"]
    }

    result = set()

    for edge in graph["edges"]:
        if edge.get("kind", "").lower() not in CALL_EDGE_KINDS:
            continue

        source = labels.get(edge.get("source"))
        target = labels.get(edge.get("target"))

        if source and target:
            result.add((source, target))

    return result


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
        "matched": sorted(true_positive),
        "missing": sorted(false_negative),
        "extra": sorted(false_positive),
    }


def evaluate_node_list(question, answer_text, aliases):
    expected_nodes = set(question.get("expected_nodes", []))

    root = question.get("root_label")

    if root:
        expected_nodes.discard(root)

    mentioned_nodes = find_mentioned_symbols(
        answer_text,
        aliases,
    )

    if root:
        mentioned_nodes.discard(root)

    metrics = calculate_metrics(
        expected_nodes,
        mentioned_nodes,
    )

    score = round(metrics["f1"] * 100, 1)

    return {
        "id": question["id"],
        "family": question["family"],
        "question_type": question.get("question_type"),
        "score_percent": score,
        "node_score_percent": score,
        "matched_nodes": metrics["matched"],
        "missing_nodes": metrics["missing"],
        "extra_nodes": metrics["extra"],
        "status": "scored",
    }


def get_traversal_root(question):
    edges = question.get("expected_edges", [])

    if not edges:
        return question.get("root_label")

    direction = question.get(
        "expected_direction",
        question.get("direction", "none"),
    )

    if direction == "outgoing":
        sources = {
            edge[0] if isinstance(edge, (list, tuple))
            else edge.split(" -> ", 1)[0]
            for edge in edges
        }

        return next(iter(sources)) if len(sources) == 1 else None

    if direction == "upstream":
        first = edges[0]

        if isinstance(first, (list, tuple)):
            return first[1]

        return first.split(" -> ", 1)[1]

    return question.get("root_label")


def evaluate_negative_space(graph, question, answer_text):
    target_file = question["expected_nodes"][0]

    target_nodes = {
        node["id"]
        for node in graph["nodes"]
        if node["file_path"] == target_file
    }

    if not target_nodes:
        raise ValueError(
            f"{question['id']}: Negative-space target not found"
        )

    relevant_edges = [
        edge for edge in graph["edges"]
        if edge.get("kind", "").lower() in {
            "call", "calls", "import", "imports"
        }
        and (
            edge.get("source") in target_nodes
            or edge.get("target") in target_nodes
        )
    ]

    graph_has_relationship = bool(relevant_edges)

    negative_claim = bool(
        re.search(
            r"\b(no|not|none|neither|doesn't|don't|isn't|aren't|"
            r"cannot|can't|without)\b",
            answer_text,
            re.IGNORECASE,
        )
    )

    positive_claim = bool(
        re.search(
            r"\b(is|are|has|have|calls?|imports?|uses?|connected)\b",
            answer_text,
            re.IGNORECASE,
        )
    )

    answer_correct = (
        negative_claim and not positive_claim
        if question["negative_space_expected"]
        else positive_claim and not negative_claim
    )

    graph_correct = (
        not graph_has_relationship
        if question["negative_space_expected"]
        else graph_has_relationship
    )

    passed = answer_correct and graph_correct

    return {
        "id": question["id"],
        "family": question["family"],
        "score_percent": 100.0 if passed else 0.0,
        "status": "pass" if passed else "review",
    }


def evaluate(graph, questions, answers):
    nodes_by_label, aliases = build_symbol_index(graph)
    graph_edges = build_graph_edges(graph)

    answers_by_id = {
        answer["id"]: answer
        for answer in answers
    }

    if len(answers_by_id) != len(answers):
        raise ValueError("Duplicate answer IDs found")

    results = []

    for question in questions:
        question_id = question["id"]

        if question_id not in answers_by_id:
            raise ValueError(
                f"Missing answer for question {question_id}"
            )

        answer_text = answers_by_id[question_id].get(
            "answer", ""
        ).strip()

        if question["family"] == "negative_space":
            results.append(
                evaluate_negative_space(
                    graph,
                    question,
                    answer_text,
                )
            )
            continue

        if question.get("answer_mode") == "node_list":
            results.append(
                evaluate_node_list(
                    question,
                    answer_text,
                    aliases,
                )
            )
            continue

        expected_nodes = set(question["expected_nodes"])

        for label in expected_nodes:
            if label not in nodes_by_label:
                raise ValueError(
                    f"{question_id}: Expected node not found: {label}"
                )

        root = get_traversal_root(question)
        expected_nodes.discard(root)

        mentioned_nodes = find_mentioned_symbols(
            answer_text,
            aliases,
        )
        mentioned_nodes.discard(root)

        node_metrics = calculate_metrics(
            expected_nodes,
            mentioned_nodes,
        )

        expected_edges = {
            tuple(edge) for edge in question["expected_edges"]
        }

        mentioned_edges = find_mentioned_edges(
            answer_text,
            aliases,
        )

        edge_metrics = calculate_metrics(
            expected_edges,
            mentioned_edges,
        )

        extra_valid_edges = (
            set(edge_metrics["extra"]) & graph_edges
        )
        fabricated_edges = (
            set(edge_metrics["extra"]) - graph_edges
        )

        final_score = (
            NODE_WEIGHT * node_metrics["f1"]
            + EDGE_WEIGHT * edge_metrics["f1"]
        ) * 100

        results.append({
            "id": question_id,
            "family": question["family"],
            "question_type": question.get("question_type"),
            "score_percent": round(final_score, 1),
            "node_score_percent": round(
                node_metrics["f1"] * 100, 1
            ),
            "edge_score_percent": round(
                edge_metrics["f1"] * 100, 1
            ),
            "matched_nodes": node_metrics["matched"],
            "missing_nodes": node_metrics["missing"],
            "extra_nodes": node_metrics["extra"],
            "matched_edges": [
                list(edge) for edge in edge_metrics["matched"]
            ],
            "missing_edges": [
                list(edge) for edge in edge_metrics["missing"]
            ],
            "extra_edges": [
                list(edge) for edge in edge_metrics["extra"]
            ],
            "extra_valid_graph_edges": [
                list(edge) for edge in sorted(extra_valid_edges)
            ],
            "fabricated_edges": [
                list(edge) for edge in sorted(fabricated_edges)
            ],
            "status": "scored",
        })

    average = (
        round(
            sum(item["score_percent"] for item in results)
            / len(results),
            1,
        )
        if results else 0.0
    )

    return {
        "total_questions": len(results),
        "average_score_percent": average,
        "results": results,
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

    with args.output.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\nREPOATLAS EVALUATION")
    print("=" * 45)

    for result in report["results"]:
        print(
            f"{result['id']} | "
            f"{result['score_percent']:.1f}% | "
            f"{result['status']}"
        )

    print("=" * 45)
    print(f"Average score: {report['average_score_percent']}%")
    print(f"Report saved to: {args.output}")


if __name__ == "__main__":
    main()

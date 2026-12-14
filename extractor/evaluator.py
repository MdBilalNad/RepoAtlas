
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

RELATION_PATTERN = re.compile(
    r"\s*(?:"
    r"calls?\s+into|"
    r"calls?|"
    r"invokes?|"
    r"uses?|"
    r"depends\s+on|"
    r"has\s+a\s+dependency\s+on|"
    r"->|"
    r"→"
    r")\s*",
    re.IGNORECASE
)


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
                "length": match.end() - match.start()
            })

    # Prefer the longest alias when aliases overlap.
    occurrences.sort(
        key=lambda item: (
            item["start"],
            -item["length"]
        )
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
    mentioned_edges = set()

    # Do not split on periods: Python labels contain periods.
    sentences = re.split(
        r"(?<=[.!?])\s+|[;\n]+",
        text
    )

    for sentence in sentences:
        occurrences = find_symbol_occurrences(
            sentence,
            aliases
        )

        for index in range(len(occurrences) - 1):
            source = occurrences[index]
            target = occurrences[index + 1]

            if source["label"] == target["label"]:
                continue

            connector = sentence[source["end"]:target["start"]]

            if RELATION_PATTERN.fullmatch(connector):
                mentioned_edges.add((
                    source["label"],
                    target["label"]
                ))

    return mentioned_edges


def build_graph_call_edges(graph):
    node_labels = {}

    for node in graph["nodes"]:
        if node["kind"] == "module":
            label = node["file_path"]
        else:
            label = f"{node['file_path']}.{node['name']}"

        node_labels[node["id"]] = label

    graph_edges = set()

    for edge in graph["edges"]:
        if edge["kind"] not in {"call", "calls"}:
            continue

        source = node_labels.get(edge["source"])
        target = node_labels.get(edge["target"])

        if source and target:
            graph_edges.add((source, target))

    return graph_edges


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
        "extra": sorted(false_positive)
    }


def get_traversal_root(question):
    edges = question["expected_edges"]

    if not edges:
        return None

    if question["expected_direction"] == "outgoing":
        sources = {source for source, _ in edges}
        return next(iter(sources)) if len(sources) == 1 else None

    if question["expected_direction"] == "upstream":
        return edges[0][1]

    return None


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
        if edge["kind"] in {"call", "calls", "import", "imports"}
        and (
            edge["source"] in target_nodes
            or edge["target"] in target_nodes
        )
    ]

    graph_has_relationship = bool(relevant_edges)

    negative_claim = bool(
        re.search(
            r"\b(no|not|none|neither|doesn't|don't|isn't|aren't|"
            r"cannot|can't|without)\b",
            answer_text,
            re.IGNORECASE
        )
    )

    positive_claim = bool(
        re.search(
            r"\b(is|are|has|have|calls?|imports?|uses?|connected)\b",
            answer_text,
            re.IGNORECASE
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
        "negative_claim_detected": negative_claim,
        "positive_claim_detected": positive_claim,
        "graph_relationship_found": graph_has_relationship,
        "score_percent": 100.0 if passed else 0.0,
        "status": "pass" if passed else "review"
    }


def evaluate(graph, questions, answers):
    nodes_by_label, aliases = build_symbol_index(graph)
    graph_call_edges = build_graph_call_edges(graph)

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

        answer_data = answers_by_id[question_id]
        answer_text = answer_data.get("answer", "").strip()

        if question["family"] == "negative_space":
            results.append(
                evaluate_negative_space(
                    graph,
                    question,
                    answer_text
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
            aliases
        )
        mentioned_nodes.discard(root)

        node_metrics = calculate_metrics(
            expected_nodes,
            mentioned_nodes
        )

        expected_edges = {
            tuple(edge) for edge in question["expected_edges"]
        }

        for source, target in expected_edges:
            if source not in nodes_by_label or target not in nodes_by_label:
                raise ValueError(
                    f"{question_id}: Invalid expected edge: "
                    f"{source} -> {target}"
                )

        mentioned_edges = find_mentioned_edges(
            answer_text,
            aliases
        )

        edge_metrics = calculate_metrics(
            expected_edges,
            mentioned_edges
        )

        extra_valid_graph_edges = (
            set(edge_metrics["extra"]) & graph_call_edges
        )

        fabricated_edges = (
            set(edge_metrics["extra"]) - graph_call_edges
        )

        final_score = (
            NODE_WEIGHT * node_metrics["f1"]
            + EDGE_WEIGHT * edge_metrics["f1"]
        ) * 100

        results.append({
            "id": question_id,
            "family": question["family"],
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
                list(edge)
                for edge in sorted(extra_valid_graph_edges)
            ],
            "fabricated_edges": [
                list(edge)
                for edge in sorted(fabricated_edges)
            ],
            "status": "scored"
        })

    average_score = (
        round(
            sum(result["score_percent"] for result in results)
            / len(results),
            1
        )
        if results else 0.0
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
            f"{result['status']}"
        )

        if "node_score_percent" in result:
            print(f"  Nodes: {result['node_score_percent']}%")
            print(f"  Edges: {result['edge_score_percent']}%")
            print("  Missing nodes:", result["missing_nodes"])
            print("  Missing edges:", result["missing_edges"])
            print("  Extra valid edges:", result["extra_valid_graph_edges"])
            print("  Fabricated edges:", result["fabricated_edges"])

    print("=" * 45)
    print(f"Average score: {report['average_score_percent']}%")
    print(f"Report saved to: {args.output}")


if __name__ == "__main__":
    main()

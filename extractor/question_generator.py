
import argparse
import json
from collections import defaultdict
from pathlib import Path

from extractor.graph_utils import RepositoryGraph


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_GRAPH = ROOT / "output" / "graph.json"
DEFAULT_CANDIDATES = ROOT / "questions" / "generated_candidates.json"
DEFAULT_QUESTIONS = ROOT / "questions" / "generated_questions.json"

FAMILY_ORDER = [
    "impact",
    "edge_traversal",
    "negative_space",
]


def edge_to_label(graph, edge):
    source = graph.get_node_label(edge["source"])
    target = graph.get_node_label(edge["target"])

    return f"{source} -> {target}"


def build_question(
    question_id,
    family,
    question,
    root_node,
    result,
    graph,
    direction,
    negative_space_expected=False,
):
    root_label = graph.get_node_label(root_node["id"])

    result_nodes = sorted(
        result["nodes"],
        key=lambda node: graph.get_node_label(node["id"]),
    )

    all_nodes = [root_node] + result_nodes

    node_labels = sorted({
        graph.get_node_label(node["id"])
        for node in all_nodes
    })

    edge_labels = sorted({
        edge_to_label(graph, edge)
        for edge in result["edges"]
    })

    return {
        "id": question_id,
        "family": family,
        "question": question,
        "expected_nodes": node_labels,
        "expected_edges": edge_labels,
        "direction": direction,
        "negative_space_expected": negative_space_expected,
        "region": root_node["file_path"],
        "evidence_subgraph": {
            "nodes": node_labels,
            "edges": edge_labels,
        },
    }


def generate_candidates(graph):
    candidates = []

    functions = sorted(
        graph.get_function_nodes(),
        key=lambda node: graph.get_node_label(node["id"]),
    )

    modules = sorted(
        graph.get_module_nodes(),
        key=lambda node: graph.get_node_label(node["id"]),
    )

    for function in functions:
        label = graph.get_node_label(function["id"])

        # Impact questions: direct and transitive callers.
        direct_callers = graph.direct_callers(function["id"])
        transitive_callers = graph.transitive_callers(function["id"])

        if direct_callers["edges"]:
            candidates.append({
                "family": "impact",
                "root": function,
                "result": direct_callers,
                "direction": "upstream",
                "question": (
                    f"If {label} changes, which functions call it directly?"
                ),
            })

        if (
            transitive_callers["edges"]
            and len(transitive_callers["edges"])
            > len(direct_callers["edges"])
        ):
            candidates.append({
                "family": "impact",
                "root": function,
                "result": transitive_callers,
                "direction": "upstream",
                "question": (
                    f"If {label} changes, which functions may be affected "
                    "through direct or transitive callers?"
                ),
            })

        # Edge traversal questions: direct and transitive callees.
        direct_callees = graph.direct_callees(function["id"])
        transitive_callees = graph.transitive_callees(function["id"])

        if direct_callees["edges"]:
            candidates.append({
                "family": "edge_traversal",
                "root": function,
                "result": direct_callees,
                "direction": "outgoing",
                "question": (
                    f"Starting at {label}, which functions does it call directly?"
                ),
            })

        if (
            transitive_callees["edges"]
            and len(transitive_callees["edges"])
            > len(direct_callees["edges"])
        ):
            candidates.append({
                "family": "edge_traversal",
                "root": function,
                "result": transitive_callees,
                "direction": "outgoing",
                "question": (
                    f"Starting at {label}, trace its direct and indirect "
                    "function calls."
                ),
            })

    # Negative-space questions: modules without call/import relationships.
    for module in modules:
        if graph.has_call_or_import_relationship(module["id"]):
            continue

        label = graph.get_node_label(module["id"])

        candidates.append({
            "family": "negative_space",
            "root": module,
            "result": {
                "nodes": [],
                "edges": [],
            },
            "direction": "none",
            "question": (
                f"Does {label} have any direct function-call or "
                "import relationship with another module in the repository?"
            ),
        })

    # Remove duplicate questions and evidence combinations.
    unique = {}
    for candidate in candidates:
        key = (
            candidate["family"],
            candidate["root"]["id"],
            candidate["direction"],
            tuple(sorted(edge["id"] for edge in candidate["result"]["edges"])),
        )
        unique[key] = candidate

    ordered = sorted(
        unique.values(),
        key=lambda item: (
            FAMILY_ORDER.index(item["family"]),
            item["root"]["file_path"],
            item["root"]["name"],
            item["direction"],
            len(item["result"]["edges"]),
        ),
    )

    generated = []

    for index, candidate in enumerate(ordered, start=1):
        generated.append(
            build_question(
                question_id=f"G{index:03d}",
                family=candidate["family"],
                question=candidate["question"],
                root_node=candidate["root"],
                result=candidate["result"],
                graph=graph,
                direction=candidate["direction"],
                negative_space_expected=(
                    candidate["family"] == "negative_space"
                ),
            )
        )

    return generated


def select_diverse(candidates, limit):
    """Select questions across families and repository regions."""

    buckets = {
        family: [
            candidate
            for candidate in candidates
            if candidate["family"] == family
        ]
        for family in FAMILY_ORDER
    }

    selected = []
    region_counts = defaultdict(int)

    while len(selected) < limit:
        added_this_round = False

        for family in FAMILY_ORDER:
            remaining = [
                candidate
                for candidate in buckets[family]
                if candidate not in selected
            ]

            if not remaining:
                continue

            remaining.sort(
                key=lambda candidate: (
                    region_counts[candidate["region"]],
                    candidate["region"],
                    candidate["id"],
                )
            )

            chosen = remaining[0]
            selected.append(chosen)
            region_counts[chosen["region"]] += 1
            added_this_round = True

            if len(selected) >= limit:
                break

        if not added_this_round:
            break

    return selected


def save_json(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(
        description="Generate deterministic repository comprehension questions."
    )

    parser.add_argument(
        "--graph",
        default=str(DEFAULT_GRAPH),
        help="Path to graph.json",
    )

    parser.add_argument(
        "--candidates-output",
        default=str(DEFAULT_CANDIDATES),
        help="Path for generated candidate questions",
    )

    parser.add_argument(
        "--output",
        default=str(DEFAULT_QUESTIONS),
        help="Path for selected questions",
    )

    parser.add_argument(
        "--candidate-limit",
        type=int,
        default=20,
        help="Maximum number of candidates to retain",
    )

    parser.add_argument(
        "--question-limit",
        type=int,
        default=10,
        help="Maximum number of final questions to select",
    )

    args = parser.parse_args()

    if args.candidate_limit < 1 or args.question_limit < 1:
        parser.error("Question limits must be positive integers.")

    graph = RepositoryGraph.from_file(args.graph)

    all_candidates = generate_candidates(graph)

    candidates = select_diverse(
        all_candidates,
        args.candidate_limit,
    )

    selected = select_diverse(
        candidates,
        args.question_limit,
    )

    save_json(candidates, args.candidates_output)
    save_json(selected, args.output)

    print("QUESTION GENERATION COMPLETE")
    print(f"Total generated candidates: {len(all_candidates)}")
    print(f"Candidates retained: {len(candidates)}")
    print(f"Final questions selected: {len(selected)}")

    print("\nSELECTED FAMILY COUNTS:")
    for family in FAMILY_ORDER:
        count = sum(
            question["family"] == family
            for question in selected
        )
        print(f"{family}: {count}")

    print("\nOUTPUT FILES:")
    print(args.candidates_output)
    print(args.output)


if __name__ == "__main__":
    main()

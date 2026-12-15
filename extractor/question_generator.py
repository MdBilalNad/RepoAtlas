
import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_GRAPH = ROOT / "output" / "graph.json"
DEFAULT_CANDIDATES = ROOT / "questions" / "generated_candidates.json"
DEFAULT_OUTPUT = ROOT / "questions" / "generated_questions.json"

CONTAINS = {"contains"}
CALLS = {"call", "calls"}
IMPORTS = {"import", "imports"}

QUESTION_TYPE_ORDER = [
    "file_membership",
    "symbol_location",
    "direct_call",
    "direct_caller",
    "file_import",
    "file_imported_by",
    "negative_space",
]


def node_label(node):
    if node["kind"] == "module":
        return node["file_path"]
    return f"{node['file_path']}.{node['name']}"


def edge_label(source, target):
    return f"{source} -> {target}"


def build_question(
    question_id,
    question_type,
    family,
    question,
    root,
    expected_nodes,
    expected_edges,
    direction,
    region,
    negative_space=False,
):
    nodes = sorted(set(expected_nodes))
    edges = sorted(set(expected_edges))

    return {
        "id": question_id,
        "question_type": question_type,
        "family": family,
        "difficulty": "easy",
        "question": question,
        "answer_mode": "node_list",
        "root_label": root,
        "expected_nodes": nodes,
        "expected_edges": edges,
        "direction": direction,
        "negative_space_expected": negative_space,
        "region": region,
        "evidence_subgraph": {
            "nodes": nodes,
            "edges": edges,
        },
    }


def generate_candidates(graph):
    nodes = graph.nodes

    labels = {
        node_id: node_label(node)
        for node_id, node in nodes.items()
    }

    candidates = []

    def add_candidate(**kwargs):
        candidates.append(
            build_question(
                question_id=f"G{len(candidates) + 1:03d}",
                **kwargs,
            )
        )

    # 1. File membership.
    for module_id, module in sorted(nodes.items()):
        if module.get("kind") != "module":
            continue

        members = []

        for edge in graph.edges:
            if (
                edge.get("kind", "").lower() in CONTAINS
                and edge.get("source") == module_id
                and edge.get("target") in nodes
            ):
                member = nodes[edge["target"]]

                if member.get("kind") in {"function", "class"}:
                    members.append((edge, member))

        if not members:
            continue

        expected_nodes = [labels[module_id]]
        expected_edges = []

        for edge, member in members:
            expected_nodes.append(labels[member["id"]])
            expected_edges.append(
                edge_label(
                    labels[edge["source"]],
                    labels[edge["target"]],
                )
            )

        add_candidate(
            question_type="file_membership",
            family="edge_traversal",
            question=(
                f"Which functions and classes are defined in "
                f"`{module['file_path']}`?"
            ),
            root=labels[module_id],
            expected_nodes=expected_nodes,
            expected_edges=expected_edges,
            direction="outgoing",
            region=module["file_path"],
        )

    # 2. Symbol location.
    for edge in graph.edges:
        if edge.get("kind", "").lower() not in CONTAINS:
            continue

        module = nodes.get(edge.get("source"))
        symbol = nodes.get(edge.get("target"))

        if not module or not symbol:
            continue

        if module.get("kind") != "module":
            continue

        if symbol.get("kind") not in {"function", "class"}:
            continue

        add_candidate(
            question_type="symbol_location",
            family="edge_traversal",
            question=(
                f"Which file contains the "
                f"{symbol['kind']} `{symbol['name']}`?"
            ),
            root=labels[symbol["id"]],
            expected_nodes=[
                labels[symbol["id"]],
                labels[module["id"]],
            ],
            expected_edges=[
                edge_label(
                    labels[module["id"]],
                    labels[symbol["id"]],
                )
            ],
            direction="upstream",
            region=symbol["file_path"],
        )

    # 3. Direct function calls and callers.
    for edge in graph.edges:
        if edge.get("kind", "").lower() not in CALLS:
            continue

        source = nodes.get(edge.get("source"))
        target = nodes.get(edge.get("target"))

        if not source or not target:
            continue

        if (
            source.get("kind") != "function"
            or target.get("kind") != "function"
        ):
            continue

        source_label = labels[source["id"]]
        target_label = labels[target["id"]]

        add_candidate(
            question_type="direct_call",
            family="edge_traversal",
            question=(
                f"Which function is directly called by "
                f"`{source['name']}`?"
            ),
            root=source_label,
            expected_nodes=[source_label, target_label],
            expected_edges=[
                edge_label(source_label, target_label)
            ],
            direction="outgoing",
            region=source["file_path"],
        )

        add_candidate(
            question_type="direct_caller",
            family="impact",
            question=(
                f"Which function directly calls "
                f"`{target['name']}`?"
            ),
            root=target_label,
            expected_nodes=[target_label, source_label],
            expected_edges=[
                edge_label(source_label, target_label)
            ],
            direction="upstream",
            region=target["file_path"],
        )

    # 4. File import relationships.
    for edge in graph.edges:
        if edge.get("kind", "").lower() not in IMPORTS:
            continue

        source = nodes.get(edge.get("source"))
        target = nodes.get(edge.get("target"))

        if not source or not target:
            continue

        if (
            source.get("kind") != "module"
            or target.get("kind") != "module"
        ):
            continue

        source_label = labels[source["id"]]
        target_label = labels[target["id"]]

        add_candidate(
            question_type="file_import",
            family="edge_traversal",
            question=(
                f"Which file is directly imported by "
                f"`{source['file_path']}`?"
            ),
            root=source_label,
            expected_nodes=[source_label, target_label],
            expected_edges=[
                edge_label(source_label, target_label)
            ],
            direction="outgoing",
            region=source["file_path"],
        )

        add_candidate(
            question_type="file_imported_by",
            family="impact",
            question=(
                f"Which file directly imports "
                f"`{target['file_path']}`?"
            ),
            root=target_label,
            expected_nodes=[target_label, source_label],
            expected_edges=[
                edge_label(source_label, target_label)
            ],
            direction="upstream",
            region=target["file_path"],
        )

    # 5. Negative-space questions.
    # Generate one for files with no call/import relationships.
    for module_id, module in sorted(nodes.items()):
        if module.get("kind") != "module":
            continue

        file_node_ids = {
            node_id
            for node_id, node in nodes.items()
            if node.get("file_path") == module["file_path"]
        }

        has_relationship = any(
            edge.get("kind", "").lower() in CALLS | IMPORTS
            and (
                edge.get("source") in file_node_ids
                or edge.get("target") in file_node_ids
            )
            for edge in graph.edges
        )

        is_init = Path(module["file_path"]).name == "__init__.py"

        if has_relationship and not is_init:
            continue

        add_candidate(
            question_type="negative_space",
            family="negative_space",
            question=(
                f"Does `{module['file_path']}` have any direct "
                f"call or import relationships?"
            ),
            root=labels[module_id],
            expected_nodes=[labels[module_id]],
            expected_edges=[],
            direction="none",
            region=module["file_path"],
            negative_space=True,
        )

    # Stable duplicate removal.
    unique = []
    seen = set()

    for candidate in candidates:
        signature = (
            candidate["question_type"],
            candidate["question"],
            tuple(candidate["expected_edges"]),
        )

        if signature in seen:
            continue

        seen.add(signature)
        candidate["id"] = f"G{len(unique) + 1:03d}"
        unique.append(candidate)

    return unique


def select_diverse(candidates, limit):
    buckets = {
        question_type: [
            candidate
            for candidate in candidates
            if candidate["question_type"] == question_type
        ]
        for question_type in QUESTION_TYPE_ORDER
    }

    selected = []
    used_ids = set()
    used_roots = set()

    # First pass: favour different roots.
    while len(selected) < limit:
        added = False

        for question_type in QUESTION_TYPE_ORDER:
            available = [
                item for item in buckets[question_type]
                if item["id"] not in used_ids
                and item["root_label"] not in used_roots
            ]

            if not available:
                continue

            item = available[0]
            selected.append(item)
            used_ids.add(item["id"])
            used_roots.add(item["root_label"])
            added = True

            if len(selected) >= limit:
                break

        if not added:
            break

    # Second pass: fill remaining slots.
    if len(selected) < limit:
        for question_type in QUESTION_TYPE_ORDER:
            for item in buckets[question_type]:
                if item["id"] in used_ids:
                    continue

                selected.append(item)
                used_ids.add(item["id"])

                if len(selected) >= limit:
                    return selected

    return selected


def save_json(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(
        description="Generate repository-specific comprehension questions."
    )

    parser.add_argument("--graph", default=str(DEFAULT_GRAPH))
    parser.add_argument("--candidates-output", default=str(DEFAULT_CANDIDATES))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--candidate-limit", type=int, default=200)
    parser.add_argument("--question-limit", type=int, default=10)

    args = parser.parse_args()

    if args.candidate_limit < 1 or args.question_limit < 1:
        parser.error("Limits must be positive integers.")

    from extractor.graph_utils import RepositoryGraph

    graph = RepositoryGraph.from_file(args.graph)
    candidates = generate_candidates(graph)
    candidates = candidates[:args.candidate_limit]

    selected = select_diverse(
        candidates,
        args.question_limit,
    )

    save_json(candidates, args.candidates_output)
    save_json(selected, args.output)

    from collections import Counter

    print("QUESTION GENERATION COMPLETE")
    print(f"Candidates: {len(candidates)}")
    print(f"Selected: {len(selected)}")
    print("Types:", dict(
        Counter(item["question_type"] for item in selected)
    ))

    for item in selected:
        print(
            f"{item['id']} [{item['question_type']}] "
            f"{item['question']}"
        )


if __name__ == "__main__":
    main()

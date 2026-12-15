
import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_GRAPH = ROOT / "output" / "graph.json"
DEFAULT_CANDIDATES = ROOT / "questions" / "generated_candidates.json"
DEFAULT_ACCEPTED = ROOT / "questions" / "quality_candidates.json"
DEFAULT_SELECTED = ROOT / "questions" / "quality_questions.json"
DEFAULT_REPORT = ROOT / "output" / "quality_report.json"

VALID_FAMILIES = {
    "impact",
    "edge_traversal",
    "negative_space",
}

FAMILY_ORDER = [
    "edge_traversal",
    "impact",
    "negative_space",
]

CALLS = {"call", "calls"}
IMPORTS = {"import", "imports"}


def node_label(node):
    if node["kind"] == "module":
        return node["file_path"]
    return f"{node['file_path']}.{node['name']}"


def build_label_index(graph):
    return {
        node_label(node): node_id
        for node_id, node in graph.nodes.items()
    }


def get_candidate_edges(candidate):
    return candidate.get("evidence_subgraph", {}).get("edges", [])


def get_candidate_nodes(candidate):
    return candidate.get("evidence_subgraph", {}).get("nodes", [])


def build_actual_edges(graph):
    result = set()

    for edge in graph.edges:
        source = graph.nodes.get(edge.get("source"))
        target = graph.nodes.get(edge.get("target"))

        if source is None or target is None:
            continue

        result.add(
            f"{node_label(source)} -> {node_label(target)}"
        )

    return result


def has_file_relationship(graph, file_path):
    file_node_ids = {
        node_id
        for node_id, node in graph.nodes.items()
        if node.get("file_path") == file_path
    }

    return any(
        edge.get("kind", "").lower() in CALLS | IMPORTS
        and (
            edge.get("source") in file_node_ids
            or edge.get("target") in file_node_ids
        )
        for edge in graph.edges
    )


def validate_candidate(candidate, graph, label_index, actual_edges):
    reasons = []

    family = candidate.get("family")
    question = candidate.get("question", "").strip()

    if family not in VALID_FAMILIES:
        reasons.append("invalid_question_family")

    if not question:
        reasons.append("empty_question")

    expected_nodes = set(candidate.get("expected_nodes", []))
    expected_edges = set(candidate.get("expected_edges", []))

    evidence_nodes = set(get_candidate_nodes(candidate))
    evidence_edges = set(get_candidate_edges(candidate))

    if not evidence_nodes:
        reasons.append("missing_evidence_nodes")

    if evidence_nodes != expected_nodes:
        reasons.append("evidence_node_mismatch")

    if evidence_edges != expected_edges:
        reasons.append("evidence_edge_mismatch")

    for label in evidence_nodes:
        if label not in label_index:
            reasons.append(f"unknown_evidence_node:{label}")

    for edge in evidence_edges:
        if edge not in actual_edges:
            reasons.append(f"edge_not_in_graph:{edge}")

    root_label = candidate.get("root_label")

    if not root_label:
        reasons.append("missing_root_label")
    elif root_label not in label_index:
        reasons.append("unknown_root_node")
    elif root_label not in evidence_nodes:
        reasons.append("root_missing_from_evidence")

    if family == "negative_space":
        if candidate.get("negative_space_expected") is not True:
            reasons.append("negative_space_flag_missing")

        if expected_edges:
            reasons.append("negative_space_contains_edges")

        if len(expected_nodes) != 1:
            reasons.append("negative_space_invalid_target")

        if expected_nodes:
            target = next(iter(expected_nodes))
            node_id = label_index.get(target)
            node = graph.nodes.get(node_id) if node_id else None

            if node is None or node.get("kind") != "module":
                reasons.append("negative_space_target_not_module")
            else:
                if Path(node["file_path"]).name == "__init__.py":
                    reasons.append("trivial_root_module")

                if has_file_relationship(graph, node["file_path"]):
                    reasons.append("negative_space_relationship_exists")

    elif candidate.get("negative_space_expected") is True:
        reasons.append("incorrect_negative_space_flag")

    elif not evidence_edges:
        reasons.append("insufficient_relationship_evidence")

    return {
        "candidate_id": candidate.get("id", "UNKNOWN"),
        "valid": not reasons,
        "rejection_reasons": reasons,
        "root_label": root_label,
    }


def score_candidate(candidate, validation):
    if not validation["valid"]:
        return 0

    nodes = get_candidate_nodes(candidate)
    edges = get_candidate_edges(candidate)

    score = 50
    score += min(len(edges) * 5, 25)
    score += min(max(len(nodes) - 1, 0) * 5, 20)

    return min(score, 100)


def evaluate_candidates(candidates, graph):
    label_index = build_label_index(graph)
    actual_edges = build_actual_edges(graph)

    accepted = []
    rejected = []
    seen = set()

    for candidate in candidates:
        validation = validate_candidate(
            candidate,
            graph,
            label_index,
            actual_edges,
        )

        if not validation["valid"]:
            rejected.append({
                "id": candidate.get("id", "UNKNOWN"),
                "question": candidate.get("question", ""),
                "reasons": validation["rejection_reasons"],
            })
            continue

        signature = (
            candidate.get("family"),
            candidate.get("question_type"),
            validation["root_label"],
            candidate.get("direction"),
            tuple(sorted(get_candidate_edges(candidate))),
        )

        if signature in seen:
            rejected.append({
                "id": candidate.get("id", "UNKNOWN"),
                "question": candidate.get("question", ""),
                "reasons": ["duplicate_question_evidence"],
            })
            continue

        seen.add(signature)

        scored = dict(candidate)
        scored["quality_score"] = score_candidate(
            candidate,
            validation,
        )
        scored["quality_root"] = validation["root_label"]

        accepted.append(scored)

    accepted.sort(
        key=lambda item: (
            FAMILY_ORDER.index(item["family"]),
            -item["quality_score"],
            item.get("region", ""),
            item["id"],
        )
    )

    return accepted, rejected


def select_quality_questions(accepted, limit=10):
    buckets = {
        family: [
            item for item in accepted
            if item["family"] == family
        ]
        for family in FAMILY_ORDER
    }

    selected = []
    used_ids = set()
    used_roots = set()

    while len(selected) < limit:
        added = False

        for family in FAMILY_ORDER:
            available = [
                item for item in buckets[family]
                if item["id"] not in used_ids
                and item.get("quality_root") not in used_roots
            ]

            if not available:
                continue

            item = available[0]
            selected.append(item)
            used_ids.add(item["id"])
            used_roots.add(item.get("quality_root"))

            added = True

            if len(selected) >= limit:
                break

        if not added:
            break

    if len(selected) < limit:
        for family in FAMILY_ORDER:
            for item in buckets[family]:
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
        description="Validate repository comprehension questions."
    )

    parser.add_argument("--graph", default=str(DEFAULT_GRAPH))
    parser.add_argument("--candidates", default=str(DEFAULT_CANDIDATES))
    parser.add_argument("--accepted-output", default=str(DEFAULT_ACCEPTED))
    parser.add_argument("--output", default=str(DEFAULT_SELECTED))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be positive.")

    graph = RepositoryGraph.from_file(args.graph)

    with Path(args.candidates).open(
        "r", encoding="utf-8-sig"
    ) as file:
        candidates = json.load(file)

    accepted, rejected = evaluate_candidates(candidates, graph)
    selected = select_quality_questions(accepted, args.limit)

    report = {
        "total_candidates": len(candidates),
        "accepted_candidates": len(accepted),
        "rejected_candidates": len(rejected),
        "selected_questions": len(selected),
        "family_counts": {
            family: sum(
                item["family"] == family
                for item in selected
            )
            for family in FAMILY_ORDER
        },
        "rejections": rejected,
    }

    save_json(accepted, args.accepted_output)
    save_json(selected, args.output)
    save_json(report, args.report)

    print("QUESTION QUALITY GATE COMPLETE")
    print(f"Candidates: {len(candidates)}")
    print(f"Accepted: {len(accepted)}")
    print(f"Rejected: {len(rejected)}")
    print(f"Selected: {len(selected)}")


if __name__ == "__main__":
    from extractor.graph_utils import RepositoryGraph
    main()


import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from extractor.graph_utils import RepositoryGraph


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
    "impact",
    "edge_traversal",
    "negative_space",
]


def build_label_index(graph):
    return {
        graph.get_node_label(node_id): node_id
        for node_id in graph.nodes
    }


def find_root_label(question, label_index):
    matches = [
        label
        for label in label_index
        if label and label in question
    ]

    if not matches:
        return None

    return max(matches, key=len)


def get_candidate_edges(candidate):
    evidence = candidate.get("evidence_subgraph", {})
    return evidence.get("edges", [])


def get_candidate_nodes(candidate):
    evidence = candidate.get("evidence_subgraph", {})
    return evidence.get("nodes", [])


def validate_candidate(candidate, graph, label_index):
    reasons = []

    family = candidate.get("family")
    question = candidate.get("question", "").strip()
    candidate_id = candidate.get("id", "UNKNOWN")

    if family not in VALID_FAMILIES:
        reasons.append("invalid_question_family")

    if not question:
        reasons.append("empty_question")

    expected_nodes = candidate.get("expected_nodes", [])
    expected_edges = candidate.get("expected_edges", [])

    evidence_nodes = get_candidate_nodes(candidate)
    evidence_edges = get_candidate_edges(candidate)

    if not evidence_nodes:
        reasons.append("missing_evidence_nodes")

    if sorted(set(evidence_nodes)) != sorted(set(expected_nodes)):
        reasons.append("evidence_node_mismatch")

    if sorted(set(evidence_edges)) != sorted(set(expected_edges)):
        reasons.append("evidence_edge_mismatch")

    for label in evidence_nodes:
        if label not in label_index:
            reasons.append(f"unknown_evidence_node:{label}")

    actual_call_edges = {
        (
            graph.get_node_label(edge["source"]),
            graph.get_node_label(edge["target"]),
        )
        for edge in graph.edges
        if edge["kind"].lower() in {"call", "calls"}
    }

    for edge_label in evidence_edges:
        parts = edge_label.split(" -> ", 1)

        if len(parts) != 2:
            reasons.append(f"malformed_evidence_edge:{edge_label}")
            continue

        source, target = parts

        if source not in label_index or target not in label_index:
            reasons.append(f"unknown_evidence_edge_endpoint:{edge_label}")
            continue

        if (source, target) not in actual_call_edges:
            reasons.append(f"edge_not_in_graph:{edge_label}")

    root_label = find_root_label(question, label_index)

    if root_label is None:
        reasons.append("root_node_not_identified")
        root_id = None
    else:
        root_id = label_index[root_label]

        if root_label not in evidence_nodes:
            reasons.append("root_missing_from_evidence")

    if family == "negative_space":
        if candidate.get("negative_space_expected") is not True:
            reasons.append("negative_space_flag_missing")

        if evidence_edges or expected_edges:
            reasons.append("negative_space_contains_edges")

        if root_id is not None:
            root_node = graph.get_node(root_id)

            if root_node["kind"] != "module":
                reasons.append("negative_space_root_not_module")

            if root_node["file_path"] == "__init__.py":
                reasons.append("trivial_root_module")

            if graph.has_call_or_import_relationship(root_id):
                reasons.append("negative_space_claim_contradicts_graph")

    else:
        if candidate.get("negative_space_expected") is True:
            reasons.append("incorrect_negative_space_flag")

        if not evidence_edges:
            reasons.append("insufficient_relationship_evidence")

        if len(evidence_nodes) < 2:
            reasons.append("insufficient_node_evidence")

    return {
        "candidate_id": candidate_id,
        "valid": not reasons,
        "rejection_reasons": reasons,
        "root_label": root_label,
    }


def score_candidate(candidate, validation):
    if not validation["valid"]:
        return 0

    nodes = get_candidate_nodes(candidate)
    edges = get_candidate_edges(candidate)
    question = candidate["question"].lower()
    family = candidate["family"]

    score = 50

    # Reward questions with more concrete evidence.
    score += min(len(edges) * 5, 20)
    score += min(max(len(nodes) - 1, 0) * 5, 15)

    # Reward deeper traversal questions.
    if "transitive" in question or "indirect" in question:
        score += 15

    # A negative-space question must test a real, meaningful module.
    if family == "negative_space":
        score += 5

    return min(score, 100)


def candidate_signature(candidate, validation):
    return (
        candidate.get("family"),
        validation.get("root_label"),
        candidate.get("direction"),
        tuple(sorted(get_candidate_edges(candidate))),
    )


def evaluate_candidates(candidates, graph):
    label_index = build_label_index(graph)

    accepted = []
    rejected = []
    seen_signatures = set()

    for candidate in candidates:
        validation = validate_candidate(
            candidate,
            graph,
            label_index,
        )

        if not validation["valid"]:
            rejected.append({
                "id": candidate.get("id", "UNKNOWN"),
                "question": candidate.get("question", ""),
                "reasons": validation["rejection_reasons"],
            })
            continue

        signature = candidate_signature(candidate, validation)

        if signature in seen_signatures:
            rejected.append({
                "id": candidate.get("id", "UNKNOWN"),
                "question": candidate.get("question", ""),
                "reasons": ["duplicate_question_evidence"],
            })
            continue

        seen_signatures.add(signature)

        scored = dict(candidate)
        scored["quality_score"] = score_candidate(
            candidate,
            validation,
        )
        scored["quality_root"] = validation["root_label"]

        accepted.append(scored)

    accepted.sort(
        key=lambda item: (
            -item["quality_score"],
            item["family"],
            item["region"],
            item["id"],
        )
    )

    return accepted, rejected


def select_quality_questions(accepted, limit=10):
    buckets = {
        family: [
            candidate
            for candidate in accepted
            if candidate["family"] == family
        ]
        for family in FAMILY_ORDER
    }

    selected = []
    region_counts = defaultdict(int)

    while len(selected) < limit:
        added = False

        for family in FAMILY_ORDER:
            remaining = [
                candidate
                for candidate in buckets[family]
                if candidate not in selected
            ]

            if not remaining:
                continue

            remaining.sort(
                key=lambda item: (
                    region_counts[item["region"]],
                    -item["quality_score"],
                    item["region"],
                    item["id"],
                )
            )

            chosen = remaining[0]
            selected.append(chosen)
            region_counts[chosen["region"]] += 1
            added = True

            if len(selected) >= limit:
                break

        if not added:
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
        description="Validate and rank repository comprehension questions."
    )

    parser.add_argument("--graph", default=str(DEFAULT_GRAPH))
    parser.add_argument("--candidates", default=str(DEFAULT_CANDIDATES))
    parser.add_argument("--accepted-output", default=str(DEFAULT_ACCEPTED))
    parser.add_argument("--output", default=str(DEFAULT_SELECTED))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be a positive integer.")

    graph = RepositoryGraph.from_file(args.graph)

    with Path(args.candidates).open(
        "r",
        encoding="utf-8-sig",
    ) as file:
        candidates = json.load(file)

    accepted, rejected = evaluate_candidates(candidates, graph)

    selected = select_quality_questions(
        accepted,
        limit=args.limit,
    )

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
        "selected_scores": [
            {
                "id": item["id"],
                "family": item["family"],
                "quality_score": item["quality_score"],
                "region": item["region"],
            }
            for item in selected
        ],
    }

    save_json(accepted, args.accepted_output)
    save_json(selected, args.output)
    save_json(report, args.report)

    print("QUESTION QUALITY GATE COMPLETE")
    print(f"Total candidates: {len(candidates)}")
    print(f"Accepted: {len(accepted)}")
    print(f"Rejected: {len(rejected)}")
    print(f"Selected: {len(selected)}")

    print("\nSELECTED FAMILY COUNTS:")
    for family, count in report["family_counts"].items():
        print(f"{family}: {count}")

    print("\nOUTPUT FILES:")
    print(args.accepted_output)
    print(args.output)
    print(args.report)


if __name__ == "__main__":
    main()

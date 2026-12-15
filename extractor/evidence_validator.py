
from collections import defaultdict


CALL_EDGE_KINDS = {"call", "calls"}


def node_label(node):
    return f"{node['file_path']}.{node['name']}"


def edge_label(source, target):
    return f"{source} -> {target}"


def validate_question_evidence(graph_data, question):
    """Validate question evidence against the actual repository graph."""

    issues = []

    nodes_by_label = defaultdict(list)
    nodes_by_id = {}

    for node in graph_data.get("nodes", []):
        label = node_label(node)
        nodes_by_label[label].append(node)
        nodes_by_id[node["id"]] = node

    valid_node_labels = set(nodes_by_label)

    function_labels = {
        node_label(node)
        for node in graph_data.get("nodes", [])
        if node.get("kind") == "function"
    }

    valid_call_edges = set()

    for edge in graph_data.get("edges", []):
        if edge.get("kind", "").lower() not in CALL_EDGE_KINDS:
            continue

        source_node = nodes_by_id.get(edge.get("source"))
        target_node = nodes_by_id.get(edge.get("target"))

        if source_node is None or target_node is None:
            continue

        if (
            source_node.get("kind") != "function"
            or target_node.get("kind") != "function"
        ):
            continue

        source = node_label(source_node)
        target = node_label(target_node)

        valid_call_edges.add(edge_label(source, target))

    expected_nodes = set(question.get("expected_nodes", []))
    expected_edges = set(question.get("expected_edges", []))

    evidence = question.get("evidence_subgraph", {})
    evidence_nodes = set(evidence.get("nodes", []))
    evidence_edges = set(evidence.get("edges", []))

    def validate_nodes(labels, section):
        for label in sorted(labels):
            if label not in valid_node_labels:
                issues.append(
                    f"{section}_unknown_node:{label}"
                )

    def validate_edges(edges, section, related_nodes):
        for label in sorted(edges):
            parts = label.split(" -> ")

            if len(parts) != 2:
                issues.append(
                    f"{section}_invalid_edge_format:{label}"
                )
                continue

            source, target = parts

            if source not in function_labels:
                issues.append(
                    f"{section}_unknown_function_source:{source}"
                )

            if target not in function_labels:
                issues.append(
                    f"{section}_unknown_function_target:{target}"
                )

            if source not in related_nodes:
                issues.append(
                    f"{section}_edge_source_missing_from_nodes:{label}"
                )

            if target not in related_nodes:
                issues.append(
                    f"{section}_edge_target_missing_from_nodes:{label}"
                )

            if label not in valid_call_edges:
                issues.append(
                    f"{section}_edge_not_in_graph:{label}"
                )

    validate_nodes(expected_nodes, "expected")
    validate_edges(expected_edges, "expected", expected_nodes)

    validate_nodes(evidence_nodes, "evidence")
    validate_edges(evidence_edges, "evidence", evidence_nodes)

    for label in sorted(evidence_nodes - expected_nodes):
        issues.append(
            f"evidence_node_not_expected:{label}"
        )

    for label in sorted(evidence_edges - expected_edges):
        issues.append(
            f"evidence_edge_not_expected:{label}"
        )

    return {
        "question_id": question.get("id"),
        "valid": not issues,
        "issues": issues,
    }


def validate_question_bank(graph_data, questions):
    """Validate every question and summarize evidence integrity."""

    results = [
        validate_question_evidence(graph_data, question)
        for question in questions
    ]

    invalid_questions = [
        result
        for result in results
        if not result["valid"]
    ]

    return {
        "total_questions": len(results),
        "valid_questions": len(results) - len(invalid_questions),
        "invalid_questions": len(invalid_questions),
        "all_valid": len(invalid_questions) == 0,
        "results": results,
    }

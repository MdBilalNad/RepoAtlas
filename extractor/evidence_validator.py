
def node_label(node):
    if node["kind"] == "module":
        return node["file_path"]
    return f"{node['file_path']}.{node['name']}"


def parse_edge(edge):
    """Parse a strictly formatted source -> target relationship."""
    if not isinstance(edge, str):
        return None

    if edge.count(" -> ") != 1:
        return None

    source, target = edge.split(" -> ", 1)

    if not source.strip() or not target.strip():
        return None

    return source.strip(), target.strip()


def validate_question_evidence(graph_data, question):
    issues = []

    nodes = graph_data.get("nodes", [])

    nodes_by_id = {
        node["id"]: node
        for node in nodes
    }

    nodes_by_label = {
        node_label(node): node
        for node in nodes
    }

    actual_edges = set()

    for edge in graph_data.get("edges", []):
        source = nodes_by_id.get(edge.get("source"))
        target = nodes_by_id.get(edge.get("target"))

        if source is None or target is None:
            continue

        actual_edges.add(
            f"{node_label(source)} -> {node_label(target)}"
        )

    expected_nodes = set(question.get("expected_nodes", []))
    expected_edges = set(question.get("expected_edges", []))

    evidence = question.get("evidence_subgraph", {})
    evidence_nodes = set(evidence.get("nodes", []))
    evidence_edges = set(evidence.get("edges", []))

    for label in sorted(expected_nodes):
        if label not in nodes_by_label:
            issues.append(f"expected_unknown_node:{label}")

    for label in sorted(evidence_nodes):
        if label not in nodes_by_label:
            issues.append(f"evidence_unknown_node:{label}")

    # Validate expected edge formats.
    valid_expected_edges = set()

    for edge in sorted(expected_edges):
        parsed = parse_edge(edge)

        if parsed is None:
            issues.append(f"invalid_edge_format:{edge}")
            continue

        valid_expected_edges.add(edge)

        if edge not in actual_edges:
            issues.append(f"expected_edge_not_in_graph:{edge}")

    # Validate evidence edge formats and endpoints.
    valid_evidence_edges = set()

    for edge in sorted(evidence_edges):
        parsed = parse_edge(edge)

        if parsed is None:
            issues.append(f"invalid_edge_format:{edge}")
            continue

        source, target = parsed
        valid_evidence_edges.add(edge)

        if source not in evidence_nodes:
            issues.append(
                f"edge_source_missing_from_nodes:{source}"
            )

        if target not in evidence_nodes:
            issues.append(
                f"edge_target_missing_from_nodes:{target}"
            )

        if edge not in actual_edges:
            issues.append(f"evidence_edge_not_in_graph:{edge}")

    for label in sorted(evidence_nodes - expected_nodes):
        issues.append(f"evidence_node_not_expected:{label}")

    for edge in sorted(valid_evidence_edges - valid_expected_edges):
        issues.append(f"evidence_edge_not_expected:{edge}")

    for label in sorted(expected_nodes - evidence_nodes):
        issues.append(f"expected_node_missing_from_evidence:{label}")

    for edge in sorted(valid_expected_edges - valid_evidence_edges):
        issues.append(f"expected_edge_missing_from_evidence:{edge}")

    root = question.get("root_label")

    if root and root not in expected_nodes:
        issues.append("root_missing_from_expected_nodes")

    return {
        "question_id": question.get("id"),
        "valid": not issues,
        "issues": issues,
    }


def validate_question_bank(graph_data, questions):
    results = [
        validate_question_evidence(graph_data, question)
        for question in questions
    ]

    invalid = [
        result for result in results
        if not result["valid"]
    ]

    return {
        "total_questions": len(results),
        "valid_questions": len(results) - len(invalid),
        "invalid_questions": len(invalid),
        "all_valid": not invalid,
        "results": results,
    }

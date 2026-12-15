
import copy
import hashlib
import json
from pathlib import Path


VALID_EDGE_KINDS = {
    "call", "calls", "import", "imports",
    "contains", "inheritance", "inherits",
}

VALID_CONFIDENCE_TIERS = {"A", "B", "C"}


def stable_id(value, prefix):
    serialized = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()[:16]

    return f"{prefix}_{digest}"


def save_json(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


class GraphCorrectionEngine:
    """Applies reversible developer corrections to a graph copy."""

    def __init__(self, original_graph):
        self.original_graph = copy.deepcopy(original_graph)
        self.corrected_graph = copy.deepcopy(original_graph)
        self.correction_history = []
        self._snapshots = []

        self._validate_graph(self.original_graph)

    @classmethod
    def from_file(cls, path):
        with Path(path).open("r", encoding="utf-8-sig") as file:
            return cls(json.load(file))

    @staticmethod
    def _validate_graph(graph):
        if not isinstance(graph, dict):
            raise ValueError("Graph must be a dictionary.")

        if not isinstance(graph.get("nodes"), list):
            raise ValueError("Graph must contain a nodes list.")

        if not isinstance(graph.get("edges"), list):
            raise ValueError("Graph must contain an edges list.")

        node_ids = [node.get("id") for node in graph["nodes"]]

        if None in node_ids or len(node_ids) != len(set(node_ids)):
            raise ValueError("Graph contains missing or duplicate node IDs.")

        known_ids = set(node_ids)
        edge_ids = set()

        for edge in graph["edges"]:
            if edge.get("source") not in known_ids:
                raise ValueError("Edge references an unknown source node.")

            if edge.get("target") not in known_ids:
                raise ValueError("Edge references an unknown target node.")

            edge_id = edge.get("id")

            if not edge_id or edge_id in edge_ids:
                raise ValueError("Graph contains missing or duplicate edge IDs.")

            edge_ids.add(edge_id)

    def _find_edge(self, correction):
        edge_id = correction.get("edge_id")

        if edge_id:
            matches = [
                edge for edge in self.corrected_graph["edges"]
                if edge["id"] == edge_id
            ]
        else:
            source = correction.get("source")
            target = correction.get("target")
            kind = correction.get("kind", "call").lower()

            matches = [
                edge for edge in self.corrected_graph["edges"]
                if edge["source"] == source
                and edge["target"] == target
                and edge["kind"].lower() == kind
            ]

        if not matches:
            raise ValueError("Relationship to remove was not found.")

        if len(matches) > 1:
            raise ValueError("Relationship is ambiguous. Supply edge_id.")

        return matches[0]

    def _add_edge(self, correction):
        source = correction.get("source")
        target = correction.get("target")
        kind = correction.get("kind", "call").lower()
        confidence = correction.get("confidence_tier", "B").upper()

        node_ids = {
            node["id"] for node in self.corrected_graph["nodes"]
        }

        if source not in node_ids or target not in node_ids:
            raise ValueError("Both edge endpoints must exist in the graph.")

        if source == target:
            raise ValueError("Self-referencing relationships are not supported.")

        if kind not in VALID_EDGE_KINDS:
            raise ValueError(f"Unsupported edge kind: {kind}")

        if confidence not in VALID_CONFIDENCE_TIERS:
            raise ValueError("Confidence tier must be A, B, or C.")

        duplicate = any(
            edge["source"] == source
            and edge["target"] == target
            and edge["kind"].lower() == kind
            for edge in self.corrected_graph["edges"]
        )

        if duplicate:
            raise ValueError("This relationship already exists.")

        edge_data = {
            "source": source,
            "target": target,
            "kind": kind,
        }

        edge = {
            "id": stable_id(edge_data, "manual"),
            **edge_data,
            "confidence_tier": confidence,
            "source_span": {
                "file_path": "<developer-correction>",
                "start_line": 0,
                "end_line": 0,
            },
            "correction_origin": "developer",
        }

        self.corrected_graph["edges"].append(edge)
        return edge

    def apply_correction(self, correction):
        if not isinstance(correction, dict):
            raise ValueError("Correction must be a dictionary.")

        action = correction.get("action")
        reason = correction.get("reason", "").strip()
        corrected_by = correction.get("corrected_by", "developer").strip()

        if action not in {"add_edge", "remove_edge"}:
            raise ValueError("Action must be add_edge or remove_edge.")

        if not reason:
            raise ValueError("A correction reason is required.")

        if not corrected_by:
            raise ValueError("corrected_by cannot be empty.")

        before = copy.deepcopy(self.corrected_graph)

        if action == "add_edge":
            changed_edge = self._add_edge(correction)
        else:
            changed_edge = copy.deepcopy(self._find_edge(correction))
            self.corrected_graph["edges"] = [
                edge for edge in self.corrected_graph["edges"]
                if edge["id"] != changed_edge["id"]
            ]

        self._snapshots.append(before)

        record_data = {
            "action": action,
            "edge": changed_edge,
            "reason": reason,
            "corrected_by": corrected_by,
            "sequence": len(self.correction_history) + 1,
        }

        record = {
            "correction_id": stable_id(record_data, "correction"),
            **record_data,
            "status": "active",
        }

        self.correction_history.append(record)
        return record

    def undo_last(self):
        active_records = [
            record for record in self.correction_history
            if record["status"] == "active"
        ]

        if not active_records:
            raise ValueError("There is no active correction to undo.")

        record = active_records[-1]
        index = self.correction_history.index(record)

        if index >= len(self._snapshots) or self._snapshots[index] is None:
            raise ValueError("Undo snapshot is unavailable.")

        self.corrected_graph = self._snapshots[index]
        self._snapshots[index] = None
        record["status"] = "reversed"

        return copy.deepcopy(record)

    def get_corrected_graph(self):
        return copy.deepcopy(self.corrected_graph)

    def get_history(self):
        return copy.deepcopy(self.correction_history)

    def save(self, graph_path, history_path):
        save_json(self.corrected_graph, graph_path)
        save_json(self.correction_history, history_path)

    def find_affected_questions(self, questions, correction):
        """Find questions whose evidence may be affected by a correction."""

        source = correction.get("source")
        target = correction.get("target")
        edge_id = correction.get("edge_id")

        if edge_id:
            edge = next(
                (
                    item for item in self.original_graph["edges"]
                    if item["id"] == edge_id
                ),
                None,
            )

            if edge is None:
                edge = next(
                    (
                        item for item in self.corrected_graph["edges"]
                        if item["id"] == edge_id
                    ),
                    None,
                )

            if edge:
                source = edge["source"]
                target = edge["target"]

        nodes = {
            node["id"]: node for node in self.original_graph["nodes"]
        }

        labels = {
            node_id: f"{node['file_path']}.{node['name']}"
            for node_id, node in nodes.items()
        }

        source_label = labels.get(source)
        target_label = labels.get(target)

        if not source_label or not target_label:
            return []

        changed_label = f"{source_label} -> {target_label}"
        changed_labels = {source_label, target_label}

        endpoint_files = {
            nodes[source]["file_path"],
            nodes[target]["file_path"],
        }

        affected = []

        for question in questions:
            expected_nodes = set(question.get("expected_nodes", []))
            expected_edges = set(question.get("expected_edges", []))

            evidence = question.get("evidence_subgraph", {})
            evidence_nodes = set(evidence.get("nodes", []))
            evidence_edges = set(evidence.get("edges", []))

            relevant_nodes = expected_nodes | evidence_nodes
            relevant_edges = expected_edges | evidence_edges

            is_affected = (
                changed_label in relevant_edges
                or bool(changed_labels & relevant_nodes)
            )

            if question.get("family") == "negative_space":
                root = question.get("quality_root", "")

                root_file = next(
                    (
                        file_path for file_path in endpoint_files
                        if root.startswith(file_path + ".")
                    ),
                    None,
                )

                if root_file:
                    is_affected = True

            if is_affected:
                affected.append({
                    "id": question.get("id"),
                    "reason": (
                        "changed_relationship_intersects_question_evidence"
                    ),
                })

        return affected


import json
from collections import defaultdict, deque
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GRAPH = ROOT / "output" / "graph.json"

CALL_EDGE_KINDS = {"call", "calls"}
IMPORT_EDGE_KINDS = {"import", "imports"}


class RepositoryGraph:
    def __init__(self, graph_data):
        self.graph_data = graph_data

        self.nodes = {
            node["id"]: node
            for node in graph_data.get("nodes", [])
        }

        self.edges = graph_data.get("edges", [])

        self.call_outgoing = defaultdict(list)
        self.call_incoming = defaultdict(list)
        self.import_outgoing = defaultdict(list)
        self.import_incoming = defaultdict(list)

        self._build_indexes()

    @classmethod
    def from_file(cls, path=DEFAULT_GRAPH):
        with Path(path).open("r", encoding="utf-8-sig") as file:
            return cls(json.load(file))

    def _build_indexes(self):
        for edge in self.edges:
            source = edge["source"]
            target = edge["target"]
            kind = edge["kind"].lower()

            if source not in self.nodes or target not in self.nodes:
                continue

            if kind in CALL_EDGE_KINDS:
                self.call_outgoing[source].append(edge)
                self.call_incoming[target].append(edge)

            elif kind in IMPORT_EDGE_KINDS:
                self.import_outgoing[source].append(edge)
                self.import_incoming[target].append(edge)

    def get_node(self, node_id):
        return self.nodes.get(node_id)

    def get_node_label(self, node_id):
        node = self.get_node(node_id)

        if node is None:
            return None

        return f"{node['file_path']}.{node['name']}"

    def get_function_nodes(self):
        return [
            node
            for node in self.nodes.values()
            if node["kind"] == "function"
        ]

    def get_module_nodes(self):
        return [
            node
            for node in self.nodes.values()
            if node["kind"] == "module"
        ]

    def find_nodes(self, name=None, file_path=None, kind=None):
        results = []

        for node in self.nodes.values():
            if name is not None and node["name"] != name:
                continue

            if file_path is not None and node["file_path"] != file_path:
                continue

            if kind is not None and node["kind"] != kind:
                continue

            results.append(node)

        return results

    def _traverse(self, start_id, adjacency, direction, max_depth=None):
        if start_id not in self.nodes:
            raise ValueError(f"Unknown node ID: {start_id}")

        visited = {start_id}
        queue = deque([(start_id, 0)])
        discovered_edges = []
        discovered_nodes = []

        while queue:
            current, depth = queue.popleft()

            if max_depth is not None and depth >= max_depth:
                continue

            for edge in adjacency.get(current, []):
                next_id = (
                    edge["target"]
                    if direction == "outgoing"
                    else edge["source"]
                )

                discovered_edges.append(edge)

                if next_id not in visited:
                    visited.add(next_id)
                    discovered_nodes.append(self.nodes[next_id])
                    queue.append((next_id, depth + 1))

        return {
            "nodes": discovered_nodes,
            "edges": discovered_edges,
        }

    def direct_callees(self, function_id):
        return self._traverse(
            function_id,
            self.call_outgoing,
            "outgoing",
            max_depth=1
        )

    def transitive_callees(self, function_id):
        return self._traverse(
            function_id,
            self.call_outgoing,
            "outgoing"
        )

    def direct_callers(self, function_id):
        return self._traverse(
            function_id,
            self.call_incoming,
            "incoming",
            max_depth=1
        )

    def transitive_callers(self, function_id):
        return self._traverse(
            function_id,
            self.call_incoming,
            "incoming"
        )

    def direct_imports(self, module_id):
        return self._traverse(
            module_id,
            self.import_outgoing,
            "outgoing",
            max_depth=1
        )

    def has_call_or_import_relationship(self, module_id):
        if module_id not in self.nodes:
            raise ValueError(f"Unknown node ID: {module_id}")

        module = self.nodes[module_id]

        if module["kind"] != "module":
            raise ValueError("Expected a module node.")

        module_function_ids = {
            node["id"]
            for node in self.nodes.values()
            if node["kind"] == "function"
            and node["file_path"] == module["file_path"]
        }

        relevant_ids = module_function_ids | {module_id}

        for edge in self.edges:
            if edge["kind"].lower() not in (
                CALL_EDGE_KINDS | IMPORT_EDGE_KINDS
            ):
                continue

            if (
                edge["source"] in relevant_ids
                or edge["target"] in relevant_ids
            ):
                return True

        return False

    def get_edge_labels(self, edges):
        results = []

        for edge in edges:
            results.append({
                "source": self.get_node_label(edge["source"]),
                "target": self.get_node_label(edge["target"]),
                "kind": edge["kind"],
                "edge_id": edge["id"],
            })

        return results

from dataclasses import dataclass, asdict


@dataclass
class GraphNode:
    id: str
    kind: str
    name: str
    file_path: str
    start_line: int
    end_line: int
    language: str
    visibility: str = "unknown"


@dataclass
class SourceSpan:
    file_path: str
    start_line: int
    end_line: int


@dataclass
class GraphEdge:
    id: str
    source: str
    target: str
    kind: str
    confidence_tier: str
    source_span: SourceSpan


@dataclass
class Graph:
    nodes: list
    edges: list
    repo_metadata: dict

    def to_dict(self):
        return {
            "nodes": [asdict(n) for n in self.nodes],
            "edges": [asdict(e) for e in self.edges],
            "repo_metadata": self.repo_metadata
        }

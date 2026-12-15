
import hashlib
from pathlib import Path

from extractor.models import (
    Graph,
    GraphEdge,
    GraphNode,
    SourceSpan,
)


class UniversalGraphBuilder:

    CONTAINER_KINDS = {
        "class",
        "interface",
        "struct",
        "trait",
        "impl",
        "enum",
        "function",
        "method",
    }

    def __init__(self):
        self.nodes = []
        self.edges = []
        self.module_nodes = {}
        self.symbols_by_file = {}
        self.global_symbols = {}
        self.module_lookup = {}
        self.modules = {}
        self.relative_paths = {}
        self._ambiguous_module_aliases = set()

    @staticmethod
    def make_id(value):
        return hashlib.sha1(
            value.encode("utf-8")
        ).hexdigest()[:16]

    @staticmethod
    def python_module_name(relative_path, repository_name):
        relative = Path(relative_path).with_suffix("")
        parts = list(relative.parts)

        if parts and parts[-1] == "__init__":
            parts.pop()

        return ".".join(parts) if parts else repository_name

    @staticmethod
    def generic_module_name(relative_path):
        return str(
            Path(relative_path).with_suffix("")
        ).replace("\\", "/")

    def _register_module_alias(self, name, absolute_path):
        if not name:
            return

        if name in self._ambiguous_module_aliases:
            return

        existing = self.module_lookup.get(name)

        if existing is None:
            self.module_lookup[name] = absolute_path
        elif existing != absolute_path:
            self.module_lookup.pop(name, None)
            self._ambiguous_module_aliases.add(name)

    def build_module(self, path, root, language):
        absolute_path = str(path.resolve())
        relative_path = str(path.relative_to(root))

        if language == "python":
            module_name = self.python_module_name(
                relative_path,
                root.name,
            )
        else:
            module_name = self.generic_module_name(
                relative_path
            )

        source = path.read_bytes()
        line_count = max(1, source.count(b"\n") + 1)

        node = GraphNode(
            id=self.make_id(f"{relative_path}|module"),
            kind="module",
            name=module_name,
            file_path=relative_path,
            start_line=1,
            end_line=line_count,
            language=language,
        )

        self.nodes.append(node)
        self.module_nodes[absolute_path] = node
        self.symbols_by_file[absolute_path] = {}
        self.modules[absolute_path] = module_name
        self.relative_paths[absolute_path] = relative_path

        if language == "python":
            self._register_module_alias(
                module_name,
                absolute_path,
            )

            # Also register the package-independent module name.
            if module_name.endswith(".__init__"):
                short_name = module_name.rsplit(".", 1)[0]
            else:
                short_name = module_name.rsplit(".", 1)[-1]

            self._register_module_alias(
                short_name,
                absolute_path,
            )

        return node

    def index_symbols(self, path, symbols):
        absolute_path = str(path.resolve())
        local_index = self.symbols_by_file[absolute_path]

        for symbol in symbols:
            self.nodes.append(symbol)

            local_index[symbol.name] = symbol
            local_index[symbol.name.split(".")[-1]] = symbol

            self.global_symbols.setdefault(
                symbol.name.split(".")[-1],
                [],
            ).append(symbol)

    def build_repository_index(self):
        return {
            "module_nodes": self.module_nodes,
            "symbols_by_file": self.symbols_by_file,
            "global_symbols": self.global_symbols,
            "module_lookup": self.module_lookup,
            "modules": self.modules,
            "relative_paths": self.relative_paths,
        }

    def add_containment_edges(self):
        for absolute_path, module in self.module_nodes.items():
            symbols = {
                symbol.id: symbol
                for symbol in self.symbols_by_file[
                    absolute_path
                ].values()
            }.values()

            symbols = list(symbols)

            containers = [
                symbol
                for symbol in symbols
                if symbol.kind in self.CONTAINER_KINDS
            ]

            for symbol in symbols:
                possible_parents = [
                    candidate
                    for candidate in containers
                    if candidate.id != symbol.id
                    and candidate.start_line <= symbol.start_line
                    and candidate.end_line >= symbol.end_line
                    and (
                        candidate.start_line < symbol.start_line
                        or candidate.end_line > symbol.end_line
                    )
                ]

                if possible_parents:
                    parent = min(
                        possible_parents,
                        key=lambda candidate: (
                            candidate.end_line
                            - candidate.start_line
                        ),
                    )
                else:
                    parent = module

                edge_id = self.make_id(
                    f"contains|{parent.id}|{symbol.id}"
                )

                self.edges.append(
                    GraphEdge(
                        id=edge_id,
                        source=parent.id,
                        target=symbol.id,
                        kind="contains",
                        confidence_tier="A",
                        source_span=SourceSpan(
                            file_path=symbol.file_path,
                            start_line=symbol.start_line,
                            end_line=symbol.end_line,
                        ),
                    )
                )

    def add_relationships(self, edges):
        self.edges.extend(edges)

    def finalize(self, repository_name, languages, metadata=None):
        unique_nodes = {
            node.id: node
            for node in self.nodes
        }

        unique_edges = {}

        for edge in self.edges:
            key = (
                edge.source,
                edge.target,
                edge.kind,
            )

            if key not in unique_edges:
                unique_edges[key] = edge

        repo_metadata = {
            "name": repository_name,
            "commit_sha": None,
            "languages": sorted(set(languages)),
        }

        if metadata:
            repo_metadata.update(metadata)

        return Graph(
            nodes=list(unique_nodes.values()),
            edges=list(unique_edges.values()),
            repo_metadata=repo_metadata,
        )

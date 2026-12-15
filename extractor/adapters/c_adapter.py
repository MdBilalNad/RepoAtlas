
import hashlib

import tree_sitter_c

from extractor.adapters.base import BaseLanguageAdapter
from extractor.models import GraphNode, GraphEdge, SourceSpan


class CAdapter(BaseLanguageAdapter):
    language_name = "c"
    file_extensions = (".c",)
    grammar_factory = staticmethod(tree_sitter_c.language)

    @staticmethod
    def make_id(value):
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    def extract_symbols(self, parsed_file):
        source = parsed_file["source"]
        relative = parsed_file["relative_path"]
        symbols = []

        for node in self.walk(parsed_file["root_node"]):
            if node.type != "function_definition":
                continue
            declarator = node.child_by_field_name("declarator")
            if not declarator:
                continue
            name_node = declarator
            while name_node and name_node.type not in {
                "identifier", "field_identifier"
            }:
                name_node = name_node.child_by_field_name("declarator")
            if not name_node:
                continue
            name = self.get_text(source, name_node)
            start, end = self.get_lines(node)
            symbols.append(GraphNode(
                id=self.make_id(f"{relative}|{name}|function"),
                kind="function",
                name=name,
                file_path=relative,
                start_line=start,
                end_line=end,
                language="c",
            ))

        return symbols

    def extract_relationships(self, parsed_file, symbols, repository_index):
        source = parsed_file["source"]
        root = parsed_file["root_node"]
        path = str(parsed_file["path"])
        local = repository_index["symbols_by_file"][path]
        edges = []

        def add(caller, target, node):
            if caller.id == target.id:
                return
            start, end = self.get_lines(node)
            edges.append(GraphEdge(
                id=self.make_id(
                    f"{caller.id}|{target.id}|call|{path}|{start}|{end}"
                ),
                source=caller.id,
                target=target.id,
                kind="call",
                confidence_tier="B",
                source_span=SourceSpan(
                    parsed_file["relative_path"], start, end
                ),
            ))

        for node in self.walk(root):
            if node.type != "call_expression":
                continue
            function = node.child_by_field_name("function")
            if not function:
                continue
            target = local.get(self.get_text(source, function).split(".")[-1])
            if not target:
                continue
            current = node.parent
            while current and current.type != "function_definition":
                current = current.parent
            if current:
                declarator = current.child_by_field_name("declarator")
                if declarator:
                    name_node = declarator
                    while name_node and name_node.type not in {
                        "identifier", "field_identifier"
                    }:
                        name_node = name_node.child_by_field_name("declarator")
                    caller = local.get(
                        self.get_text(source, name_node)
                    ) if name_node else None
                    if caller:
                        add(caller, target, node)

        return edges

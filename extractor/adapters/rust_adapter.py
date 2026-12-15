
import hashlib

import tree_sitter_rust

from extractor.adapters.base import BaseLanguageAdapter
from extractor.models import GraphNode, GraphEdge, SourceSpan


class RustAdapter(BaseLanguageAdapter):
    language_name = "rust"
    file_extensions = (".rs",)
    grammar_factory = staticmethod(tree_sitter_rust.language)

    @staticmethod
    def make_id(value):
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    def extract_symbols(self, parsed_file):
        source = parsed_file["source"]
        relative = parsed_file["relative_path"]
        symbols = []

        kinds = {
            "function_item": "function",
            "struct_item": "struct",
            "enum_item": "enum",
            "trait_item": "trait",
            "impl_item": "implementation",
        }

        for node in self.walk(parsed_file["root_node"]):
            kind = kinds.get(node.type)
            if not kind:
                continue
            name_node = node.child_by_field_name("name")
            if not name_node:
                continue
            name = self.get_text(source, name_node)
            start, end = self.get_lines(node)
            symbols.append(GraphNode(
                id=self.make_id(f"{relative}|{name}|{kind}"),
                kind=kind,
                name=name,
                file_path=relative,
                start_line=start,
                end_line=end,
                language="rust",
            ))

        return list({s.id: s for s in symbols}.values())

    def extract_relationships(self, parsed_file, symbols, repository_index):
        source = parsed_file["source"]
        root = parsed_file["root_node"]
        path = str(parsed_file["path"])
        local = repository_index["symbols_by_file"][path]
        edges = []

        for node in self.walk(root):
            if node.type != "call_expression":
                continue
            function = node.child_by_field_name("function")
            if not function:
                continue
            name = self.get_text(source, function).split("::")[-1].split(".")[-1]
            target = local.get(name)
            if not target:
                continue

            current = node.parent
            while current and current.type != "function_item":
                current = current.parent
            if not current:
                continue

            caller_node = current.child_by_field_name("name")
            caller = local.get(
                self.get_text(source, caller_node)
            ) if caller_node else None

            if not caller or caller.id == target.id:
                continue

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

        return edges

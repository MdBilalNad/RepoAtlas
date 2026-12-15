
import hashlib

import tree_sitter_cpp

from extractor.adapters.base import BaseLanguageAdapter
from extractor.models import GraphEdge, GraphNode, SourceSpan


class CppAdapter(BaseLanguageAdapter):
    language_name = "cpp"
    file_extensions = (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx")
    grammar_factory = staticmethod(tree_sitter_cpp.language)

    @staticmethod
    def make_id(value):
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    @staticmethod
    def get_declarator_name(source, node):
        declarator = node.child_by_field_name("declarator")

        while declarator and declarator.type not in {
            "identifier", "field_identifier"
        }:
            declarator = declarator.child_by_field_name("declarator")

        if declarator is None:
            return None

        return source[
            declarator.start_byte:declarator.end_byte
        ].decode("utf-8", errors="replace")

    def extract_symbols(self, parsed_file):
        source = parsed_file["source"]
        relative = parsed_file["relative_path"]
        symbols = []

        kinds = {
            "class_specifier": "class",
            "struct_specifier": "struct",
            "function_definition": "function",
        }

        for node in self.walk(parsed_file["root_node"]):
            kind = kinds.get(node.type)
            if not kind:
                continue

            name = self.get_declarator_name(source, node)

            if not name:
                continue

            start, end = self.get_lines(node)

            symbols.append(GraphNode(
                id=self.make_id(f"{relative}|{name}|{kind}"),
                kind=kind,
                name=name,
                file_path=relative,
                start_line=start,
                end_line=end,
                language="cpp",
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

            target = local.get(
                self.get_text(source, function).split(".")[-1]
            )

            if not target:
                continue

            current = node.parent
            while current and current.type != "function_definition":
                current = current.parent

            if not current:
                continue

            caller_name = self.get_declarator_name(source, current)
            caller = local.get(caller_name) if caller_name else None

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

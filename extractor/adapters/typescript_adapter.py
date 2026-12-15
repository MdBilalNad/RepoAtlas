
import hashlib

import tree_sitter_typescript

from extractor.adapters.base import BaseLanguageAdapter
from extractor.models import GraphNode, GraphEdge, SourceSpan


class TypeScriptAdapter(BaseLanguageAdapter):
    language_name = "typescript"
    file_extensions = (".ts", ".tsx")

    def __init__(self):
        self.languages = {
            ".ts": tree_sitter_typescript.language_typescript(),
            ".tsx": tree_sitter_typescript.language_tsx(),
        }
        from tree_sitter import Language, Parser
        self.parsers = {
            ext: Parser(Language(grammar))
            for ext, grammar in self.languages.items()
        }
        self.language = Language(self.languages[".ts"])
        self.parser = self.parsers[".ts"]

    def parse_file(self, file_path):
        from pathlib import Path
        path = Path(file_path)
        source = path.read_bytes()
        parser = self.parsers[path.suffix.lower()]
        tree = parser.parse(source)
        return {
            "path": path,
            "source": source,
            "tree": tree,
            "root_node": tree.root_node,
            "language": self.language_name,
            "has_errors": tree.root_node.has_error,
        }

    @staticmethod
    def make_id(value):
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    def extract_symbols(self, parsed_file):
        source = parsed_file["source"]
        relative = parsed_file["relative_path"]
        symbols = []

        kinds = {
            "function_declaration": "function",
            "class_declaration": "class",
            "interface_declaration": "interface",
            "type_alias_declaration": "type",
            "enum_declaration": "enum",
            "method_definition": "method",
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
                language=self.language_name,
            ))

        return list({s.id: s for s in symbols}.values())

    def extract_relationships(self, parsed_file, symbols, repository_index):
        source = parsed_file["source"]
        root = parsed_file["root_node"]
        path = str(parsed_file["path"])
        module = repository_index["module_nodes"][path]
        local = repository_index["symbols_by_file"][path]
        edges = []

        def add(source_id, target_id, kind, node, tier="B"):
            if source_id == target_id:
                return
            start, end = self.get_lines(node)
            edge_id = self.make_id(
                f"{source_id}|{target_id}|{kind}|{path}|{start}|{end}"
            )
            edges.append(GraphEdge(
                id=edge_id,
                source=source_id,
                target=target_id,
                kind=kind,
                confidence_tier=tier,
                source_span=SourceSpan(
                    parsed_file["relative_path"], start, end
                ),
            ))

        for node in self.walk(root):
            if node.type == "import_statement":
                for child in node.children:
                    if child.type == "string":
                        import_name = self.get_text(source, child).strip("'\"")
                        target_path = repository_index["module_lookup"].get(
                            import_name
                        )
                        if target_path:
                            add(
                                module.id,
                                repository_index["module_nodes"][target_path].id,
                                "import",
                                node,
                                "A",
                            )

            elif node.type == "call_expression":
                function = node.child_by_field_name("function")
                if not function:
                    continue
                name = self.get_text(source, function).split(".")[-1]
                target = local.get(name)
                if not target:
                    continue

                current = node.parent
                while current and current.type not in {
                    "function_declaration", "method_definition",
                    "arrow_function", "function",
                }:
                    current = current.parent

                if current:
                    caller_name = None
                    name_node = current.child_by_field_name("name")
                    if name_node:
                        caller_name = self.get_text(source, name_node)
                    if not caller_name and current.parent:
                        declarator = current.parent
                        variable = declarator.child_by_field_name("name")
                        if variable:
                            caller_name = self.get_text(source, variable)

                    caller = local.get(caller_name) if caller_name else None
                    if caller:
                        add(caller.id, target.id, "call", node)

        return list({e.id: e for e in edges}.values())

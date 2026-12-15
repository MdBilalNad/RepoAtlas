
import hashlib

import tree_sitter_java

from extractor.adapters.base import BaseLanguageAdapter
from extractor.models import GraphNode, GraphEdge, SourceSpan


class JavaAdapter(BaseLanguageAdapter):
    language_name = "java"
    file_extensions = (".java",)
    grammar_factory = staticmethod(tree_sitter_java.language)

    @staticmethod
    def make_id(value):
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    def extract_symbols(self, parsed_file):
        source = parsed_file["source"]
        relative = parsed_file["relative_path"]
        symbols = []

        kinds = {
            "class_declaration": "class",
            "interface_declaration": "interface",
            "enum_declaration": "enum",
            "method_declaration": "method",
            "constructor_declaration": "method",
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
            edges.append(GraphEdge(
                id=self.make_id(
                    f"{source_id}|{target_id}|{kind}|{path}|{start}|{end}"
                ),
                source=source_id,
                target=target_id,
                kind=kind,
                confidence_tier=tier,
                source_span=SourceSpan(
                    parsed_file["relative_path"], start, end
                ),
            ))

        for node in self.walk(root):
            if node.type == "import_declaration":
                name = self.get_text(source, node)
                target_path = repository_index["module_lookup"].get(
                    name.replace("import ", "").replace(";", "").strip()
                )
                if target_path:
                    add(
                        module.id,
                        repository_index["module_nodes"][target_path].id,
                        "import",
                        node,
                        "A",
                    )

            elif node.type == "method_invocation":
                name_node = node.child_by_field_name("name")
                if not name_node:
                    continue
                target = local.get(self.get_text(source, name_node))
                if not target:
                    continue

                current = node.parent
                while current and current.type != "method_declaration":
                    current = current.parent
                if current:
                    caller_node = current.child_by_field_name("name")
                    caller = local.get(
                        self.get_text(source, caller_node)
                    ) if caller_node else None
                    if caller:
                        add(caller.id, target.id, "call", node)

        return list({e.id: e for e in edges}.values())

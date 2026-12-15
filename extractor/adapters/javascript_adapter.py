
import hashlib

import tree_sitter_javascript

from extractor.adapters.base import BaseLanguageAdapter
from extractor.models import GraphNode, GraphEdge, SourceSpan


class JavaScriptAdapter(BaseLanguageAdapter):
    language_name = "javascript"
    file_extensions = (".js", ".jsx", ".mjs", ".cjs")
    grammar_factory = staticmethod(tree_sitter_javascript.language)

    @staticmethod
    def make_id(value):
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    def extract_symbols(self, parsed_file):
        source = parsed_file["source"]
        symbols = []
        relative = parsed_file["relative_path"]

        def add(node, name, kind):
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

        for node in self.walk(parsed_file["root_node"]):
            if node.type in {"function_declaration", "class_declaration"}:
                name_node = node.child_by_field_name("name")
                if name_node:
                    kind = "class" if node.type == "class_declaration" else "function"
                    add(node, self.get_text(source, name_node), kind)

            elif node.type in {"method_definition", "method_signature"}:
                name_node = node.child_by_field_name("name")
                if name_node:
                    add(node, self.get_text(source, name_node), "method")

            elif node.type == "variable_declarator":
                name_node = node.child_by_field_name("name")
                value_node = node.child_by_field_name("value")
                if name_node and value_node and value_node.type in {
                    "arrow_function", "function"
                }:
                    add(
                        node,
                        self.get_text(source, name_node),
                        "function",
                    )

        return list({s.id: s for s in symbols}.values())

    def extract_relationships(self, parsed_file, symbols, repository_index):
        source = parsed_file["source"]
        root = parsed_file["root_node"]
        path = str(parsed_file["path"])
        module = repository_index["module_nodes"][path]
        local = repository_index["symbols_by_file"][path]
        edges = []

        def add(source_id, target_id, kind, start, end, tier="B"):
            if source_id == target_id:
                return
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
                            target = repository_index["module_nodes"][target_path]
                            start, end = self.get_lines(node)
                            add(module.id, target.id, "import", start, end, "A")

            elif node.type == "call_expression":
                function = node.child_by_field_name("function")
                if function is None:
                    continue

                name = self.get_text(source, function).split(".")[-1]
                target = local.get(name)

                if target:
                    caller = node.parent
                    while caller and caller.type not in {
                        "function_declaration",
                        "method_definition",
                        "arrow_function",
                        "function",
                    }:
                        caller = caller.parent

                    if caller:
                        caller_name = None
                        name_node = caller.child_by_field_name("name")
                        if name_node:
                            caller_name = self.get_text(source, name_node)
                        if not caller_name:
                            declarator = caller.parent
                            if declarator and declarator.type == "variable_declarator":
                                variable = declarator.child_by_field_name("name")
                                if variable:
                                    caller_name = self.get_text(source, variable)

                        source_symbol = local.get(caller_name) if caller_name else None
                        if source_symbol:
                            start, end = self.get_lines(node)
                            add(source_symbol.id, target.id, "call", start, end)

        return list({e.id: e for e in edges}.values())

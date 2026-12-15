
import hashlib
import re

from extractor.adapters.base import BaseLanguageAdapter
from extractor.models import GraphNode, GraphEdge, SourceSpan
import tree_sitter_python


class PythonAdapter(BaseLanguageAdapter):

    language_name = "python"
    file_extensions = (".py",)
    grammar_factory = staticmethod(tree_sitter_python.language)

    @staticmethod
    def make_id(value):
        return hashlib.sha1(
            value.encode("utf-8")
        ).hexdigest()[:16]

    @staticmethod
    def visibility(name):
        if name.startswith("__") and not name.endswith("__"):
            return "private"
        if name.startswith("_"):
            return "protected"
        return "public"

    def extract_symbols(self, parsed_file):
        path = parsed_file["path"]
        source = parsed_file["source"]
        root = parsed_file["root_node"]
        symbols = []

        def visit(node, class_name=None):
            for child in node.children:

                if child.type == "class_definition":
                    name_node = child.child_by_field_name("name")

                    if name_node:
                        name = self.get_text(source, name_node)
                        start, end = self.get_lines(child)

                        symbols.append(
                            GraphNode(
                                id=self.make_id(
                                    f"{path}|{name}|class"
                                ),
                                kind="class",
                                name=name,
                                file_path=parsed_file["relative_path"],
                                start_line=start,
                                end_line=end,
                                language="python",
                                visibility=self.visibility(name),
                            )
                        )

                        visit(child, name)

                elif child.type == "function_definition":
                    name_node = child.child_by_field_name("name")

                    if name_node:
                        name = self.get_text(source, name_node)
                        kind = "method" if class_name else "function"
                        qualified = (
                            f"{class_name}.{name}"
                            if class_name else name
                        )

                        start, end = self.get_lines(child)

                        symbols.append(
                            GraphNode(
                                id=self.make_id(
                                    f"{path}|{qualified}|{kind}"
                                ),
                                kind=kind,
                                name=qualified,
                                file_path=parsed_file["relative_path"],
                                start_line=start,
                                end_line=end,
                                language="python",
                                visibility=self.visibility(name),
                            )
                        )

                        visit(child, class_name)

                else:
                    visit(child, class_name)

        visit(root)
        return symbols

    def extract_relationships(
        self,
        parsed_file,
        symbols,
        repository_index,
    ):
        path = str(parsed_file["path"])
        source = parsed_file["source"]
        root = parsed_file["root_node"]

        module_node = repository_index["module_nodes"][path]
        symbols_by_file = repository_index["symbols_by_file"]
        global_symbols = repository_index["global_symbols"]
        module_lookup = repository_index["module_lookup"]
        modules = repository_index["modules"]
        module_nodes = repository_index["module_nodes"]

        local_symbols = symbols_by_file[path]
        edges = []
        imports = {}

        def add_edge(source_id, target_id, kind, tier, start, end):
            if source_id == target_id:
                return

            edge_id = self.make_id(
                f"{source_id}|{target_id}|{kind}|"
                f"{path}|{start}|{end}"
            )

            edges.append(
                GraphEdge(
                    id=edge_id,
                    source=source_id,
                    target=target_id,
                    kind=kind,
                    confidence_tier=tier,
                    source_span=SourceSpan(
                        file_path=parsed_file["relative_path"],
                        start_line=start,
                        end_line=end,
                    ),
                )
            )

        # Module contains declarations.
        for symbol in symbols:
            add_edge(
                module_node.id,
                symbol.id,
                "contains",
                "A",
                symbol.start_line,
                symbol.end_line,
            )

        # Import relationships and aliases.
        text = source.decode("utf-8", errors="replace")

        for line_number, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()

            match = re.match(
                r"from\s+([\.\w]+)\s+import\s+(.+)",
                stripped,
            )

            if match:
                raw_module = match.group(1)
                imported_items = match.group(2)

                level = len(raw_module) - len(raw_module.lstrip("."))
                module_part = raw_module[level:]

                if level:
                    current_parts = modules[path].split(".")[:-1]
                    remove_count = max(0, level - 1)

                    if remove_count:
                        current_parts = current_parts[:-remove_count]

                    resolved_module = ".".join(
                        current_parts +
                        ([module_part] if module_part else [])
                    )
                else:
                    resolved_module = raw_module

                target_path = module_lookup.get(resolved_module)

                if target_path:
                    for item in imported_items.split(","):
                        item_match = re.match(
                            r"\s*(\w+)(?:\s+as\s+(\w+))?",
                            item,
                        )

                        if item_match:
                            imported_name = item_match.group(1)
                            alias = item_match.group(2) or imported_name

                            imports[alias] = (
                                target_path,
                                imported_name,
                            )

                    add_edge(
                        module_node.id,
                        module_nodes[target_path].id,
                        "import",
                        "A",
                        line_number,
                        line_number,
                    )

                continue

            match = re.match(
                r"import\s+([\w.]+)(?:\s+as\s+(\w+))?",
                stripped,
            )

            if match:
                imported_module = match.group(1)
                alias = match.group(2) or imported_module.split(".")[0]
                target_path = module_lookup.get(imported_module)

                if target_path:
                    imports[alias] = (target_path, None)

                    add_edge(
                        module_node.id,
                        module_nodes[target_path].id,
                        "import",
                        "A",
                        line_number,
                        line_number,
                    )

        # Inheritance relationships.
        for node in self.walk(root):
            if node.type != "class_definition":
                continue

            name_node = node.child_by_field_name("name")
            superclass_node = node.child_by_field_name("superclasses")

            if not name_node or not superclass_node:
                continue

            class_name = self.get_text(source, name_node)
            source_symbol = local_symbols.get(class_name)

            if not source_symbol:
                continue

            for base in superclass_node.named_children:
                base_name = self.get_text(source, base).split(".")[-1]
                target = local_symbols.get(base_name)
                tier = "B"

                if not target and base_name in imports:
                    target_path, imported_symbol = imports[base_name]

                    if imported_symbol:
                        target = symbols_by_file[target_path].get(
                            imported_symbol
                        )

                    if target:
                        tier = "A"

                if target:
                    start, end = self.get_lines(node)

                    add_edge(
                        source_symbol.id,
                        target.id,
                        "inherits",
                        tier,
                        start,
                        end,
                    )

        # Find the function enclosing a call.
        def enclosing_function(call_node):
            current = call_node.parent

            while current:
                if current.type == "function_definition":
                    name_node = current.child_by_field_name("name")

                    if name_node:
                        name = self.get_text(source, name_node)

                        for symbol in symbols:
                            if (
                                symbol.kind in {"function", "method"}
                                and symbol.name.split(".")[-1] == name
                                and symbol.start_line <= current.start_point.row + 1
                                and symbol.end_line >= current.end_point.row + 1
                            ):
                                return symbol

                current = current.parent

            return None

        # Function call relationships.
        for node in self.walk(root):
            if node.type != "call":
                continue

            function = node.child_by_field_name("function")

            if function is None:
                continue

            caller = enclosing_function(node)

            # Ignore module-level calls.
            if caller is None:
                continue

            raw_name = self.get_text(source, function)
            call_name = raw_name.split(".")[-1]

            target = local_symbols.get(call_name)
            tier = "B"

            # Imported function or module alias.
            if target is None and call_name in imports:
                target_path, imported_symbol = imports[call_name]

                if imported_symbol:
                    target = symbols_by_file[target_path].get(
                        imported_symbol
                    )
                else:
                    target = module_nodes[target_path]

                if target:
                    tier = "A"

            # Imported module attribute.
            if target is None and "." in raw_name:
                first_part = raw_name.split(".")[0]

                if first_part in imports:
                    target_path, _ = imports[first_part]
                    target = symbols_by_file[target_path].get(call_name)

                    if target:
                        tier = "A"

            # Unique global name match.
            if target is None:
                candidates = {
                    candidate.id: candidate
                    for candidate in global_symbols.get(call_name, [])
                }

                if len(candidates) == 1:
                    target = next(iter(candidates.values()))
                    tier = "C"

            if target and target.id != caller.id:
                start, end = self.get_lines(node)

                add_edge(
                    caller.id,
                    target.id,
                    "call",
                    tier,
                    start,
                    end,
                )

        return list({
            edge.id: edge for edge in edges
        }.values())

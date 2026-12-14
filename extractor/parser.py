import hashlib
import re
from pathlib import Path
from datetime import datetime, timezone

import tree_sitter_python
from tree_sitter import Language, Parser

from .models import Graph, GraphNode, GraphEdge, SourceSpan


class PythonGraphExtractor:

    def __init__(self):
        language = Language(tree_sitter_python.language())
        self.parser = Parser(language)

    def make_id(self, value):
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    def walk(self, node):
        yield node
        for child in node.children:
            yield from self.walk(child)

    def get_text(self, source, node):
        return source[node.start_byte:node.end_byte].decode("utf-8")

    def get_lines(self, node):
        return (
            node.start_point.row + 1,
            node.end_point.row + 1
        )

    def extract(self, repository):

        root = Path(repository).resolve()

        files = sorted(
            p for p in root.rglob("*.py")
            if not any(
                part in {".venv", "venv", "__pycache__", ".git"}
                for part in p.parts
            )
        )

        nodes = []
        edges = []
        modules = {}
        module_nodes = {}
        symbols = {}
        imports = {}
        parsed = {}

        # Resolve Python module names.
        for path in files:
            relative = path.relative_to(root).with_suffix("")
            parts = list(relative.parts)

            if parts[-1] == "__init__":
                parts.pop()

            modules[path] = ".".join(parts) if parts else root.name

        def add_edge(source, target, kind, tier, path, start, end):
            edge_id = self.make_id(
                f"{source}|{target}|{kind}|{path}|{start}|{end}"
            )

            edges.append(
                GraphEdge(
                    id=edge_id,
                    source=source,
                    target=target,
                    kind=kind,
                    confidence_tier=tier,
                    source_span=SourceSpan(
                        file_path=str(path.relative_to(root)),
                        start_line=start,
                        end_line=end
                    )
                )
            )

        # Parse files and create module nodes.
        for path in files:

            source = path.read_bytes()
            tree = self.parser.parse(source)
            parsed[path] = (source, tree.root_node)

            relative = str(path.relative_to(root))
            line_count = max(1, source.count(b"\n") + 1)

            module = GraphNode(
                id=self.make_id(f"{relative}|module"),
                kind="module",
                name=modules[path],
                file_path=relative,
                start_line=1,
                end_line=line_count,
                language="python"
            )

            nodes.append(module)
            module_nodes[path] = module
            symbols[path] = {}
            imports[path] = {}

        # Extract functions, classes and methods.
        for path, (source, tree) in parsed.items():

            def extract_symbols(node, class_name=None):

                for child in node.children:

                    if child.type == "class_definition":

                        name_node = child.child_by_field_name("name")

                        if name_node:
                            name = self.get_text(source, name_node)
                            start, end = self.get_lines(child)

                            symbol = GraphNode(
                                id=self.make_id(
                                    f"{path}|{name}|class"
                                ),
                                kind="class",
                                name=name,
                                file_path=str(path.relative_to(root)),
                                start_line=start,
                                end_line=end,
                                language="python",
                                visibility=self.visibility(name)
                            )

                            nodes.append(symbol)
                            symbols[path][name] = symbol

                            add_edge(
                                module_nodes[path].id,
                                symbol.id,
                                "contains", "A",
                                path, start, end
                            )

                            extract_symbols(child, name)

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

                            symbol = GraphNode(
                                id=self.make_id(
                                    f"{path}|{qualified}|{kind}"
                                ),
                                kind=kind,
                                name=qualified,
                                file_path=str(path.relative_to(root)),
                                start_line=start,
                                end_line=end,
                                language="python",
                                visibility=self.visibility(name)
                            )

                            nodes.append(symbol)
                            symbols[path][name] = symbol
                            symbols[path][qualified] = symbol

                            add_edge(
                                module_nodes[path].id,
                                symbol.id,
                                "contains", "A",
                                path, start, end
                            )

                            extract_symbols(child, class_name)

                    else:
                        extract_symbols(child, class_name)

            extract_symbols(tree)

        # Build module lookup.
        module_lookup = {
            name: path for path, name in modules.items()
        }

        # Extract imports.
        for path, (source, tree) in parsed.items():

            text = source.decode("utf-8", errors="replace")

            for line_number, line in enumerate(text.splitlines(), 1):

                stripped = line.strip()

                if not stripped.startswith(("import ", "from ")):
                    continue

                imported_module = None
                imported_symbol = None
                alias = None

                match = re.match(
                    r"from\s+([\.\w]+)\s+import\s+(.+)",
                    stripped
                )

                if match:
                    raw_module = match.group(1)
                    imported_items = match.group(2)

                    level = len(raw_module) - len(raw_module.lstrip("."))
                    module_part = raw_module[level:]

                    if level:
                        current_parts = modules[path].split(".")[:-1]
                        remove_count = max(0, level - 1)
                        current_parts = (
                            current_parts[:-remove_count]
                            if remove_count else current_parts
                        )
                        resolved = ".".join(
                            current_parts + ([module_part] if module_part else [])
                        )
                    else:
                        resolved = raw_module

                    imported_module = resolved

                    item = imported_items.split(",")[0].strip()
                    item_match = re.match(
                        r"(\w+)(?:\s+as\s+(\w+))?",
                        item
                    )

                    if item_match:
                        imported_symbol = item_match.group(1)
                        alias = item_match.group(2) or imported_symbol

                else:
                    match = re.match(
                        r"import\s+([\w.]+)(?:\s+as\s+(\w+))?",
                        stripped
                    )

                    if match:
                        imported_module = match.group(1)
                        alias = match.group(2) or imported_module.split(".")[0]

                if not imported_module:
                    continue

                target_path = module_lookup.get(imported_module)

                if target_path is None:
                    continue

                imports[path][alias] = (
                    target_path,
                    imported_symbol
                )

                add_edge(
                    module_nodes[path].id,
                    module_nodes[target_path].id,
                    "import", "A",
                    path, line_number, line_number
                )

        # Extract inheritance relationships.
        for path, (source, tree) in parsed.items():

            for node in self.walk(tree):

                if node.type != "class_definition":
                    continue

                name_node = node.child_by_field_name("name")
                superclass_node = node.child_by_field_name("superclasses")

                if not name_node or not superclass_node:
                    continue

                class_name = self.get_text(source, name_node)
                source_symbol = symbols[path].get(class_name)

                if not source_symbol:
                    continue

                for base in superclass_node.named_children:

                    base_name = self.get_text(source, base).split(".")[-1]
                    target = symbols[path].get(base_name)
                    tier = "B"

                    if not target and base_name in imports[path]:
                        target_path, imported_symbol = imports[path][base_name]
                        target = symbols[target_path].get(
                            imported_symbol or base_name
                        )
                        tier = "A"

                    if target:
                        start, end = self.get_lines(node)

                        add_edge(
                            source_symbol.id,
                            target.id,
                            "inherits", tier,
                            path, start, end
                        )

        # Build global symbol lookup for conservative fuzzy resolution.
        global_symbols = {}

        for file_symbols in symbols.values():
            for name, symbol in file_symbols.items():
                global_symbols.setdefault(
                    name.split(".")[-1], []
                ).append(symbol)

        # Extract calls.
        for path, (source, tree) in parsed.items():

            def enclosing_symbol(call_node):
                current = call_node.parent

                while current:
                    if current.type in {
                        "function_definition",
                        "class_definition"
                    }:
                        name_node = current.child_by_field_name("name")

                        if name_node:
                            name = self.get_text(source, name_node)
                            found = symbols[path].get(name)

                            if found:
                                return found

                    current = current.parent

                return module_nodes[path]

            for node in self.walk(tree):

                if node.type != "call":
                    continue

                function = node.child_by_field_name("function")

                if not function:
                    continue

                raw_name = self.get_text(source, function)
                call_name = raw_name.split(".")[-1]

                caller = enclosing_symbol(node)

                # Ignore calls made at module level.
                if caller.kind == "module":
                    continue
                target = symbols[path].get(call_name)
                tier = "B"

                # Explicit imported symbol or module.
                if not target and call_name in imports[path]:

                    target_path, imported_symbol = imports[path][call_name]

                    target = symbols[target_path].get(
                        imported_symbol or call_name
                    )

                    if target is None:
                        target = module_nodes[target_path]

                    tier = "A"

                # Imported module attribute, e.g. module.function().
                if not target and "." in raw_name:

                    first_part = raw_name.split(".")[0]

                    if first_part in imports[path]:

                        target_path, _ = imports[path][first_part]
                        target = symbols[target_path].get(call_name)

                        if target:
                            tier = "A"

                # Unique global name match.
                if not target:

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
                        "call", tier,
                        path, start, end
                    )

        # Deduplicate edges.
        unique_edges = {
            edge.id: edge for edge in edges
        }

        return Graph(
            nodes=nodes,
            edges=list(unique_edges.values()),
            repo_metadata={
                "name": root.name,
                "commit_sha": None,
                "languages": ["python"],
                "extracted_at": datetime.now(
                    timezone.utc
                ).isoformat()
            }
        )

    @staticmethod
    def visibility(name):

        if name.startswith("__") and not name.endswith("__"):
            return "private"

        if name.startswith("_"):
            return "protected"

        return "public"

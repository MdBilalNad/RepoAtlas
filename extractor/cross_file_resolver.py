
import hashlib
import re
from pathlib import PurePosixPath

from extractor.models import GraphEdge, SourceSpan


class CrossFileResolver:
    JS_TS = {"javascript", "typescript"}
    C_CPP = {"c", "cpp"}

    @staticmethod
    def _unique(symbols):
        return list({s.id: s for s in symbols}.values())

    @staticmethod
    def _caller(symbols, line):
        candidates = [
            s for s in symbols
            if s.kind in {"function", "method"}
            and s.start_line <= line <= s.end_line
        ]
        return min(
            candidates,
            key=lambda s: s.end_line - s.start_line,
            default=None,
        )

    @staticmethod
    def _edge_id(source, target, kind):
        value = f"{source.id}|{target.id}|{kind}"
        return hashlib.sha1(value.encode()).hexdigest()[:16]

    def _add(self, edges, source, target, kind, file_path, line, tier="B"):
        if source is None or target is None or source.id == target.id:
            return

        edges.append(GraphEdge(
            id=self._edge_id(source, target, kind),
            source=source.id,
            target=target.id,
            kind=kind,
            confidence_tier=tier,
            source_span=SourceSpan(file_path, line, line),
        ))

    @staticmethod
    def _text(parsed):
        return parsed["source"].decode("utf-8", errors="replace")

    @staticmethod
    def _module_candidates(specifier, relative):
        base = PurePosixPath(relative).parent / specifier
        path = str(base)
        candidates = [path]

        if not PurePosixPath(path).suffix:
            for extension in (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"):
                candidates.append(path + extension)
            for extension in (".js", ".ts"):
                candidates.append(path + "/index" + extension)

        return candidates

    def _js_ts(self, item, files, edges):
        adapter, parsed, symbols, module = item
        if adapter.language_name not in self.JS_TS:
            return

        relative = parsed["relative_path"]
        source = self._text(parsed)
        imported = {}

        pattern = re.compile(
            r"""import\s*\{\s*([^}]+)\s*\}\s*from\s*['"]([^'"]+)['"]"""
        )

        for match in pattern.finditer(source):
            names, specifier = match.groups()
            target_item = None

            for candidate in self._module_candidates(specifier, relative):
                candidate = candidate.replace("\\", "/")
                if candidate in files:
                    target_item = files[candidate]
                    break

            if target_item is None:
                continue

            target_adapter, _, target_symbols, target_module = target_item
            if target_adapter.language_name != adapter.language_name:
                continue

            line = source.count("\n", 0, match.start()) + 1
            self._add(edges, module, target_module, "import", relative, line, "A")

            targets = {
                s.name: s for s in target_symbols
                if s.kind in {"function", "method", "class"}
            }

            for entry in names.split(","):
                parts = re.split(r"\s+as\s+", entry.strip())
                original, alias = parts[0].strip(), parts[-1].strip()
                if original in targets:
                    imported[alias] = targets[original]

        for line_number, line in enumerate(source.splitlines(), 1):
            caller = self._caller(symbols, line_number)
            if caller is None:
                continue

            for alias, target in imported.items():
                if re.search(r"\b" + re.escape(alias) + r"\s*\(", line):
                    self._add(edges, caller, target, "call", relative, line_number, "A")

    def _java(self, item, all_items, edges):
        adapter, parsed, symbols, _ = item
        if adapter.language_name != "java":
            return

        classes = {}
        for other in all_items:
            if other[0].language_name != "java":
                continue
            for symbol in other[2]:
                if symbol.kind == "class":
                    classes.setdefault(symbol.name, []).append(other)

        relative = parsed["relative_path"]
        for line_number, line in enumerate(self._text(parsed).splitlines(), 1):
            caller = self._caller(symbols, line_number)
            if caller is None:
                continue

            for match in re.finditer(r"\b([A-Z]\w*)\s*\.\s*(\w+)\s*\(", line):
                class_name, method_name = match.groups()
                owners = classes.get(class_name, [])

                if len(owners) != 1:
                    continue

                targets = [
                    s for s in owners[0][2]
                    if s.kind == "method" and s.name == method_name
                ]
                if len(targets) == 1:
                    self._add(edges, caller, targets[0], "call", relative, line_number, "B")

    @staticmethod
    def _defined_functions(parsed):
        result = set()
        source = parsed["source"]

        def find_identifier(node):
            if node.type in {"identifier", "field_identifier"}:
                return source[node.start_byte:node.end_byte].decode(
                    "utf-8", errors="replace"
                )

            for child in node.children:
                found = find_identifier(child)
                if found:
                    return found

            return None

        def walk(node):
            if node.type == "function_definition":
                declarator = node.child_by_field_name("declarator")
                if declarator:
                    name = find_identifier(declarator)
                    if name:
                        result.add(name)

            for child in node.children:
                walk(child)

        walk(parsed["root_node"])
        return result

    def _c_cpp_go(self, item, all_items, edges):
        adapter, parsed, symbols, _ = item
        language = adapter.language_name

        if language not in self.C_CPP | {"go"}:
            return

        relative = parsed["relative_path"]
        directory = str(PurePosixPath(relative).parent)
        targets = {}

        for other in all_items:
            other_adapter, other_parsed, other_symbols, _ = other

            if other_adapter.language_name != language:
                continue
            if other_parsed["relative_path"] == relative:
                continue
            if str(PurePosixPath(other_parsed["relative_path"]).parent) != directory:
                continue

            definitions = (
                self._defined_functions(other_parsed)
                if language in self.C_CPP else None
            )

            for symbol in other_symbols:
                if symbol.kind != "function":
                    continue
                if definitions is not None and symbol.name not in definitions:
                    continue
                targets.setdefault(symbol.name, []).append(symbol)

        for line_number, line in enumerate(self._text(parsed).splitlines(), 1):
            caller = self._caller(symbols, line_number)
            if caller is None:
                continue

            for name, matches in targets.items():
                if len(matches) == 1 and re.search(
                    r"\b" + re.escape(name) + r"\s*\(", line
                ):
                    self._add(edges, caller, matches[0], "call", relative, line_number, "B")

    def _rust(self, item, files, edges):
        adapter, parsed, symbols, _ = item
        if adapter.language_name != "rust":
            return

        relative = parsed["relative_path"]
        directory = PurePosixPath(relative).parent

        for line_number, line in enumerate(self._text(parsed).splitlines(), 1):
            caller = self._caller(symbols, line_number)
            if caller is None:
                continue

            for match in re.finditer(r"\b([a-zA-Z_]\w*)::([a-zA-Z_]\w*)\s*\(", line):
                module_name, function_name = match.groups()
                paths = (
                    str(directory / f"{module_name}.rs"),
                    str(directory / module_name / "mod.rs"),
                )
                target_item = next(
                    (files[path] for path in paths if path in files),
                    None,
                )

                if target_item is None:
                    continue

                targets = [
                    s for s in target_item[2]
                    if s.kind == "function" and s.name == function_name
                ]
                if len(targets) == 1:
                    self._add(edges, caller, targets[0], "call", relative, line_number, "A")

    def resolve(self, parsed_files, repository_index):
        files = {}
        items = []

        for adapter, parsed in parsed_files:
            absolute = str(parsed["path"].resolve())
            symbols = self._unique(
                repository_index["symbols_by_file"].get(absolute, {}).values()
            )
            module = repository_index["module_nodes"].get(absolute)

            if module is None:
                continue

            item = (adapter, parsed, symbols, module)
            items.append(item)
            files[parsed["relative_path"].replace("\\", "/")] = item

        edges = []

        for item in items:
            self._js_ts(item, files, edges)
            self._java(item, items, edges)
            self._c_cpp_go(item, items, edges)
            self._rust(item, files, edges)

        unique = {}
        for edge in edges:
            unique[(edge.source, edge.target, edge.kind)] = edge

        return list(unique.values())

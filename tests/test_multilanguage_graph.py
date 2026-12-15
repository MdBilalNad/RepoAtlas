
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from extractor.graph_builder import UniversalGraphBuilder
from extractor.universal_parser import UniversalGraphExtractor


class TestMultilanguageGraph(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.graph = UniversalGraphExtractor().extract(
            "tests/fixtures/multilanguage"
        )

        cls.nodes = {
            node.id: node
            for node in cls.graph.nodes
        }

    def test_all_eight_languages_are_extracted(self):
        expected = {
            "python",
            "javascript",
            "typescript",
            "java",
            "c",
            "cpp",
            "go",
            "rust",
        }

        self.assertEqual(
            set(self.graph.repo_metadata["languages"]),
            expected,
        )

    def test_expected_node_count(self):
        self.assertEqual(len(self.graph.nodes), 27)

    def test_expected_edge_counts(self):
        counts = Counter(
            edge.kind for edge in self.graph.edges
        )

        self.assertEqual(counts["contains"], 18)
        self.assertEqual(counts["call"], 8)

    def test_every_symbol_has_one_containment_parent(self):
        parents = {}

        for edge in self.graph.edges:
            if edge.kind == "contains":
                parents.setdefault(
                    edge.target, []
                ).append(edge.source)

        symbols = [
            node for node in self.graph.nodes
            if node.kind != "module"
        ]

        for symbol in symbols:
            self.assertEqual(
                len(parents.get(symbol.id, [])),
                1,
                f"{symbol.language}:{symbol.name} "
                "must have exactly one containment parent",
            )

    def test_entry_calls_helper_in_every_language(self):
        call_languages = set()

        for edge in self.graph.edges:
            if edge.kind != "call":
                continue

            source = self.nodes[edge.source]
            target = self.nodes[edge.target]

            if source.name == "entry" and target.name == "helper":
                call_languages.add(source.language)

        expected = {
            "python",
            "javascript",
            "typescript",
            "java",
            "c",
            "cpp",
            "go",
            "rust",
        }

        self.assertEqual(call_languages, expected)

    def test_java_methods_are_contained_by_class(self):
        class_node = next(
            node for node in self.graph.nodes
            if node.language == "java"
            and node.kind == "class"
            and node.name == "Sample"
        )

        method_nodes = [
            node for node in self.graph.nodes
            if node.language == "java"
            and node.kind == "method"
        ]

        self.assertEqual(len(method_nodes), 2)

        for method in method_nodes:
            edge = next(
                edge for edge in self.graph.edges
                if edge.kind == "contains"
                and edge.target == method.id
            )

            self.assertEqual(edge.source, class_node.id)

    def test_no_invalid_edge_endpoints(self):
        node_ids = set(self.nodes)

        for edge in self.graph.edges:
            self.assertIn(edge.source, node_ids)
            self.assertIn(edge.target, node_ids)

    def test_no_duplicate_relationships(self):
        relationships = [
            (edge.source, edge.target, edge.kind)
            for edge in self.graph.edges
        ]

        self.assertEqual(
            len(relationships),
            len(set(relationships)),
        )

    def test_no_extraction_diagnostics(self):
        self.assertEqual(
            self.graph.repo_metadata["diagnostics"],
            [],
        )


class TestCrossFileRegression(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.graph = UniversalGraphExtractor().extract(
            "tests/fixtures/cross_file"
        )

        cls.nodes = {
            node.id: node
            for node in cls.graph.nodes
        }

    def test_python_short_module_alias_resolves(self):
        python_edges = [
            edge for edge in self.graph.edges
            if edge.kind == "import"
            and self.nodes[edge.source].language == "python"
        ]

        self.assertTrue(
            any(
                self.nodes[edge.target].name == "python.auth"
                for edge in python_edges
            ),
            "Python import from auth should resolve to python.auth",
        )

    def test_python_cross_file_call_resolves(self):
        calls = [
            edge for edge in self.graph.edges
            if edge.kind == "call"
            and self.nodes[edge.source].language == "python"
        ]

        self.assertTrue(
            any(
                self.nodes[edge.source].name == "checkout"
                and self.nodes[edge.target].name == "authenticate"
                and edge.confidence_tier == "A"
                for edge in calls
            ),
            "checkout should call imported authenticate with tier A",
        )

    def test_cpp_prototype_is_not_extracted_as_function(self):
        cpp_functions = [
            node for node in self.graph.nodes
            if node.language == "cpp"
            and node.kind == "function"
            and node.name == "authenticate"
        ]

        self.assertEqual(
            len(cpp_functions),
            1,
            "Only the actual C++ function definition should be extracted",
        )

        self.assertEqual(
            cpp_functions[0].file_path.replace("\\", "/"),
            "cpp/auth.cpp",
        )

    def test_cpp_cross_file_call_targets_definition(self):
        calls = [
            edge for edge in self.graph.edges
            if edge.kind == "call"
            and self.nodes[edge.source].language == "cpp"
        ]

        self.assertTrue(
            any(
                self.nodes[edge.source].name == "checkout"
                and self.nodes[edge.target].name == "authenticate"
                and self.nodes[edge.target].file_path.replace("\\", "/")
                == "cpp/auth.cpp"
                for edge in calls
            ),
            "C++ checkout should resolve to the actual auth.cpp definition",
        )


class TestPythonModuleAliasSafety(unittest.TestCase):

    def test_ambiguous_short_module_alias_is_not_registered(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            first = root / "package_a" / "auth.py"
            second = root / "package_b" / "auth.py"

            first.parent.mkdir(parents=True)
            second.parent.mkdir(parents=True)

            first.write_text("def authenticate(): pass\n")
            second.write_text("def authenticate(): pass\n")

            builder = UniversalGraphBuilder()

            builder.build_module(first, root, "python")
            builder.build_module(second, root, "python")

            index = builder.build_repository_index()

            self.assertNotIn(
                "auth",
                index["module_lookup"],
                "Ambiguous short module aliases must not resolve",
            )

            self.assertIn(
                "package_a.auth",
                index["module_lookup"],
            )

            self.assertIn(
                "package_b.auth",
                index["module_lookup"],
            )


if __name__ == "__main__":
    unittest.main()

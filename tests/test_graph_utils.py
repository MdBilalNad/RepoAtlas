
import unittest

from extractor.graph_utils import RepositoryGraph


class TestRepositoryGraph(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.graph = RepositoryGraph.from_file()

    def find_function(self, name, file_path):
        results = self.graph.find_nodes(
            name=name,
            file_path=file_path,
            kind="function"
        )

        self.assertEqual(len(results), 1)

        return results[0]["id"]

    def find_module(self, file_path):
        results = self.graph.find_nodes(
            file_path=file_path,
            kind="module"
        )

        self.assertEqual(len(results), 1)

        return results[0]["id"]

    def test_graph_loads(self):
        self.assertEqual(len(self.graph.nodes), 26)
        self.assertEqual(len(self.graph.edges), 38)

    def test_function_and_module_counts(self):
        self.assertEqual(len(self.graph.get_function_nodes()), 15)
        self.assertEqual(len(self.graph.get_module_nodes()), 11)

    def test_direct_callees(self):
        checkout_id = self.find_function("checkout", "main.py")

        result = self.graph.direct_callees(checkout_id)

        labels = {
            node["name"]
            for node in result["nodes"]
        }

        self.assertEqual(
            labels,
            {"authenticate", "create_order"}
        )

    def test_transitive_callees(self):
        checkout_id = self.find_function("checkout", "main.py")

        result = self.graph.transitive_callees(checkout_id)

        labels = {
            node["name"]
            for node in result["nodes"]
        }

        self.assertTrue({"authenticate", "create_order"}.issubset(labels))

    def test_direct_callers(self):
        reserve_id = self.find_function(
            "reserve_product",
            "products.py"
        )

        result = self.graph.direct_callers(reserve_id)

        labels = {
            node["name"]
            for node in result["nodes"]
        }

        self.assertEqual(labels, {"create_order"})

    def test_transitive_callers(self):
        reserve_id = self.find_function(
            "reserve_product",
            "products.py"
        )

        result = self.graph.transitive_callers(reserve_id)

        labels = {
            node["name"]
            for node in result["nodes"]
        }

        self.assertEqual(
            labels,
            {"create_order", "checkout", "main"}
        )

    def test_direct_imports(self):
        payments_id = self.find_module("payments.py")

        result = self.graph.direct_imports(payments_id)

        labels = {
            node["name"]
            for node in result["nodes"]
        }

        self.assertEqual(labels, {"config", "database"})

    def test_utils_has_no_relationship(self):
        utils_id = self.find_module("utils.py")

        self.assertFalse(
            self.graph.has_call_or_import_relationship(utils_id)
        )

    def test_unknown_node_raises_error(self):
        with self.assertRaises(ValueError):
            self.graph.direct_callees("unknown-node")

    def test_invalid_module_query_raises_error(self):
        checkout_id = self.find_function("checkout", "main.py")

        with self.assertRaises(ValueError):
            self.graph.has_call_or_import_relationship(checkout_id)


if __name__ == "__main__":
    unittest.main()

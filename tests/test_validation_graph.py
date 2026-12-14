import json
import unittest
from pathlib import Path


GRAPH_PATH = Path("output/graph.json")


EXPECTED_CALLS = {
    ("main.py.checkout", "authentication.py.authenticate"),
    ("main.py.checkout", "orders.py.create_order"),
    ("main.py.main", "main.py.checkout"),
    ("authentication.py.authenticate", "users.py.find_user"),
    ("users.py.create_user", "database.py.save_record"),
    ("products.py.reserve_product", "products.py.get_product"),
    ("products.py.reserve_product", "database.py.save_record"),
    ("payments.py.charge_customer", "database.py.save_record"),
    ("orders.py.create_order", "products.py.reserve_product"),
    ("orders.py.create_order", "payments.py.charge_customer"),
    ("orders.py.create_order", "notifications.py.send_order_confirmation"),
    ("database.py.save_record", "database.py.connect"),
}

EXPECTED_IMPORTS = {
    ("main.py", "authentication.py"),
    ("main.py", "orders.py"),
    ("authentication.py", "users.py"),
    ("users.py", "database.py"),
    ("products.py", "database.py"),
    ("payments.py", "config.py"),
    ("payments.py", "database.py"),
    ("orders.py", "payments.py"),
    ("orders.py", "products.py"),
    ("orders.py", "notifications.py"),
    ("database.py", "config.py"),
}


class TestValidationGraph(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with GRAPH_PATH.open(encoding="utf-8") as file:
            cls.graph = json.load(file)

        cls.nodes = {
            node["id"]: node for node in cls.graph["nodes"]
        }

    def label(self, node):
        if node["kind"] == "module":
            return node["file_path"]
        return f'{node["file_path"]}.{node["name"]}'

    def relationships(self, kind):
        return {
            (
                self.label(self.nodes[edge["source"]]),
                self.label(self.nodes[edge["target"]]),
            )
            for edge in self.graph["edges"]
            if edge["kind"] == kind
        }

    def test_expected_function_calls(self):
        self.assertEqual(
            self.relationships("call"),
            EXPECTED_CALLS
        )

    def test_expected_imports(self):
        self.assertEqual(
            self.relationships("import"),
            EXPECTED_IMPORTS
        )

    def test_no_inheritance_edges(self):
        self.assertEqual(
            sum(edge["kind"] == "inherits"
                for edge in self.graph["edges"]),
            0
        )

    def test_utils_isolated_from_workflow(self):
        utils_ids = {
            node["id"] for node in self.graph["nodes"]
            if node["file_path"] == "utils.py"
        }

        workflow_edges = [
            edge for edge in self.graph["edges"]
            if edge["kind"] in {"call", "import"}
        ]

        for edge in workflow_edges:
            self.assertNotIn(edge["source"], utils_ids)
            self.assertNotIn(edge["target"], utils_ids)

    def test_all_edges_reference_existing_nodes(self):
        for edge in self.graph["edges"]:
            self.assertIn(edge["source"], self.nodes)
            self.assertIn(edge["target"], self.nodes)

    def test_all_edges_have_valid_source_spans(self):
        for edge in self.graph["edges"]:
            span = edge["source_span"]
            self.assertGreaterEqual(span["start_line"], 1)
            self.assertGreaterEqual(
                span["end_line"], span["start_line"]
            )
            self.assertTrue(span["file_path"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

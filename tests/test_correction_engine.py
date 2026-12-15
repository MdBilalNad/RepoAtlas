
import unittest

from extractor.correction_engine import GraphCorrectionEngine


def sample_graph():
    return {
        "nodes": [
            {
                "id": "A",
                "kind": "function",
                "name": "alpha",
                "file_path": "alpha.py",
            },
            {
                "id": "B",
                "kind": "function",
                "name": "beta",
                "file_path": "beta.py",
            },
            {
                "id": "C",
                "kind": "module",
                "name": "gamma",
                "file_path": "gamma.py",
            },
        ],
        "edges": [
            {
                "id": "E1",
                "source": "A",
                "target": "B",
                "kind": "call",
                "confidence_tier": "A",
                "source_span": {
                    "file_path": "alpha.py",
                    "start_line": 1,
                    "end_line": 2,
                },
            }
        ],
        "repo_metadata": {},
    }


class TestGraphCorrectionEngine(unittest.TestCase):

    def setUp(self):
        self.engine = GraphCorrectionEngine(sample_graph())

    def test_initial_graph_is_preserved(self):
        self.assertEqual(len(self.engine.get_corrected_graph()["nodes"]), 3)
        self.assertEqual(len(self.engine.get_corrected_graph()["edges"]), 1)
        self.assertEqual(self.engine.get_history(), [])

    def test_remove_existing_edge(self):
        result = self.engine.apply_correction({
            "action": "remove_edge",
            "edge_id": "E1",
            "reason": "Incorrect relationship",
        })

        self.assertEqual(result["status"], "active")
        self.assertEqual(len(self.engine.get_corrected_graph()["edges"]), 0)

    def test_add_new_edge(self):
        result = self.engine.apply_correction({
            "action": "add_edge",
            "source": "B",
            "target": "A",
            "kind": "call",
            "reason": "Missing relationship",
        })

        self.assertEqual(result["status"], "active")
        self.assertEqual(len(self.engine.get_corrected_graph()["edges"]), 2)

    def test_duplicate_edge_is_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.apply_correction({
                "action": "add_edge",
                "source": "A",
                "target": "B",
                "kind": "call",
                "reason": "Duplicate relationship",
            })

    def test_invalid_source_node_is_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.apply_correction({
                "action": "add_edge",
                "source": "UNKNOWN",
                "target": "B",
                "kind": "call",
                "reason": "Invalid source",
            })

    def test_invalid_target_node_is_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.apply_correction({
                "action": "add_edge",
                "source": "A",
                "target": "UNKNOWN",
                "kind": "call",
                "reason": "Invalid target",
            })

    def test_reason_is_required(self):
        with self.assertRaises(ValueError):
            self.engine.apply_correction({
                "action": "remove_edge",
                "edge_id": "E1",
            })

    def test_unknown_action_is_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.apply_correction({
                "action": "unknown",
                "reason": "Invalid action",
            })

    def test_correction_history_is_recorded(self):
        self.engine.apply_correction({
            "action": "remove_edge",
            "edge_id": "E1",
            "reason": "Remove incorrect edge",
            "corrected_by": "Bilal",
        })

        history = self.engine.get_history()

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["reason"], "Remove incorrect edge")

    def test_undo_restores_previous_graph(self):
        self.engine.apply_correction({
            "action": "remove_edge",
            "edge_id": "E1",
            "reason": "Temporary removal",
        })

        self.assertEqual(len(self.engine.get_corrected_graph()["edges"]), 0)

        result = self.engine.undo_last()

        self.assertEqual(result["status"], "reversed")
        self.assertEqual(len(self.engine.get_corrected_graph()["edges"]), 1)

    def test_original_graph_is_not_mutated(self):
        original = sample_graph()
        engine = GraphCorrectionEngine(original)

        engine.apply_correction({
            "action": "remove_edge",
            "edge_id": "E1",
            "reason": "Test isolation",
        })

        self.assertEqual(len(original["edges"]), 1)
        self.assertEqual(len(engine.get_corrected_graph()["edges"]), 0)


if __name__ == "__main__":
    unittest.main()

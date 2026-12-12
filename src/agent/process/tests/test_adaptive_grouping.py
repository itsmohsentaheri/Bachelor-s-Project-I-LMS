"""Teaching-unit grouping checks (offline, embeddings injected)."""
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages.stage_02_adaptive_teaching import config as adaptive_config, grouping


def atom(node_id, title, objective=None):
    return {"node_id": node_id, "title": title,
            "learning_objective": objective or f"Understand {title}"}


def metrics_for(scores, importance=None):
    importance = importance or {node_id: 0.5 for node_id in scores}
    return {node_id: {"priority_score": score, "importance": importance[node_id],
                      "complexity": 0.5, "learner_gap": 0.5, "learning_value": 0.5}
            for node_id, score in scores.items()}


def vectors(mapping):
    return {node_id: vector for node_id, vector in mapping.items()}


class GroupingTest(unittest.TestCase):
    def test_related_atoms_are_grouped(self):
        atoms = [atom("a1", "Probability"), atom("a2", "Likelihood")]
        metrics = metrics_for({"a1": 0.5, "a2": 0.52})
        units, report = grouping.group_atoms(
            atoms, metrics, [], embeddings=vectors({"a1": [1, 0], "a2": [1, 0]}))
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0]["atom_ids"], ["a1", "a2"])
        self.assertEqual(report["strategy"], "similarity")

    def test_unrelated_atoms_stay_separate(self):
        atoms = [atom("a1", "Probability"), atom("a2", "Sorting")]
        metrics = metrics_for({"a1": 0.5, "a2": 0.5})
        units, _ = grouping.group_atoms(
            atoms, metrics, [], embeddings=vectors({"a1": [1, 0], "a2": [0, 1]}))
        self.assertEqual(len(units), 2)

    def test_large_priority_difference_blocks_grouping(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = metrics_for({"a1": 0.9, "a2": 0.2})
        units, _ = grouping.group_atoms(
            atoms, metrics, [], embeddings=vectors({"a1": [1, 0], "a2": [1, 0]}))
        self.assertEqual(len(units), 2)

    def test_max_atoms_per_unit_is_enforced(self):
        atoms = [atom(f"a{i}", f"Concept {i}") for i in range(1, 5)]
        metrics = metrics_for({f"a{i}": 0.5 for i in range(1, 5)})
        emb = vectors({f"a{i}": [1, 0] for i in range(1, 5)})
        units, _ = grouping.group_atoms(atoms, metrics, [], embeddings=emb)
        self.assertTrue(all(len(unit["atom_ids"]) <= 3 for unit in units))
        self.assertEqual(sum(len(unit["atom_ids"]) for unit in units), 4)

    def test_max_duration_blocks_grouping(self):
        cfg = adaptive_config.load_config({"grouping": {"max_duration_minutes": 10}})
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = metrics_for({"a1": 0.9, "a2": 0.9})
        units, _ = grouping.group_atoms(
            atoms, metrics, [], config=cfg, embeddings=vectors({"a1": [1, 0], "a2": [1, 0]}))
        self.assertEqual(len(units), 2)

    def test_no_atom_lost_or_duplicated(self):
        atoms = [atom("a1", "One"), atom("a2", "Two"), atom("a3", "Three")]
        metrics = metrics_for({"a1": 0.5, "a2": 0.5, "a3": 0.5})
        units, _ = grouping.group_atoms(
            atoms, metrics, [], embeddings=vectors({"a1": [1, 0], "a2": [1, 0], "a3": [0, 1]}))
        covered = [node_id for unit in units for node_id in unit["atom_ids"]]
        self.assertEqual(sorted(covered), ["a1", "a2", "a3"])
        self.assertEqual(len(covered), len(set(covered)))

    def test_prerequisite_order_is_preserved(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = metrics_for({"a1": 0.5, "a2": 0.5})
        edges = [{"prerequisite": "One", "topic": "Two"}]
        proposal = [{"atom_ids": ["a2", "a1"], "rationale": "together"}]
        units, _ = grouping.group_atoms(atoms, metrics, edges, proposal=proposal)
        order = [node_id for unit in units for node_id in unit["atom_ids"]]
        self.assertLess(order.index("a1"), order.index("a2"))

    def test_cycle_is_safe(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = metrics_for({"a1": 0.5, "a2": 0.5})
        edges = [{"prerequisite": "One", "topic": "Two"}, {"prerequisite": "Two", "topic": "One"}]
        units, report = grouping.group_atoms(atoms, metrics, edges)
        self.assertEqual(report["order_mode"], "toc_fallback")
        self.assertEqual(len(units), 2)

    def test_valid_proposal_works_without_embeddings(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = metrics_for({"a1": 0.5, "a2": 0.5})
        proposal = [{"atom_ids": ["a1", "a2"], "title": "Pair", "rationale": "same idea"}]
        units, report = grouping.group_atoms(atoms, metrics, [], proposal=proposal)
        self.assertEqual(len(units), 1)
        self.assertEqual(units[0]["atom_ids"], ["a1", "a2"])
        self.assertEqual(report["strategy"], "llm_groups")

    def test_no_embeddings_and_no_proposal_is_all_separate(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = metrics_for({"a1": 0.5, "a2": 0.5})
        units, report = grouping.group_atoms(atoms, metrics, [])
        self.assertEqual(len(units), 2)
        self.assertEqual(report["strategy"], "separate")

    def test_invalid_proposal_is_rejected(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = metrics_for({"a1": 0.9, "a2": 0.2})
        proposal = [{"atom_ids": ["a1", "missing", "a2"], "rationale": "bad"}]
        units, report = grouping.group_atoms(atoms, metrics, [], proposal=proposal)
        self.assertEqual(len(units), 2)
        self.assertEqual(report["strategy"], "separate")

    def test_unit_score_uses_max_and_weighted_mean(self):
        score = grouping.unit_score([0.2, 0.8], [1.0, 1.0])
        self.assertAlmostEqual(score, 0.6 * 0.8 + 0.4 * 0.5)

    def test_estimate_minutes_grows_with_atoms(self):
        one = grouping.estimate_minutes("standard", 1)
        two = grouping.estimate_minutes("standard", 2)
        self.assertGreater(two, one)


if __name__ == "__main__":
    unittest.main()

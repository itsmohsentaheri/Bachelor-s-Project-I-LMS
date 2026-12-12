"""Scoring, depth, PageRank, and configuration checks (offline)."""
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages.stage_02_adaptive_teaching import chapter_analyzer, config as adaptive_config


def atom(node_id, title, difficulty=3, minutes=5, objective=None):
    return {"node_id": node_id, "title": title,
            "learning_objective": objective or f"Understand {title}",
            "difficulty_weight": difficulty, "estimated_time_min": minutes}


class ScoringTest(unittest.TestCase):
    def test_atom_score_matches_formula(self):
        metrics = {"importance": 0.8, "complexity": 0.4, "prerequisite_centrality": 0.6,
                   "learner_gap": 0.2, "learning_value": 1.0}
        expected = 0.25 * 0.8 + 0.20 * 0.4 + 0.20 * 0.6 + 0.20 * 0.2 + 0.15 * 1.0
        self.assertAlmostEqual(chapter_analyzer.atom_score(metrics), expected)

    def test_atom_score_all_zero_and_all_one(self):
        zero = {key: 0.0 for key in adaptive_config.WEIGHT_KEYS}
        one = {key: 1.0 for key in adaptive_config.WEIGHT_KEYS}
        self.assertAlmostEqual(chapter_analyzer.atom_score(zero), 0.0)
        self.assertAlmostEqual(chapter_analyzer.atom_score(one), 1.0)

    def test_custom_weights_change_the_score(self):
        cfg = adaptive_config.load_config({"weights": {
            "importance": 1.0, "complexity": 0.0, "prerequisite_centrality": 0.0,
            "learner_gap": 0.0, "learning_value": 0.0}})
        metrics = {"importance": 0.42, "complexity": 1.0, "prerequisite_centrality": 1.0,
                   "learner_gap": 1.0, "learning_value": 1.0}
        self.assertAlmostEqual(chapter_analyzer.atom_score(metrics, cfg), 0.42)

    def test_missing_evidence_is_neutral_gap(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = chapter_analyzer.atom_metrics(atoms, [])
        for node_id in ("a1", "a2"):
            self.assertAlmostEqual(metrics[node_id]["learner_gap"], 0.5)
            self.assertEqual(metrics[node_id]["sources"]["learner_gap"], "neutral")

    def test_complexity_fallback_matches_spec(self):
        atoms = [atom("a1", "One", difficulty=5, minutes=10)]
        metrics = chapter_analyzer.atom_metrics(atoms, [])
        self.assertAlmostEqual(metrics["a1"]["complexity"], 0.65 * 1.0 + 0.35 * 1.0)

    def test_importance_fallback_matches_spec(self):
        atoms = [atom("a1", "One", difficulty=5), atom("a2", "Two", difficulty=5)]
        metrics = chapter_analyzer.atom_metrics(atoms, [])
        self.assertAlmostEqual(metrics["a1"]["importance"], 0.5 * 0.5 + 0.3 * 1.0 + 0.2 * 1.0)
        self.assertAlmostEqual(metrics["a2"]["importance"], 0.5 * 0.5 + 0.3 * 1.0 + 0.2 * 0.0)

    def test_observed_score_drives_gap(self):
        atoms = [atom("a1", "One")]
        metrics = chapter_analyzer.atom_metrics(atoms, [], learner_evidence={"a1": {"score": 80}})
        self.assertAlmostEqual(metrics["a1"]["learner_gap"], 0.2)
        self.assertEqual(metrics["a1"]["sources"]["learner_gap"], "observed")

    def test_prior_knowledge_profile_is_used_without_evidence(self):
        atoms = [atom("a1", "One")]
        metrics = chapter_analyzer.atom_metrics(atoms, [], learner_profile={"prior_knowledge": "advanced"})
        self.assertAlmostEqual(metrics["a1"]["learner_gap"], 0.25)
        self.assertEqual(metrics["a1"]["sources"]["learner_gap"], "profile_prior")

    def test_out_of_range_metrics_are_clamped(self):
        atoms = [atom("a1", "One")]
        metrics = chapter_analyzer.atom_metrics(
            atoms, [], llm_estimates={"a1": {"importance": 9.9, "complexity": 5.0,
                                             "learning_value": 0.0}})
        self.assertAlmostEqual(metrics["a1"]["importance"], 0.99)
        self.assertAlmostEqual(metrics["a1"]["complexity"], 0.5)
        self.assertAlmostEqual(metrics["a1"]["learning_value"], 0.0)
        self.assertEqual(metrics["a1"]["sources"]["importance"], "llm")

    def test_non_numeric_llm_estimate_is_rejected(self):
        atoms = [atom("a1", "One")]
        metrics = chapter_analyzer.atom_metrics(
            atoms, [], llm_estimates={"a1": {"importance": "high", "complexity": float("nan")}})
        self.assertEqual(metrics["a1"]["sources"]["importance"], "heuristic")
        self.assertEqual(metrics["a1"]["sources"]["complexity"], "heuristic")

    def test_normalize_all_equal_is_half(self):
        self.assertEqual(chapter_analyzer.normalize({"a": 3, "b": 3}), {"a": 0.5, "b": 0.5})

    def test_chapter_priority_is_weighted_mean_and_max(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        metrics = chapter_analyzer.atom_metrics(atoms, [])
        chapter = chapter_analyzer.chapter_metrics(atoms, metrics)
        scores = [metrics["a1"]["priority_score"], metrics["a2"]["priority_score"]]
        expected = 0.7 * (sum(scores) / 2) + 0.3 * max(scores)
        self.assertAlmostEqual(chapter["chapter_priority"], round(expected, 4))
        self.assertEqual(chapter["atoms_count"], 2)

    def test_chapter_aggregates(self):
        atoms = [atom("a1", "One", difficulty=5, minutes=10),
                 atom("a2", "Two", difficulty=1, minutes=2)]
        metrics = chapter_analyzer.atom_metrics(atoms, [])
        chapter = chapter_analyzer.chapter_metrics(atoms, metrics, unit_minutes=12)
        self.assertEqual(chapter["total_estimated_minutes"], 12)
        self.assertGreater(chapter["mean_complexity"], 0)
        self.assertGreaterEqual(chapter["highly_important_count"], 0)

    def test_depth_boundaries(self):
        self.assertEqual(adaptive_config.depth_for(0.20), "brief")
        self.assertEqual(adaptive_config.depth_for(0.35), "standard")
        self.assertEqual(adaptive_config.depth_for(0.50), "standard")
        self.assertEqual(adaptive_config.depth_for(0.65), "deep")
        self.assertEqual(adaptive_config.depth_for(0.90), "deep")

    def test_lesson_spec_differs_by_depth(self):
        brief = adaptive_config.lesson_spec("brief")
        deep = adaptive_config.lesson_spec("deep")
        self.assertNotEqual(brief, deep)
        self.assertGreater(len(deep), len(brief))

    def test_bad_weights_are_rejected(self):
        with self.assertRaises(ValueError):
            adaptive_config.load_config({"weights": {
                "importance": 0.5, "complexity": 0.5, "prerequisite_centrality": 0.5,
                "learner_gap": 0.0, "learning_value": 0.0}})

    def test_bad_thresholds_are_rejected(self):
        with self.assertRaises(ValueError):
            adaptive_config.load_config({"depth_thresholds": {"brief": 0.8, "standard": 0.4}})

    def test_bad_grouping_limits_are_rejected(self):
        with self.assertRaises(ValueError):
            adaptive_config.load_config({"grouping": {"max_atoms_per_unit": 0}})
        with self.assertRaises(ValueError):
            adaptive_config.load_config({"grouping": {"max_duration_minutes": 2}})
        with self.assertRaises(ValueError):
            adaptive_config.load_config({"grouping": {"similarity_threshold": 1.5}})

    def test_env_disables_adaptive_teaching(self):
        for value in ("0", "false", "off", "no"):
            self.assertFalse(adaptive_config.load_config(env={"ADAPTIVE_TEACHING_ENABLED": value})["enabled"])
        self.assertTrue(adaptive_config.load_config(env={})["enabled"])

    def test_pagerank_chain(self):
        rank = chapter_analyzer.page_rank([("a", "b"), ("b", "c")], ["a", "b", "c"])
        self.assertGreater(rank["a"], rank["b"])
        self.assertGreater(rank["b"], rank["c"])

    def test_pagerank_cycle_converges(self):
        rank = chapter_analyzer.page_rank([("a", "b"), ("b", "a")], ["a", "b"])
        self.assertAlmostEqual(rank["a"], rank["b"], places=6)

    def test_pagerank_disconnected_nodes_share_rank(self):
        rank = chapter_analyzer.page_rank([], ["a", "b"])
        self.assertAlmostEqual(rank["a"], rank["b"])


if __name__ == "__main__":
    unittest.main()

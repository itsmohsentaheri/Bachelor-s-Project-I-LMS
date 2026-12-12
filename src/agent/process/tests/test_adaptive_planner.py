"""Teaching-plan construction, validation, and reuse checks (offline)."""
import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages.stage_02_adaptive_teaching import (
    chapter_analyzer, config as adaptive_config, grouping, planner)


def atom(node_id, title, objective=None, difficulty=3, minutes=5):
    return {"node_id": node_id, "title": title,
            "learning_objective": objective or f"Understand {title}",
            "difficulty_weight": difficulty, "estimated_time_min": minutes}


CHAPTER = {"title": "Chapter 1", "index": 0}


class PlannerTest(unittest.TestCase):
    def test_plan_is_json_serializable(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [], graph_version=3)
        json.dumps(plan)
        self.assertEqual(plan["graph_version"], 3)
        self.assertEqual(plan["chapter_title"], "Chapter 1")

    def test_every_atom_appears_once(self):
        atoms = [atom("a1", "One"), atom("a2", "Two"), atom("a3", "Three")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        covered = [node_id for unit in plan["units"] for node_id in unit["atom_ids"]]
        self.assertEqual(sorted(covered), ["a1", "a2", "a3"])
        self.assertEqual(len(covered), len(set(covered)))

    def test_unit_score_matches_max_and_weighted_mean(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        metrics = chapter_analyzer.atom_metrics(atoms, [])
        for unit in plan["units"]:
            scores = [metrics[node_id]["priority_score"] for node_id in unit["atom_ids"]]
            importances = [metrics[node_id]["importance"] for node_id in unit["atom_ids"]]
            self.assertAlmostEqual(unit["priority_score"], round(grouping.unit_score(scores, importances), 4))

    def test_depth_follows_unit_score(self):
        atoms = [atom("a1", "One")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        unit = plan["units"][0]
        self.assertEqual(unit["teaching_depth"], adaptive_config.depth_for(unit["priority_score"]))
        self.assertEqual(unit["content_structure"], adaptive_config.lesson_spec(unit["teaching_depth"]))

    def test_total_minutes_is_sum_of_units(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        self.assertEqual(plan["total_estimated_minutes"],
                         sum(unit["estimated_minutes"] for unit in plan["units"]))

    def test_onboarding_goals_raise_learning_value(self):
        atoms = [atom("a1", "Probability")]
        plain = chapter_analyzer.atom_metrics(atoms, [])
        focused = chapter_analyzer.atom_metrics(atoms, [], learner_profile={"goals": ["probability"]})
        self.assertGreater(focused["a1"]["learning_value"], plain["a1"]["learning_value"])

    def test_graph_version_mismatch_is_detected(self):
        atoms = [atom("a1", "One")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [], graph_version=7)
        self.assertEqual(planner.validate_plan(plan, ["a1"], 7), [])
        self.assertTrue(planner.validate_plan(plan, ["a1"], 8))

    def test_profile_revision_policy(self):
        atoms = [atom("a1", "One")]
        profile = {"goals": ["build a model"]}
        plan = planner.build_teaching_plan(CHAPTER, atoms, [], learner_profile=profile)
        revision = planner.profile_revision(profile)
        self.assertTrue(planner.plan_is_reusable(plan, ["a1"], None, revision))
        self.assertFalse(planner.plan_is_reusable(plan, ["a1"], None, planner.profile_revision({"goals": ["other"]})))

    def test_validation_catches_missing_atom(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        plan["units"] = plan["units"][:1]
        problems = planner.validate_plan(plan, ["a1", "a2"])
        self.assertTrue(any("coverage" in problem for problem in problems))

    def test_validation_catches_duplicate_atom(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        plan["units"][0]["atom_ids"] = ["a1", "a1"]
        plan["units"][1]["atom_ids"] = ["a2"]
        problems = planner.validate_plan(plan, ["a1", "a2"])
        self.assertTrue(any("more than one unit" in problem for problem in problems))

    def test_empty_chapter_raises(self):
        with self.assertRaises(ValueError):
            planner.build_teaching_plan(CHAPTER, [], [])

    def test_time_budget_marks_optional_but_keeps_atoms(self):
        atoms = [atom("a1", "One"), atom("a2", "Two"), atom("a3", "Three")]
        plan = planner.build_teaching_plan(
            CHAPTER, atoms, [], learner_profile={"time_budget": "1 minute"})
        self.assertTrue(plan["time_budget"]["exceeded"])
        covered = [node_id for unit in plan["units"] for node_id in unit["atom_ids"]]
        self.assertEqual(sorted(covered), ["a1", "a2", "a3"])
        self.assertTrue(any(unit["optional_enrichment"] for unit in plan["units"]))

    def test_unit_ids_are_chapter_namespaced(self):
        atoms = [atom("a1", "One")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        self.assertTrue(plan["units"][0]["unit_id"].startswith("unit_01_"))

    def test_unit_lookup_helpers(self):
        atoms = [atom("a1", "One"), atom("a2", "Two")]
        plan = planner.build_teaching_plan(CHAPTER, atoms, [])
        unit = plan["units"][0]
        self.assertEqual(planner.unit_by_id(plan, unit["unit_id"])["unit_id"], unit["unit_id"])
        self.assertEqual(planner.unit_for_atom(plan, "a1")["unit_id"], unit["unit_id"])
        self.assertIsNone(planner.unit_by_id(plan, "unit_missing"))


if __name__ == "__main__":
    unittest.main()

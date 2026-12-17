"""Onboarding interview and personalized-plan tests (no model or database)."""
import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages import onboarding


GRAPH = {
    "course": "Example",
    "topics": [
        {"node_id": "a1", "title": "One", "topic": "Chapter 1", "learning_objective": "One"},
        {"node_id": "a2", "title": "Two", "topic": "Chapter 1", "learning_objective": "Two"},
        {"node_id": "b1", "title": "Three", "topic": "Chapter 2", "learning_objective": "Three"},
    ],
}

PREREQ_GRAPH = {
    **GRAPH,
    "prerequisites": [
        {"prerequisite": "One", "topic": "Three", "rationale": "Three builds on One"},
        {"prerequisite": "Two", "topic": "One", "rationale": "One builds on Two"},
    ],
}


class OnboardingTest(unittest.TestCase):
    def test_start_returns_the_first_question(self):
        def complete(system, user, limit):
            return json.dumps({"reply": "What do you want to get out of this course?",
                               "done": False, "profile": {}})

        result = onboarding.start(GRAPH, complete)
        self.assertIn("example", result["reply"].lower())
        self.assertFalse(result["done"])

    def test_reply_returns_profile_when_done(self):
        def complete(system, user, limit):
            return json.dumps({
                "reply": "Thanks — I have enough.",
                "done": True,
                "profile": {"goals": ["build a model"], "needs": ["hands-on practice"],
                            "topics": ["Chapter 1"], "prior_knowledge": "beginner",
                            "time_budget": "2 weeks", "notes": ""},
            })

        messages = [{"role": "assistant", "content": "What matters to you?"}]
        messages.extend({"role": "user", "content": "I want to build a model."}
                        for _ in range(onboarding.MAX_TURNS))
        result = onboarding.reply(GRAPH, messages, complete)
        self.assertTrue(result["done"])
        self.assertEqual(result["profile"]["goals"], ["build a model"])

    def test_reply_falls_back_to_a_question_on_bad_json(self):
        def complete(system, user, limit):
            return "not json"

        messages = [{"role": "assistant", "content": "What matters to you?"},
                    {"role": "user", "content": "I am not sure."}]
        result = onboarding.reply(GRAPH, messages, complete)
        self.assertFalse(result["done"])
        self.assertTrue(result["reply"])

    def test_follow_up_questions_exclude_removed_topics(self):
        def complete(system, user, limit):
            return json.dumps({"reply": "How much time can you study?", "profile": {}})

        messages = [{"role": "assistant", "content": "What are your goals?"}]
        for question in onboarding._FOLLOW_UP_QUESTIONS:
            messages.append({"role": "user", "content": "My answer."})
            result = onboarding.reply(GRAPH, messages, complete)
            self.assertFalse(result["done"])
            self.assertEqual(result["reply"], question)
            messages.append({"role": "assistant", "content": result["reply"]})
        messages.append({"role": "user", "content": "My last answer."})
        self.assertTrue(onboarding.reply(GRAPH, messages, complete)["done"])

    def test_build_plan_drops_unknown_atom_ids_and_keeps_order(self):
        def complete(system, user, limit):
            return json.dumps({
                "chapters": [
                    {"title": "Foundations", "atom_ids": ["a1", "missing"], "why": "start here"},
                    {"title": "Application", "atom_ids": ["a2", "b1"], "why": "apply it"},
                ],
                "rationale": "Goal-driven order.",
            })

        plan = onboarding.build_plan(GRAPH, {"goals": ["build a model"]}, complete)
        self.assertEqual([chapter["title"] for chapter in plan["chapters"]],
                         ["Foundations", "Application"])
        self.assertEqual(plan["chapters"][0]["atom_ids"], ["a1"])
        self.assertEqual(plan["chapters"][1]["atom_ids"], ["a2", "b1"])

    def test_build_plan_falls_back_to_the_original_order(self):
        def complete(system, user, limit):
            return json.dumps({"chapters": [], "rationale": ""})

        plan = onboarding.build_plan(GRAPH, {}, complete)
        self.assertEqual([chapter["title"] for chapter in plan["chapters"]],
                         ["Chapter 1", "Chapter 2"])
        self.assertEqual(plan["chapters"][0]["atom_ids"], ["a1", "a2"])

    def test_build_plan_prunes_atoms_that_do_not_serve_the_goals(self):
        def complete(system, user, limit):
            return json.dumps({
                "chapters": [{"title": "Application", "atom_ids": ["b1"], "why": "goal"}],
                "skipped": [{"atom_id": "a1", "reason": "Not needed for the goal"}],
                "rationale": "Focused on the learner's goal.",
            })

        plan = onboarding.build_plan(GRAPH, {"goals": ["apply chapter 2"]}, complete)
        self.assertEqual(plan["chapters"][0]["atom_ids"], ["b1"])
        skipped = {item["atom_id"]: item["reason"] for item in plan["skipped"]}
        self.assertEqual(skipped, {"a1": "Not needed for the goal",
                                   "a2": "Not needed for your stated goals."})

    def test_build_plan_keeps_prerequisites_of_selected_atoms(self):
        def complete(system, user, limit):
            return json.dumps({
                "chapters": [{"title": "Application", "atom_ids": ["b1"], "why": "goal"}],
                "skipped": [{"atom_id": "a1", "reason": "x"}, {"atom_id": "a2", "reason": "x"}],
            })

        plan = onboarding.build_plan(PREREQ_GRAPH, {"goals": ["apply chapter 2"]}, complete)
        self.assertEqual(plan["chapters"][0]["atom_ids"], ["a2", "a1", "b1"])
        self.assertEqual(plan["kept_prerequisites"], ["a1", "a2"])
        self.assertEqual(plan["skipped"], [])

    def test_build_plan_without_goals_keeps_the_full_course(self):
        def complete(system, user, limit):
            raise AssertionError("the planner should not run without learner goals")

        plan = onboarding.build_plan(GRAPH, {}, complete)
        self.assertEqual([chapter["title"] for chapter in plan["chapters"]],
                         ["Chapter 1", "Chapter 2"])
        self.assertEqual(plan["skipped"], [])

    def test_build_plan_draws_edges_only_between_selected_atoms(self):
        def complete(system, user, limit):
            return json.dumps({
                "chapters": [{"title": "Application", "atom_ids": ["b1"], "why": "goal"}],
                "skipped": [{"atom_id": "a1", "reason": "x"}, {"atom_id": "a2", "reason": "x"}],
            })

        plan = onboarding.build_plan(PREREQ_GRAPH, {"goals": ["apply chapter 2"]}, complete)
        pairs = {(edge["prerequisite_id"], edge["dependent_id"]) for edge in plan["edges"]}
        self.assertEqual(pairs, {("a2", "a1"), ("a1", "b1")})

    def test_build_plan_omits_edges_to_unselected_atoms(self):
        graph = {
            **PREREQ_GRAPH,
            "prerequisites": PREREQ_GRAPH["prerequisites"] + [
                {"prerequisite": "Two", "topic": "Three", "rationale": "unused"},
            ],
        }

        def complete(system, user, limit):
            return json.dumps({
                "chapters": [{"title": "Foundations", "atom_ids": ["a1"], "why": "goal"}],
            })

        plan = onboarding.build_plan(graph, {"goals": ["learn one"]}, complete)
        # a1 needs a2, so a2 is kept; b1 is pruned and its edge is not drawn.
        pairs = {(edge["prerequisite_id"], edge["dependent_id"]) for edge in plan["edges"]}
        self.assertEqual(pairs, {("a2", "a1")})

    def test_build_plan_without_goals_keeps_all_edges(self):
        def complete(system, user, limit):
            raise AssertionError("the planner should not run without learner goals")

        plan = onboarding.build_plan(PREREQ_GRAPH, {}, complete)
        pairs = {(edge["prerequisite_id"], edge["dependent_id"]) for edge in plan["edges"]}
        self.assertEqual(pairs, {("a1", "b1"), ("a2", "a1")})


if __name__ == "__main__":
    unittest.main()

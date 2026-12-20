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

CANDIDATE_GRAPH = {
    **GRAPH,
    "prerequisites": [],
    "candidate_prerequisites": PREREQ_GRAPH["prerequisites"],
}


class OnboardingTest(unittest.TestCase):
    def test_placement_eligibility_requires_valid_ids_and_learner_evidence(self):
        messages = [{"role": "assistant", "content": "Do you know all of Chapter 1?"},
                    {"role": "user", "content": "Yes, I know all of chapter 1."},
                    {"role": "user", "content": "I also know Three."}]
        def complete(system, user, limit):
            return json.dumps({"chapters": [
                {"title": "Chapter 1", "evidence": "I know all of chapter 1"},
                {"title": "Chapter 2", "evidence": "invented statement"}],
                "nodes": [{"node_id": "b1", "evidence": "I also know Three"},
                          {"node_id": "a1", "evidence": "invented statement"},
                          {"node_id": "missing", "evidence": "I also know Three"}]})
        self.assertEqual(onboarding.placement_eligibility(GRAPH, messages, complete),
                         {"chapters": ["Chapter 1"], "node_ids": ["b1"]})

    def test_placement_eligibility_without_learner_answers_never_calls_model(self):
        def complete(*args):
            raise AssertionError("model should not be called")
        self.assertEqual(onboarding.placement_eligibility(GRAPH, [], complete),
                         {"chapters": [], "node_ids": []})

    def test_explicit_first_atoms_plan_preserves_prerequisites(self):
        plan = onboarding.explicit_prefix_plan(PREREQ_GRAPH, [
            {"role": "user", "content": "I want to learn the first 1 atom."}])
        self.assertEqual(plan["chapters"][0]["atom_ids"], ["a2", "a1"])
        self.assertEqual([item["atom_id"] for item in plan["skipped"]], ["b1"])
        self.assertIsNone(onboarding.explicit_prefix_plan(GRAPH, [
            {"role": "user", "content": "Do not study the first 1 atom."}]))

    def test_start_returns_the_first_question(self):
        def complete(system, user, limit):
            return json.dumps({"reply": "What do you want to get out of this course?",
                               "done": False, "profile": {}})

        result = onboarding.start(GRAPH, complete)
        self.assertIn("course", result["reply"].lower())
        self.assertFalse(result["done"])

    def test_start_grounds_the_first_question_in_the_pdf(self):
        seen = {}

        def complete(system, user, limit):
            seen["system"] = system
            seen["user"] = json.loads(user)
            return json.dumps({"reply": "Which chapter helps your goal?",
                               "done": False, "profile": {}})

        excerpts = [{"page": 3, "text": "Chapter 1 introduces One."}]
        result = onboarding.start(GRAPH, complete, excerpts=excerpts)
        self.assertIn("Chapter 1", seen["user"]["pdf_outline"])
        self.assertEqual(seen["user"]["pdf_excerpts"][0]["page"], 3)
        self.assertIn("PDF", seen["system"])
        self.assertEqual(result["reply"], "Which chapter helps your goal?")

    def test_start_fallback_names_pdf_chapters(self):
        def complete(system, user, limit):
            return "not json"

        result = onboarding.start(GRAPH, complete)
        self.assertIn("Chapter 1", result["reply"])

    def test_merge_profiles_dedupes_and_fills_gaps(self):
        merged = onboarding.merge_profiles(
            {"goals": ["a"], "prior_knowledge": "beginner"},
            {"goals": ["a", "b"], "topics": ["Ch 1"], "time_budget": "3 hours"},
        )
        self.assertEqual(merged["goals"], ["a", "b"])
        self.assertEqual(merged["topics"], ["Ch 1"])
        self.assertEqual(merged["prior_knowledge"], "beginner")
        self.assertEqual(merged["time_budget"], "3 hours")
        self.assertTrue(onboarding.has_signal(merged))
        self.assertFalse(onboarding.has_signal({}))

    def test_start_retries_a_reasoning_model_that_returns_no_text(self):
        calls = []

        def complete(system, user, limit):
            calls.append(limit)
            if len(calls) == 1:
                return ""
            return json.dumps({"reply": "Which chapter helps your goal?",
                               "done": False, "profile": {}})

        result = onboarding.start(GRAPH, complete)
        self.assertEqual(result["reply"], "Which chapter helps your goal?")
        self.assertEqual(len(calls), 2)
        self.assertGreater(calls[1], calls[0])

    def test_summarize_reads_the_conversation_into_a_profile(self):
        seen = {}

        def complete(system, user, limit):
            seen["user"] = json.loads(user)
            return json.dumps({"goals": ["implement Adam"], "needs": [],
                               "topics": ["Variants and Optimizers"],
                               "prior_knowledge": "basic python",
                               "time_budget": "3 hours", "notes": "wants grade A"})

        messages = [{"role": "assistant", "content": "What is your goal?"},
                    {"role": "user", "content": "I want to implement Adam for a grade A."}]
        profile = onboarding.summarize(GRAPH, messages, complete)
        self.assertEqual(profile["goals"], ["implement Adam"])
        self.assertEqual(seen["user"]["conversation"][1]["content"],
                         "I want to implement Adam for a grade A.")

    def test_reply_returns_profile_when_done(self):
        def complete(system, user, limit):
            return json.dumps({
                "reply": "Thanks — I have enough.",
                "done": True,
                "profile": {"goals": ["build a model"], "needs": ["hands-on practice"],
                            "topics": ["Chapter 1"], "prior_knowledge": "beginner",
                            "time_budget": "2 weeks", "notes": ""},
            })

        messages = [{"role": "assistant", "content": "What matters to you?"},
                    {"role": "user", "content": "I want to build a model."}]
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

    def test_reply_ends_when_the_learner_says_they_are_ready(self):
        def complete(system, user, limit):
            return json.dumps({"reply": "Anything else?", "done": False,
                               "profile": {"goals": ["build a model"]}})

        messages = [{"role": "assistant", "content": "What is your goal?"},
                    {"role": "user", "content": "That's all, start the course."}]
        result = onboarding.reply(GRAPH, messages, complete)
        self.assertTrue(result["done"])

    def test_reply_avoids_repeating_a_question_for_different_chapters(self):
        def complete(system, user, limit):
            return json.dumps({"reply": "Which parts of \u201cChapter 2\u201d matter most for your goal, and is there anything there you already know?",
                               "done": False, "profile": {}})

        messages = [{"role": "assistant", "content": "Which parts of \u201cChapter 1\u201d matter most for your goal, and is there anything there you already know?"},
                    {"role": "user", "content": "no"}]
        result = onboarding.reply(GRAPH, messages, complete)
        self.assertFalse(result["done"])
        self.assertIn("familiar", result["reply"])

    def test_reply_finishes_after_four_answers_even_if_model_continues(self):
        def complete(system, user, limit):
            return json.dumps({"reply": "What else?", "done": False, "profile": {}})

        messages = []
        for index in range(4):
            messages.extend([{"role": "assistant", "content": f"Question {index}?"},
                             {"role": "user", "content": "no"}])
        result = onboarding.reply(GRAPH, messages, complete)
        self.assertTrue(result["done"])
        self.assertFalse(result["reply"].endswith("?"))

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

    def test_build_plan_uses_candidate_prerequisites_before_edges_are_drawn(self):
        def complete(system, user, limit):
            return json.dumps({
                "chapters": [{"title": "Application", "atom_ids": ["b1"], "why": "goal"}],
                "skipped": [{"atom_id": "a1", "reason": "x"}, {"atom_id": "a2", "reason": "x"}],
            })

        plan = onboarding.build_plan(CANDIDATE_GRAPH, {"goals": ["apply chapter 2"]}, complete)
        self.assertEqual(plan["chapters"][0]["atom_ids"], ["a2", "a1", "b1"])
        pairs = {(edge["prerequisite_id"], edge["dependent_id"]) for edge in plan["edges"]}
        self.assertEqual(pairs, {("a2", "a1"), ("a1", "b1")})


if __name__ == "__main__":
    unittest.main()

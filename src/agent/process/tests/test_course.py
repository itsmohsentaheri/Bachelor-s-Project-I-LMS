"""Course progression checks without external graph, database, or model services."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages.stage_02_adaptive_teaching import course


def complete_grounded_lesson(system, user, limit):
    data = json.loads(user)
    if "Lesson coverage verifier" in system:
        return json.dumps({"assessments": [{"atom_id": atom["atom_id"], "explains": True, "grounded": True}
                                           for atom in data["atoms"]]})
    if "curriculum analyst" in system:
        return "{}"
    return json.dumps({"title": "Lesson", "sections": [
        {"title": atom["title"], "atom_ids": [atom["node_id"]],
         "content": "The source explains how this concept works.", "source_refs": ["Page 1"]}
        for atom in data["atoms"]]})


def set_placement_eligibility(document_id, chat_id, graph, chapters, node_ids):
    state = course._state(document_id, chat_id, graph)
    state["onboarding"]["placement_eligibility"] = {"chapters": chapters, "node_ids": node_ids}
    course._save(document_id, chat_id, state)


class CourseTest(unittest.TestCase):
  def test_existing_onboarding_is_checked_once_when_loading_roadmap(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": "a1", "title": "One", "topic": "Chapter 1"},
        {"node_id": "b1", "title": "Two", "topic": "Chapter 2"}]}
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course.onboarding, "placement_eligibility", return_value={"chapters": ["Chapter 1"], "node_ids": []}) as classify:
        document_id, chat_id = "a" * 64, "chat-12345"
        state = course._state(document_id, chat_id, graph)
        state["onboarding"] = {"status": "complete", "profile": {},
            "messages": [{"role": "user", "content": "I know all of Chapter 1"}], "plan": None}
        course._save(document_id, chat_id, state)
        result = course.read(document_id, chat_id)
        self.assertTrue(result["chapters"][0]["placement_allowed"])
        self.assertFalse(result["chapters"][1]["placement_allowed"])
        course.read(document_id, chat_id)
        classify.assert_called_once()

  def test_placement_is_limited_to_explicitly_known_material(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": "a1", "title": "One", "topic": "Chapter 1"},
        {"node_id": "a2", "title": "Two", "topic": "Chapter 1"},
        {"node_id": "b1", "title": "Three", "topic": "Chapter 2"}]}
    question = {"question": "Question?", "options": {letter: letter for letter in "ABCD"}, "answer": "A"}
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="Source"), \
         patch.object(course.book_questions, "build_questions", return_value=[question]):
        document_id, chat_id = "a" * 64, "chat-12345"
        course.onboarding_build(document_id, chat_id)
        result = course.read(document_id, chat_id)
        self.assertFalse(result["chapters"][0]["placement_allowed"])
        self.assertEqual(result["chapters"][0]["placement_node_ids"], [])
        with self.assertRaisesRegex(ValueError, "whole chapter"):
            course.placement_start(document_id, chat_id, "Chapter 1")
        with self.assertRaisesRegex(ValueError, "any topics"):
            course.placement_nodes_start(document_id, chat_id, "Chapter 1")
        set_placement_eligibility(document_id, chat_id, graph, [], ["a2"])
        flow = course.placement_nodes_start(document_id, chat_id, "Chapter 1")["chapters"][0]["node_placement"]
        self.assertEqual(flow["node_id"], "a2")
        result = course.placement_nodes_submit(document_id, chat_id, "Chapter 1", flow["test"]["id"], ["A"])
        result = course.placement_nodes_start(document_id, chat_id, "Chapter 1")
        self.assertEqual(result["atoms"][0]["status"], "not_started")
        self.assertFalse(result["chapters"][1]["unlocked"])
        self.assertFalse(result["chapters"][0]["node_placement"]["active"])

  def test_node_placement_all_correct_unlocks_next_chapter(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": "a1", "title": "One", "topic": "Chapter 1"},
        {"node_id": "a2", "title": "Two", "topic": "Chapter 1"},
        {"node_id": "b1", "title": "Three", "topic": "Chapter 2"}]}
    question = {"question": "Question?", "options": {letter: letter for letter in "ABCD"}, "answer": "A"}
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="Source"), \
         patch.object(course.book_questions, "build_questions", return_value=[question]):
        document_id, chat_id = "a" * 64, "chat-12345"
        course.onboarding_build(document_id, chat_id)
        set_placement_eligibility(document_id, chat_id, graph, [], ["a1", "a2"])
        for node_id in ("a1", "a2"):
            flow = course.placement_nodes_start(document_id, chat_id, "Chapter 1")["chapters"][0]["node_placement"]
            self.assertEqual(flow["node_id"], node_id)
            result = course.placement_nodes_submit(document_id, chat_id, "Chapter 1", flow["test"]["id"], ["A"])
        self.assertTrue(result["chapters"][1]["unlocked"])
        self.assertFalse(result["chapters"][0]["node_placement"]["active"])

  def test_node_placement_checks_in_order_and_requires_teaching_after_failure(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": "a1", "title": "One", "topic": "Chapter 1"},
        {"node_id": "a2", "title": "Two", "topic": "Chapter 1"},
        {"node_id": "b1", "title": "Three", "topic": "Chapter 2"}]}
    question = {"question": "Question?", "options": {letter: letter for letter in "ABCD"}, "answer": "A"}
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="[Page 1] Source"), \
         patch.object(course, "_adaptive", return_value=False), \
         patch.object(course, "_complete_lesson", return_value="Two describes a relationship. [Page 1]"), \
         patch.object(course, "_complete", side_effect=complete_grounded_lesson), \
         patch.object(course, "_atom_questions", return_value=[question]), \
         patch.object(course.book_questions, "build_questions", return_value=[question]), \
         patch.object(course, "update_user_path"):
        document_id, chat_id = "a" * 64, "chat-12345"
        course.onboarding_build(document_id, chat_id)
        set_placement_eligibility(document_id, chat_id, graph, [], ["a1", "a2"])
        result = course.placement_nodes_start(document_id, chat_id, "Chapter 1")
        flow = result["chapters"][0]["node_placement"]
        self.assertEqual(flow["node_id"], "a1")
        self.assertNotIn("answer", flow["test"]["questions"][0])
        result = course.placement_nodes_submit(document_id, chat_id, "Chapter 1", flow["test"]["id"], ["A"])
        self.assertEqual(result["atoms"][0]["status"], "complete")
        result = course.placement_nodes_start(document_id, chat_id, "Chapter 1")
        flow = result["chapters"][0]["node_placement"]
        self.assertEqual(flow["node_id"], "a2")
        result = course.placement_nodes_submit(document_id, chat_id, "Chapter 1", flow["test"]["id"], ["B"])
        self.assertEqual(result["chapters"][0]["node_placement"]["blocked_id"], "a2")
        self.assertFalse(result["chapters"][1]["unlocked"])
        with self.assertRaisesRegex(ValueError, "Study and pass"):
            course.placement_nodes_start(document_id, chat_id, "Chapter 1")
        course.teach(document_id, chat_id, "a2")
        test = course.test(document_id, chat_id, "a2")["atoms"][1]["test"]
        course.submit(document_id, chat_id, "a2", test["id"], ["A"])
        result = course.placement_nodes_start(document_id, chat_id, "Chapter 1")
        self.assertTrue(result["chapters"][1]["unlocked"])
        self.assertFalse(result["chapters"][0]["node_placement"]["active"])

  def test_placement_pass_unlocks_next_chapter_and_failure_does_not(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": "a1", "title": "One", "topic": "Chapter 1"},
        {"node_id": "a2", "title": "Two", "topic": "Chapter 1"},
        {"node_id": "b1", "title": "Three", "topic": "Chapter 2"}]}
    questions = [{"question": f"Question {index}", "options": {letter: letter for letter in "ABCD"},
                  "answer": "A", "explanation": "A"} for index in range(3)]
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_chapter_source", return_value="Source"), \
         patch.object(course.book_questions, "build_questions", return_value=questions):
        document_id, chat_id = "a" * 64, "chat-12345"
        course.onboarding_build(document_id, chat_id)
        set_placement_eligibility(document_id, chat_id, graph, ["Chapter 1"], ["a1", "a2"])
        with self.assertRaisesRegex(ValueError, "previous chapter"):
            course.placement_start(document_id, chat_id, "Chapter 2")
        test = course.placement_start(document_id, chat_id, "Chapter 1")["chapters"][0]["placement"]
        self.assertNotIn("answer", test["questions"][0])
        result = course.placement_submit(document_id, chat_id, "Chapter 1", test["id"], ["A", "B", "A"])
        self.assertFalse(result["result"]["passed"])
        self.assertTrue(result["chapters"][0]["node_placement"]["active"])
        self.assertFalse(result["chapters"][1]["unlocked"])
        self.assertEqual(result["atoms"][0]["status"], "not_started")
        with self.assertRaisesRegex(ValueError, "no longer active"):
            course.placement_submit(document_id, chat_id, "Chapter 1", test["id"], ["A"] * 3)
        test = course.placement_start(document_id, chat_id, "Chapter 1")["chapters"][0]["placement"]
        result = course.placement_submit(document_id, chat_id, "Chapter 1", test["id"], ["A"] * 3)
        self.assertTrue(result["result"]["passed"])
        self.assertTrue(result["chapters"][0]["placement_passed"])
        self.assertTrue(result["chapters"][1]["unlocked"])
        self.assertEqual([atom["status"] for atom in result["atoms"][:2]], ["complete", "complete"])
        self.assertTrue(course.read(document_id, chat_id)["chapters"][1]["unlocked"])

  def test_existing_onboarding_prefix_marks_unneeded_atoms(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": f"a{index}", "title": f"Atom {index}", "topic": "Chapter 1"}
        for index in range(1, 7)]}
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph):
        document_id, chat_id = "a" * 64, "chat-12345"
        state = course._state(document_id, chat_id, graph)
        state["onboarding"] = {"status": "complete", "profile": {},
            "messages": [{"role": "user", "content": "I want to learn the first 4 atoms"}],
            "plan": {"chapters": [{"title": "Chapter 1", "atom_ids": [f"a{index}" for index in range(1, 7)]}]}}
        course._save(document_id, chat_id, state)
        result = course.read(document_id, chat_id)
        self.assertEqual([atom["node_id"] for atom in result["atoms"]], ["a1", "a2", "a3", "a4"])
        self.assertEqual([atom["node_id"] for atom in result["excluded_atoms"]], ["a5", "a6"])

  def test_onboarding_can_finish_without_a_profile(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": "atom-1", "title": "One", "topic": "Chapter 1"}]}
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph):
        result = course.onboarding_build("a" * 64, "chat-12345")
        self.assertEqual(result["onboarding"]["status"], "complete")
        self.assertEqual(result["onboarding"]["plan"]["chapters"][0]["atom_ids"], ["atom-1"])

  def test_socratic_requires_latest_standard_test_at_most_40_percent(self):
    graph = {"course": "Example", "mode": "linear", "topics": [
        {"node_id": "atom-1", "title": "One", "learning_objective": "Understand one"}]}
    questions = [{"question": f"Question {index}", "options": {letter: letter for letter in "ABCD"},
                  "answer": "A", "explanation": "Because A"} for index in range(5)]
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="[Page 1] Source"), \
         patch.object(course, "_complete", side_effect=complete_grounded_lesson), \
         patch.object(course, "_atom_questions", return_value=questions), \
         patch.object(course, "_socratic_questions", return_value=[{"question": "Why?", "rubric": "Explain"}]) as socratic_questions, \
         patch.object(course, "update_user_path"):
        document_id, chat_id = "a" * 64, "chat-12345"
        course.teach(document_id, chat_id, "atom-1")
        with self.assertRaisesRegex(ValueError, "40% or less"):
            course.socratic_test(document_id, chat_id, "atom-1")
        test_id = course.test(document_id, chat_id, "atom-1")["atoms"][0]["test"]["id"]
        with self.assertRaises(ValueError):
            course.socratic_test(document_id, chat_id, "atom-1")
        result = course.submit(document_id, chat_id, "atom-1", test_id, ["A", "A", "A", "B", "B"])
        self.assertFalse(result["atoms"][0]["socratic_eligible"])
        with self.assertRaisesRegex(ValueError, "40% or less"):
            course.socratic_test(document_id, chat_id, "atom-1")
        test_id = course.test(document_id, chat_id, "atom-1")["atoms"][0]["test"]["id"]
        result = course.submit(document_id, chat_id, "atom-1", test_id, ["A", "A", "B", "B", "B"])
        self.assertEqual(result["atoms"][0]["score"], 40)
        self.assertTrue(result["atoms"][0]["socratic_eligible"])
        result = course.socratic_test(document_id, chat_id, "atom-1")
        self.assertEqual(result["atoms"][0]["test"]["mode"], "socratic")
        socratic_questions.assert_called_once()
        test_id = course.test(document_id, chat_id, "atom-1", replace=True)["atoms"][0]["test"]["id"]
        result = course.submit(document_id, chat_id, "atom-1", test_id, ["A"] * 5)
        self.assertFalse(result["atoms"][0]["socratic_eligible"])
        with self.assertRaisesRegex(ValueError, "40% or less"):
            course.socratic_test(document_id, chat_id, "atom-1")

  def test_atom_practice_does_not_complete_the_unit(self):
    graph = {"course": "Example", "mode": "linear", "topics": [
        {"node_id": "atom-1", "title": "One", "learning_objective": "Understand one"},
        {"node_id": "atom-2", "title": "Two", "learning_objective": "Understand two"}]}
    questions = [{"question": f"Question {i}", "options": {k: k for k in "ABCD"},
                  "answer": "A", "explanation": "Because A"} for i in range(3)]
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="[Page 1] Source passage"), \
         patch.object(course, "_chapter_source", return_value="[Page 1] Source passage"), \
         patch.object(course, "_chapter_embeddings", return_value=None), \
         patch.object(course, "update_user_path"), \
         patch.object(course, "_complete", side_effect=lambda system, user, limit: json.dumps({"questions": questions})
                      if "assessment agent" in system else complete_grounded_lesson(system, user, limit)):
        document_id, chat_id = "a" * 64, "chat-12345"
        self.assertTrue(course.read(document_id, chat_id)["opening_complete"])
        course.teach(document_id, chat_id, "atom-1")
        public_test = course.test(document_id, chat_id, "atom-1")["atoms"][0]["test"]
        self.assertNotIn("answer", public_test["questions"][0])
        result = course.submit(document_id, chat_id, "atom-1", public_test["id"], ["B", "B", "B"])
        self.assertEqual(result["atoms"][0]["status"], "taught")
        self.assertFalse(result["ready_for_final"])
        test_id = course.test(document_id, chat_id, "atom-1")["atoms"][0]["test"]["id"]
        result = course.submit(document_id, chat_id, "atom-1", test_id, ["A"] * 3)
        self.assertEqual(result["atoms"][0]["status"], "taught")
        unit_id = result["atoms"][0]["unit_id"]
        test = course.unit_test(document_id, chat_id, unit_id)["chapters"][0]["units"][0]["assessment"]
        course.unit_submit(document_id, chat_id, unit_id, test["id"], ["A"] * len(test["questions"]))
        course.teach(document_id, chat_id, "atom-2")
        test_id = course.test(document_id, chat_id, "atom-2")["atoms"][1]["test"]["id"]
        result = course.submit(document_id, chat_id, "atom-2", test_id, ["A"] * 3)
        unit_id = result["atoms"][1]["unit_id"]
        tested = course.unit_test(document_id, chat_id, unit_id)
        test = next(unit for unit in tested["chapters"][0]["units"] if unit["unit_id"] == unit_id)["assessment"]
        result = course.unit_submit(document_id, chat_id, unit_id, test["id"], ["A"] * len(test["questions"]))
        self.assertFalse(result["ready_for_final"])
        chapter = result["chapters"][0]
        quiz = course.chapter_quiz(document_id, chat_id, chapter["title"])["chapters"][0]["quiz"]
        self.assertTrue(course.chapter_submit(document_id, chat_id, chapter["title"],
                                              quiz["id"], ["A"] * len(quiz["questions"]))["ready_for_final"])
        self.assertEqual(course.read(document_id, chat_id)["atoms"][0]["attempts"], 2)

  def test_linear_course_gates_chapters_behind_a_chapter_quiz(self):
    graph = {"course": "Example", "mode": "linear", "topics": [
        {"node_id": "a1", "title": "One", "learning_objective": "Understand one",
         "topic": "Chapter 1", "chunk_ids": ["c1"]},
        {"node_id": "a2", "title": "Two", "learning_objective": "Understand two",
         "topic": "Chapter 1", "chunk_ids": ["c2"]},
        {"node_id": "b1", "title": "Three", "learning_objective": "Understand three",
         "topic": "Chapter 2", "chunk_ids": ["c3"]}]}

    def build(source, book, complete, count, title):
        return [{"question": f"{title} question {i}",
                 "options": {letter: letter for letter in "ABCD"},
                 "answer": "A", "explanation": "Because A", "origin": "book"}
                for i in range(count)]

    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="[Page 1] Source passage"), \
         patch.object(course, "_chapter_source", return_value="Exercises 1. What is one?"), \
         patch.object(course, "_chapter_embeddings", return_value=None), \
         patch.object(course, "update_user_path"), \
         patch.object(course, "_complete", side_effect=complete_grounded_lesson), \
         patch.object(course.book_questions, "build_questions", side_effect=build):
        document_id, chat_id = "b" * 64, "chat-12345"
        roadmap = course.read(document_id, chat_id)
        self.assertTrue(roadmap["opening_complete"])
        self.assertEqual(roadmap["mode"], "linear")
        self.assertEqual(len(roadmap["chapters"]), 2)
        self.assertFalse(roadmap["chapters"][1]["unlocked"])
        with self.assertRaises(ValueError):
            course.teach(document_id, chat_id, "b1")

        for node_id in ("a1", "a2"):
            course.teach(document_id, chat_id, node_id)
            course.test(document_id, chat_id, node_id)
            atom = next(a for a in course.read(document_id, chat_id)["atoms"]
                        if a["node_id"] == node_id)
            course.submit(document_id, chat_id, node_id, atom["test"]["id"], ["A"] * 3)
            tested = course.unit_test(document_id, chat_id, atom["unit_id"])
            test = next(unit for unit in tested["chapters"][0]["units"] if unit["unit_id"] == atom["unit_id"])["assessment"]
            course.unit_submit(document_id, chat_id, atom["unit_id"], test["id"], ["A"] * len(test["questions"]))

        roadmap = course.read(document_id, chat_id)
        self.assertTrue(roadmap["chapters"][0]["complete"])
        self.assertFalse(roadmap["chapters"][0]["quiz_complete"])
        self.assertFalse(roadmap["chapters"][1]["unlocked"])

        quiz = course.chapter_quiz(document_id, chat_id, "Chapter 1")
        chapter_quiz = quiz["chapters"][0]["quiz"]
        self.assertGreaterEqual(len(chapter_quiz["questions"]), 3)
        self.assertNotIn("answer", chapter_quiz["questions"][0])
        result = course.chapter_submit(document_id, chat_id, "Chapter 1",
                                       chapter_quiz["id"], ["A"] * len(chapter_quiz["questions"]))
        self.assertTrue(result["chapters"][0]["quiz_complete"])
        self.assertTrue(result["chapters"][1]["unlocked"])
        self.assertFalse(result["ready_for_final"])

        course.teach(document_id, chat_id, "b1")
        course.test(document_id, chat_id, "b1")
        atom = next(a for a in course.read(document_id, chat_id)["atoms"]
                    if a["node_id"] == "b1")
        course.submit(document_id, chat_id, "b1", atom["test"]["id"], ["A"] * 3)
        tested = course.unit_test(document_id, chat_id, atom["unit_id"])
        test = tested["chapters"][1]["units"][0]["assessment"]
        course.unit_submit(document_id, chat_id, atom["unit_id"], test["id"], ["A"] * len(test["questions"]))
        quiz = course.chapter_quiz(document_id, chat_id, "Chapter 2")
        chapter_quiz = quiz["chapters"][1]["quiz"]
        result = course.chapter_submit(document_id, chat_id, "Chapter 2",
                                       chapter_quiz["id"], ["A"] * len(chapter_quiz["questions"]))
        self.assertTrue(result["ready_for_final"])

  def test_knowledge_graph_onboarding_builds_a_personalized_plan(self):
    graph = {"course": "Example", "mode": "knowledge_graph", "topics": [
        {"node_id": "a1", "title": "One", "learning_objective": "Understand one",
         "topic": "Chapter 1", "chunk_ids": ["c1"]},
        {"node_id": "a2", "title": "Two", "learning_objective": "Understand two",
         "topic": "Chapter 1", "chunk_ids": ["c2"]},
        {"node_id": "b1", "title": "Three", "learning_objective": "Understand three",
         "topic": "Chapter 2", "chunk_ids": ["c3"]}]}
    plan = {"chapters": [{"title": "Goal phase", "atom_ids": ["b1", "a1"],
                          "why": "Start with the goal"}],
            "rationale": "Personalized order."}

    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="[Page 1] Source passage"), \
         patch.object(course, "_chapter_source", return_value="[Page 1] Source passage"), \
         patch.object(course, "_chapter_embeddings", return_value=None), \
         patch.object(course, "update_user_path"), \
         patch.object(course, "_complete", return_value="A lesson [Page 1]"), \
         patch.object(course.onboarding, "start",
                      return_value={"reply": "What do you want to learn?", "done": False, "profile": {}}), \
         patch.object(course.onboarding, "reply",
                      return_value={"reply": "Thanks — I have enough.", "done": True,
                                    "profile": {"goals": ["build a model"]}}), \
         patch.object(course.onboarding, "build_plan", return_value=plan):
        document_id, chat_id = "c" * 64, "chat-12345"
        roadmap = course.read(document_id, chat_id)
        self.assertEqual(roadmap["onboarding"]["status"], "not_started")
        with self.assertRaises(ValueError):
            course.teach(document_id, chat_id, "a1")

        roadmap = course.onboarding_start(document_id, chat_id)
        self.assertEqual(roadmap["onboarding"]["status"], "in_progress")
        self.assertEqual(len(roadmap["onboarding"]["messages"]), 1)

        roadmap = course.onboarding_reply(document_id, chat_id, "I want to build a model")
        self.assertEqual(roadmap["onboarding"]["status"], "complete")
        self.assertEqual(roadmap["chapters"][0]["title"], "Goal phase")
        self.assertEqual(roadmap["chapters"][0]["atom_ids"], ["b1", "a1"])

        course.teach(document_id, chat_id, "b1")
        atom = next(item for item in course.read(document_id, chat_id)["atoms"]
                    if item["node_id"] == "b1")
        self.assertTrue(atom["lesson"])
        with self.assertRaises(ValueError):
            course.teach(document_id, chat_id, "a2")


if __name__ == "__main__":
    unittest.main()

"""Adaptive teaching integration checks for the course stage (offline)."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages import stage_02_03_course as course
from process.stages.stage_02_adaptive_teaching import teacher


QUESTIONS = [{"question": f"Question {i}", "options": {k: k for k in "ABCD"},
              "answer": "A", "explanation": "Because A", "origin": "book"} for i in range(5)]


def topic(node_id, title, chapter="Chapter 1"):
    return {"node_id": node_id, "title": title,
            "learning_objective": f"Understand {title}", "topic": chapter,
            "chunk_ids": [f"c-{node_id}"], "difficulty_weight": 3, "estimated_time_min": 5}


def graph_two_chapters():
    return {"course": "Example", "mode": "linear", "version": 7,
            "topics": [topic("a1", "One"), topic("a2", "Two"),
                       topic("b1", "Three", "Chapter 2")],
            "prerequisites": [{"prerequisite": "One", "topic": "Two",
                               "prerequisite_id": "a1", "dependent_id": "a2"}]}


def graph_one_chapter():
    return {"course": "Example", "mode": "linear", "version": 7,
            "topics": [topic("a1", "One"), topic("a2", "Two"), topic("a3", "Three")],
            "prerequisites": []}


def lesson_for(data):
    atom_ids = [item["node_id"] for item in data["atoms"]]
    return {
        "title": data.get("unit_title") or "Lesson",
        "depth": data.get("depth") or "standard",
        "introduction": "Introduction",
        "sections": [{"title": "Section", "atom_ids": atom_ids, "content": "Body",
                      "formulas": [], "examples": [], "source_refs": ["Page 1"]}],
        "worked_examples": ["Worked example"],
        "common_mistakes": ["Mistake"],
        "summary": ["Summary"],
        "key_takeaways": ["Takeaway"],
        "covered_atom_ids": atom_ids,
        "sources": [{"atom_id": atom_ids[0], "page": 1, "ref": "Page 1"}],
        "limitations": "",
    }


def make_complete(analysis=None, lesson=None, counters=None):
    counters = counters if counters is not None else {}

    def complete(system, user, limit):
        if "curriculum analyst" in system:
            counters["analysis"] = counters.get("analysis", 0) + 1
            return json.dumps(analysis or {})
        if "assessment agent" in system:
            return json.dumps({"questions": QUESTIONS[:3]})
        if "helping a learner" in system:
            return json.dumps({"introduction": "More detail", "key_points": ["Point"],
                               "example": "Example", "practice": "Practice", "answer": "Answer",
                               "source_refs": ["Page 1"], "limitations": ""})
        counters["lesson"] = counters.get("lesson", 0) + 1
        try:
            data = json.loads(user)
        except (ValueError, TypeError):
            return "A legacy lesson [Page 1]"
        if callable(lesson):
            return lesson(data)
        if lesson is not None:
            return lesson
        return json.dumps(lesson_for(data))

    return complete


def build_questions(source, book, complete, count, title):
    return [dict(item) for item in QUESTIONS[:count]]


class AdaptiveCourseTest(unittest.TestCase):
    def env(self, graph, complete, embeddings=None, source=None):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}))
        stack.enter_context(patch.object(course, "_load_graph", return_value=graph))
        stack.enter_context(patch.object(
            course, "_source",
            side_effect=source or (lambda document_id, item: f"[Page 1] Source for {item['title']}")))
        stack.enter_context(patch.object(course, "_chapter_source", return_value="[Page 1] Chapter"))
        stack.enter_context(patch.object(course, "_chapter_embeddings", return_value=embeddings))
        stack.enter_context(patch.object(course, "update_user_path"))
        stack.enter_context(patch.object(course, "_complete", side_effect=complete))
        stack.enter_context(patch.object(course.book_questions, "build_questions", side_effect=build_questions))
        return directory

    def test_single_atom_unit_teaches_and_exposes_lesson(self):
        self.env(graph_one_chapter(), make_complete())
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        chapter = roadmap["chapters"][0]
        self.assertEqual(len(chapter["units"]), 3)
        unit = chapter["units"][0]
        self.assertEqual(unit["atom_ids"], ["a1"])
        result = course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        taught = result["chapters"][0]["units"][0]
        self.assertEqual(taught["status"], "in_progress")
        self.assertEqual(taught["lesson"]["format"], "structured")
        self.assertEqual(result["atoms"][0]["status"], "taught")
        self.assertEqual(result["atoms"][0]["unit_id"], unit["unit_id"])

    def test_multi_atom_unit_fetches_all_sources_and_carries_atom_ids(self):
        analysis = {"groups": [{"title": "Pair", "atom_ids": ["a1", "a2"],
                                "rationale": "related"}]}
        seen = []

        def source(document_id, item):
            seen.append(item["node_id"])
            return f"[Page 1] Source for {item['title']}"

        self.env(graph_one_chapter(), make_complete(analysis=analysis), source=source)
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        unit = roadmap["chapters"][0]["units"][0]
        self.assertEqual(unit["atom_ids"], ["a1", "a2"])
        result = course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        lesson = result["chapters"][0]["units"][0]["lesson"]
        self.assertEqual(lesson["covered_atom_ids"], ["a1", "a2"])
        self.assertEqual(lesson["sections"][0]["atom_ids"], ["a1", "a2"])
        self.assertIn("a1", seen)
        self.assertIn("a2", seen)

    def test_invalid_lesson_json_falls_back_to_plain(self):
        self.env(graph_one_chapter(), make_complete(lesson="A plain explanation [Page 1]"))
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        unit = roadmap["chapters"][0]["units"][0]
        result = course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        lesson = result["chapters"][0]["units"][0]["lesson"]
        self.assertEqual(lesson["format"], "plain")
        self.assertIn("plain explanation", lesson["sections"][0]["content"])
        self.assertEqual(lesson["covered_atom_ids"], [])
        self.assertTrue(lesson["warnings"])

    def test_truncated_json_lesson_is_readable_and_cached_output_is_recovered(self):
        raw = ('{"unit_id":"unit_01_01","title":"Carbon uptake",'
               '"introduction":"Carbon enters leaves as CO₂.","sections":['
               '{"title":"Accounting","content":"Subtract release from fixation.",'
               '"formulas":["Net')
        self.env(graph_one_chapter(), make_complete(lesson=raw))
        document_id, chat_id = "d" * 64, "chat-12345"
        unit = course.teaching_plan(document_id, chat_id, "Chapter 1")["chapters"][0]["units"][0]
        result = course.teach_unit(document_id, chat_id, unit["unit_id"])
        lesson = result["chapters"][0]["units"][0]["lesson"]
        self.assertIn("Carbon enters leaves as CO₂.", lesson["markdown"])
        self.assertIn("Subtract release from fixation.", lesson["markdown"])
        self.assertIn("lesson was incomplete", lesson["markdown"])
        self.assertNotIn('"unit_id"', lesson["markdown"])

        state = json.loads(course._path(document_id, chat_id).read_text(encoding="utf-8"))
        cached = state["teaching_units"][unit["unit_id"]]["lesson"]
        cached["markdown"] = "# Lesson\n\n## Explanation\n\n" + raw
        cached["sections"][0]["content"] = cached["markdown"]
        course._save(document_id, chat_id, state)
        recovered = course.read(document_id, chat_id)["chapters"][0]["units"][0]["lesson"]
        self.assertIn("Subtract release from fixation.", recovered["markdown"])
        self.assertNotIn('"unit_id"', recovered["markdown"])

    def test_lesson_validation_rejects_bad_coverage(self):
        unit = {"unit_id": "unit_01_01", "atom_ids": ["a1", "a2"], "teaching_depth": "standard"}
        raw = json.dumps({"sections": [{"title": "S", "atom_ids": ["a1"], "content": "Body"}],
                          "introduction": "x", "summary": ["y"]})
        with self.assertRaises(teacher.LessonError):
            teacher.parse_lesson(raw, unit)

    def test_lesson_does_not_infer_coverage_from_missing_atom_ids(self):
        unit = {"unit_id": "unit_01_01", "atom_ids": ["a1"], "teaching_depth": "standard"}
        raw = json.dumps({"sections": [{"content": "An unrelated explanation."}]})
        with self.assertRaises(teacher.LessonError):
            teacher.parse_lesson(raw, unit)

    def test_unit_completes_only_when_all_atoms_pass(self):
        analysis = {"groups": [{"atom_ids": ["a1", "a2"], "rationale": "related"}]}
        self.env(graph_one_chapter(), make_complete(analysis=analysis))
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        unit = roadmap["chapters"][0]["units"][0]
        course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])

        test = course.test("d" * 64, "chat-12345", "a1")["atoms"][0]["test"]
        result = course.submit("d" * 64, "chat-12345", "a1", test["id"], ["A"] * 3)
        self.assertEqual(result["chapters"][0]["units"][0]["status"], "in_progress")

        test = course.test("d" * 64, "chat-12345", "a2")["atoms"][1]["test"]
        result = course.submit("d" * 64, "chat-12345", "a2", test["id"], ["B"] * 3)
        self.assertEqual(result["atoms"][1]["status"], "needs_review")
        self.assertEqual(result["chapters"][0]["units"][0]["status"], "in_progress")

        test = course.test("d" * 64, "chat-12345", "a2")["atoms"][1]["test"]
        result = course.submit("d" * 64, "chat-12345", "a2", test["id"], ["A"] * 3)
        self.assertEqual(result["chapters"][0]["units"][0]["status"], "complete")

    def test_independent_atom_scores_keep_unit_in_progress(self):
        analysis = {"groups": [{"atom_ids": ["a1", "a2", "a3"], "rationale": "related"}]}
        self.env(graph_one_chapter(), make_complete(analysis=analysis))
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        unit = roadmap["chapters"][0]["units"][0]
        self.assertEqual(unit["atom_ids"], ["a1", "a2", "a3"])
        course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        for node_id, answers in (("a1", ["A"] * 3), ("a2", ["A", "B", "B"]), ("a3", ["A"] * 3)):
            test = next(atom for atom in course.test("d" * 64, "chat-12345", node_id)["atoms"]
                        if atom["node_id"] == node_id)["test"]
            result = course.submit("d" * 64, "chat-12345", node_id, test["id"], answers)
        self.assertEqual(result["chapters"][0]["units"][0]["status"], "in_progress")
        self.assertEqual([atom["score"] for atom in result["atoms"]], [100, 33, 100])

    def test_chapter_quiz_and_final_quiz_remain_intact(self):
        self.env(graph_one_chapter(), make_complete())
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        for unit in roadmap["chapters"][0]["units"]:
            course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        for node_id in ("a1", "a2", "a3"):
            test = next(atom for atom in course.test("d" * 64, "chat-12345", node_id)["atoms"]
                        if atom["node_id"] == node_id)["test"]
            course.submit("d" * 64, "chat-12345", node_id, test["id"], ["A"] * 3)
        roadmap = course.read("d" * 64, "chat-12345")
        self.assertTrue(roadmap["chapters"][0]["complete"])
        quiz = course.chapter_quiz("d" * 64, "chat-12345", "Chapter 1")["chapters"][0]["quiz"]
        result = course.chapter_submit("d" * 64, "chat-12345", "Chapter 1",
                                       quiz["id"], ["A"] * len(quiz["questions"]))
        self.assertTrue(result["chapters"][0]["quiz_complete"])
        self.assertTrue(result["ready_for_final"])

    def test_legacy_teach_resolves_to_unit_and_caches(self):
        counters = {}
        self.env(graph_one_chapter(), make_complete(counters=counters))
        result = course.teach("d" * 64, "chat-12345", "a1")
        atom = result["atoms"][0]
        self.assertTrue(atom["unit_id"])
        self.assertTrue(atom["lesson"])
        self.assertEqual(counters["lesson"], 1)
        course.teach("d" * 64, "chat-12345", "a1")
        self.assertEqual(counters["lesson"], 1)

    def test_repeated_teach_unit_does_not_call_llm_again(self):
        counters = {}
        self.env(graph_one_chapter(), make_complete(counters=counters))
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        unit = roadmap["chapters"][0]["units"][0]
        course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        self.assertEqual(counters["lesson"], 1)

    def test_expand_atom_helps_weak_atoms_only(self):
        self.env(graph_one_chapter(), make_complete())
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        course.teach_unit("d" * 64, "chat-12345", roadmap["chapters"][0]["units"][0]["unit_id"])
        test = course.test("d" * 64, "chat-12345", "a1")["atoms"][0]["test"]
        course.submit("d" * 64, "chat-12345", "a1", test["id"], ["B"] * 3)
        result = course.expand_atom("d" * 64, "chat-12345", "a1", "review")
        self.assertTrue(result["atoms"][0]["expansion"])
        self.assertIsNone(result["atoms"][1]["expansion"])
        with self.assertRaises(ValueError):
            course.expand_atom("d" * 64, "chat-12345", "a2")

    def test_legacy_course_json_migrates_without_reset(self):
        directory = self.env(graph_one_chapter(), make_complete())
        path = Path(directory) / ".agent_chats" / "chat-12345" / "documents" / ("e" * 64) / "course.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({
            "opening_complete": True, "final_complete": False,
            "chapters": {}, "atoms": {"a1": {"status": "complete", "attempts": 2,
                                             "lesson": "Old lesson", "score": 100, "test": None}},
        }), encoding="utf-8")
        roadmap = course.read("e" * 64, "chat-12345")
        self.assertEqual(roadmap["atoms"][0]["status"], "complete")
        self.assertEqual(roadmap["atoms"][0]["lesson"], "Old lesson")
        self.assertEqual(roadmap["chapters"][0]["units"], None)
        self.assertEqual(roadmap["progress"]["units_total"], None)

    def test_plan_reuse_makes_one_analysis_call(self):
        counters = {}
        self.env(graph_one_chapter(), make_complete(counters=counters))
        course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        self.assertEqual(counters["analysis"], 1)

    def test_rebuild_is_blocked_once_started(self):
        self.env(graph_one_chapter(), make_complete())
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        course.teach_unit("d" * 64, "chat-12345", roadmap["chapters"][0]["units"][0]["unit_id"])
        with self.assertRaises(ValueError):
            course.teaching_plan("d" * 64, "chat-12345", "Chapter 1", force=True)

    def test_disabled_mode_uses_legacy_teaching(self):
        self.env(graph_one_chapter(), make_complete())
        with patch.object(course, "_adaptive", return_value=False):
            result = course.teach("d" * 64, "chat-12345", "a1")
        self.assertIsInstance(result["atoms"][0]["lesson"], str)
        self.assertIsNone(result["atoms"][0]["unit_id"])
        self.assertFalse(result["adaptive"]["enabled"])

    def test_teach_unit_rejects_unknown_unit(self):
        self.env(graph_one_chapter(), make_complete())
        course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        with self.assertRaises(ValueError):
            course.teach_unit("d" * 64, "chat-12345", "unit_99_99", "Chapter 1")

    def test_personalized_plan_excludes_atoms_outside_it(self):
        graph = {"course": "Example", "mode": "knowledge_graph", "version": 7,
                 "topics": [topic("a1", "One"), topic("a2", "Two")], "prerequisites": []}
        plan = {"chapters": [{"title": "Goal phase", "atom_ids": ["a1"], "why": "goal"}]}
        self.env(graph, make_complete())
        with patch.object(course.onboarding, "start", return_value={"reply": "q", "done": False, "profile": {}}), \
             patch.object(course.onboarding, "reply", return_value={"reply": "ok", "done": True,
                                                                    "profile": {"goals": ["goal"]}}), \
             patch.object(course.onboarding, "build_plan", return_value=plan):
            course.onboarding_start("d" * 64, "chat-12345")
            course.onboarding_reply("d" * 64, "chat-12345", "goal")
        with self.assertRaises(ValueError):
            course.teach("d" * 64, "chat-12345", "a2")

    def test_knowledge_graph_hides_edges_until_onboarding_completes(self):
        graph = {
            "course": "Example", "mode": "knowledge_graph", "version": 7,
            "topics": [topic("a1", "One"), topic("a2", "Two"), topic("b1", "Three", "Chapter 2")],
            "prerequisites": [],
            "candidate_prerequisites": [
                {"prerequisite": "One", "topic": "Two",
                 "prerequisite_id": "a1", "dependent_id": "a2"},
                {"prerequisite": "Two", "topic": "Three",
                 "prerequisite_id": "a2", "dependent_id": "b1"},
            ],
        }
        plan = {"chapters": [{"title": "Goal phase", "atom_ids": ["a1", "a2"], "why": "goal"}],
                "edges": [{"prerequisite_id": "a1", "dependent_id": "a2"}], "skipped": []}
        self.env(graph, make_complete())
        before = course.read("d" * 64, "chat-12345")
        self.assertTrue(all(not atom["prerequisites"] for atom in before["atoms"]))
        with patch.object(course.onboarding, "start", return_value={"reply": "q", "done": False, "profile": {}}), \
             patch.object(course.onboarding, "reply", return_value={"reply": "ok", "done": True,
                                                                    "profile": {"goals": ["goal"]}}), \
             patch.object(course.onboarding, "build_plan", return_value=plan):
            course.onboarding_start("d" * 64, "chat-12345")
            after = course.onboarding_reply("d" * 64, "chat-12345", "goal")
        by_id = {atom["node_id"]: atom for atom in after["atoms"]}
        self.assertEqual(by_id["a2"]["prerequisites"], ["One"])
        self.assertEqual(by_id["a1"]["dependents"], ["Two"])
        self.assertNotIn("b1", by_id)

    def test_onboarding_excerpts_returns_empty_when_chunks_unavailable(self):
        graph = {"document_id": "d" * 64, "topics": [topic("a1", "One")]}
        with patch.object(course, "_fetch_chunks", side_effect=RuntimeError("no store")):
            self.assertEqual(course._onboarding_excerpts(graph), [])

    def test_onboarding_excerpts_fetches_pdf_passages(self):
        graph = {"document_id": "d" * 64, "topics": [topic("a1", "One")]}
        with patch.object(course, "_fetch_chunks",
                          return_value=[{"chunk_id": "c-a1", "page": 1, "text": "x"}]) as fetch:
            excerpts = course._onboarding_excerpts(graph)
        fetch.assert_called_once_with("d" * 64, ["c-a1"])
        self.assertEqual(excerpts[0]["page"], 1)

    def test_onboarding_reply_summarizes_when_the_model_omits_the_profile(self):
        graph = {"course": "Example", "mode": "knowledge_graph", "version": 7,
                 "topics": [topic("a1", "One"), topic("a2", "Two")], "prerequisites": [],
                 "candidate_prerequisites": [
                     {"prerequisite": "One", "topic": "Two",
                      "prerequisite_id": "a1", "dependent_id": "a2"}]}
        plan = {"chapters": [{"title": "Goal phase", "atom_ids": ["a1", "a2"], "why": "goal"}],
                "edges": [{"prerequisite_id": "a1", "dependent_id": "a2"}], "skipped": []}
        self.env(graph, make_complete())
        with patch.object(course.onboarding, "start", return_value={"reply": "q", "done": False, "profile": {}}), \
             patch.object(course.onboarding, "reply", return_value={"reply": "ok", "done": True, "profile": {}}), \
             patch.object(course.onboarding, "summarize",
                          return_value={"goals": ["implement Adam"], "topics": ["Two"]}) as summarize, \
             patch.object(course.onboarding, "build_plan", return_value=plan) as build:
            course.onboarding_start("d" * 64, "chat-12345")
            result = course.onboarding_reply("d" * 64, "chat-12345", "I want to implement Adam")
        summarize.assert_called_once()
        build.assert_called_once()
        self.assertEqual(build.call_args[0][1]["goals"], ["implement Adam"])
        self.assertEqual(result["onboarding"]["status"], "complete")

    def test_onboarding_reply_keeps_an_inline_profile_without_summarizing(self):
        graph = {"course": "Example", "mode": "knowledge_graph", "version": 7,
                 "topics": [topic("a1", "One")], "prerequisites": []}
        self.env(graph, make_complete())
        with patch.object(course.onboarding, "start", return_value={"reply": "q", "done": False, "profile": {}}), \
             patch.object(course.onboarding, "reply",
                          return_value={"reply": "ok", "done": True,
                                        "profile": {"goals": ["learn One"]}}), \
             patch.object(course.onboarding, "summarize") as summarize, \
             patch.object(course.onboarding, "build_plan", return_value={"chapters": [], "edges": [], "skipped": []}):
            course.onboarding_start("d" * 64, "chat-12345")
            course.onboarding_reply("d" * 64, "chat-12345", "learn One")
        summarize.assert_not_called()

    def test_full_linear_flow_across_two_chapters(self):
        self.env(graph_two_chapters(), make_complete())
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        for unit in roadmap["chapters"][0]["units"]:
            course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        for node_id in ("a1", "a2"):
            test = next(atom for atom in course.test("d" * 64, "chat-12345", node_id)["atoms"]
                        if atom["node_id"] == node_id)["test"]
            course.submit("d" * 64, "chat-12345", node_id, test["id"], ["A"] * 3)
        quiz = course.chapter_quiz("d" * 64, "chat-12345", "Chapter 1")["chapters"][0]["quiz"]
        course.chapter_submit("d" * 64, "chat-12345", "Chapter 1", quiz["id"], ["A"] * len(quiz["questions"]))
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 2")
        self.assertTrue(roadmap["chapters"][1]["unlocked"])
        unit = roadmap["chapters"][1]["units"][0]
        result = course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        self.assertEqual(result["progress"]["units_total"], 3)
        self.assertEqual(result["progress"]["units_complete"], 2)


if __name__ == "__main__":
    unittest.main()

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

from process.stages.stage_02_adaptive_teaching import course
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
        if "Lesson coverage verifier" in system:
            return json.dumps({"assessments": [{"atom_id": item["atom_id"], "explains": True, "grounded": True}
                                              for item in json.loads(user)["atoms"]]})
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

    def test_interactive_session_resumes_and_waits_for_answers(self):
        base_complete = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                return json.dumps({"verdict": "incorrect", "confidence": 0.8, "misconception_id": None,
                                   "feedback": "Consider the relationship.", "follow_up": "What changes?"})
            return base_complete(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        result = course.interactive_action(document, chat, unit_id, "start", "en")
        session = result["chapters"][0]["units"][0]["interactive"]
        self.assertEqual(session["status"], "waiting_for_answer")
        self.assertNotIn("expected_reasoning", session)
        request = {"session_id": session["session_id"], "question_id": session["question_id"],
                   "revision": session["revision"], "submission_id": "submission-1"}
        with self.assertRaises(ValueError):
            course.interactive_action(document, chat, unit_id, "continue", **request)
        course.interactive_action(document, chat, unit_id, "answer", answer="I don't know", **request)
        resumed = course.read(document, chat)["chapters"][0]["units"][0]["interactive"]
        self.assertEqual(resumed["status"], "waiting_for_answer")
        self.assertEqual(resumed["hint"], "What changes?")

    def test_cross_language_start_preserves_existing_lesson_and_pending_test(self):
        from knowledge_graph.language import set_document_language
        base_complete = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "چرا؟", "expected_reasoning": "Because", "misconceptions": []})
            return base_complete(system, user, limit)
        self.env(graph_one_chapter(), complete)
        self.addCleanup(set_document_language, None)
        set_document_language("en")
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        course.teach_unit(document, chat, unit_id)
        course.test(document, chat, "a1")
        before = course._state(document, chat, graph_one_chapter())
        result = course.interactive_action(document, chat, unit_id, "start", "fa")
        after = course._state(document, chat, graph_one_chapter())
        self.assertEqual(after["atoms"]["a1"]["test"], before["atoms"]["a1"]["test"])
        self.assertEqual(after["teaching_units"][unit_id]["lesson"], before["teaching_units"][unit_id]["lesson"])
        self.assertEqual(after["teaching_units"][unit_id]["interactive_lesson"]["teaching_language"], "fa")
        self.assertEqual(result["chapters"][0]["units"][0]["interactive"]["language"], "fa")
        with self.assertRaisesRegex(ValueError, "cannot be changed"):
            course.interactive_action(document, chat, unit_id, "answer", "en", "answer")

    def test_interactive_retries_conflicts_and_lesson_rework(self):
        calls = {"diagnosis": 0}
        base = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                calls["diagnosis"] += 1
                return json.dumps({"verdict": "incorrect", "confidence": 0.8, "misconception_id": None,
                                   "feedback": "Consider this.", "follow_up": "Why?"})
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        started = course.interactive_action(document, chat, unit_id, "start", "en")
        session = started["chapters"][0]["units"][0]["interactive"]
        request = {"session_id": session["session_id"], "question_id": session["question_id"],
                   "revision": session["revision"], "submission_id": "submission-1"}
        first = course.interactive_action(document, chat, unit_id, "answer", answer="wrong", **request)
        retried = course.interactive_action(document, chat, unit_id, "answer", answer="wrong", **request)
        self.assertEqual(first["chapters"][0]["units"][0]["interactive"], retried["chapters"][0]["units"][0]["interactive"])
        self.assertEqual(calls["diagnosis"], 1)
        with self.assertRaises(course.InteractiveConflict):
            course.interactive_action(document, chat, unit_id, "answer", answer="different", **request)
        with self.assertRaises(course.InteractiveConflict):
            course.interactive_action(document, chat, unit_id, "continue", **{**request, "submission_id": "submission-2"})
        with self.assertRaisesRegex(ValueError, "cannot be regenerated"):
            course.teach_unit(document, chat, unit_id, force=True)
        state = course._state(document, chat, graph_one_chapter())
        self.assertEqual(len(state["teaching_units"][unit_id]["interactive"]["history"]), 1)

    def test_receipts_are_retained_and_capacity_fails_closed(self):
        base = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                return json.dumps({"verdict": "incorrect", "confidence": 0.8, "misconception_id": None,
                                   "feedback": "Consider this.", "follow_up": "Why?"})
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        session = course.interactive_action(document, chat, unit_id, "start", "en")["chapters"][0]["units"][0]["interactive"]
        first = {"session_id": session["session_id"], "question_id": session["question_id"],
                 "revision": session["revision"], "submission_id": "first-request"}
        with patch.object(course, "_MAX_INTERACTIVE_RECEIPTS", 2):
            original = course.interactive_action(document, chat, unit_id, "answer", answer="wrong", **first)
            current = original["chapters"][0]["units"][0]["interactive"]
            second = {**first, "revision": current["revision"], "submission_id": "second-request"}
            course.interactive_action(document, chat, unit_id, "answer", answer="wrong again", **second)
            retried = course.interactive_action(document, chat, unit_id, "answer", answer="wrong", **first)
            self.assertEqual(retried["interactive_receipt"], original["interactive_receipt"])
            with self.assertRaisesRegex(course.InteractiveConflict, "history limit"):
                course.interactive_action(document, chat, unit_id, "answer", answer="another",
                    **{**first, "revision": current["revision"] + 1, "submission_id": "third-request"})
            state = course._state(document, chat, graph_one_chapter())["teaching_units"][unit_id]["interactive"]
            self.assertEqual(len(state["processed_submissions"]), 2)
            self.assertEqual(len(state["history"]), 2)

    def test_receipt_remains_available_beyond_previous_100_entry_window(self):
        session = {"session_id": "session-1", "revision": 200, "question": {"id": "question-1"},
                   "processed_submissions": [{"id": "old-request", "fingerprint": "old-fingerprint", "result": {"revision": 2}}]
                   + [{"id": f"request-{number}", "fingerprint": "other"} for number in range(120)]}
        with patch.object(course.hashlib, "sha256") as digest:
            digest.return_value.hexdigest.return_value = "old-fingerprint"
            receipt = course._check_interactive_request(session, "answer", "wrong", "session-1", "question-1", 1, "old-request")
        self.assertEqual(receipt["result"], {"revision": 2})

    def test_failed_initial_question_does_not_save_lesson(self):
        base = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return "invalid"
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        before = course._path(document, chat).read_bytes()
        with self.assertRaises(ValueError):
            course.interactive_action(document, chat, unit_id, "start", "en")
        self.assertEqual(course._path(document, chat).read_bytes(), before)

    def test_legacy_session_and_invalid_diagnosis_preserve_state(self):
        base = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                return "invalid"
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        course.interactive_action(document, chat, unit_id, "start", "en")
        state = course._state(document, chat, graph_one_chapter())
        session = state["teaching_units"][unit_id]["interactive"]
        for key in ("session_id", "revision", "processed_submissions", "lesson_version"):
            session.pop(key, None)
        session["question"].pop("id", None)
        course._save(document, chat, state)
        before = course._path(document, chat).read_bytes()
        public = course.read(document, chat)["chapters"][0]["units"][0]["interactive"]
        self.assertEqual(public["revision"], 0)
        self.assertTrue(public["session_id"].startswith("legacy-"))
        with self.assertRaises(ValueError):
            course.interactive_action(document, chat, unit_id, "answer", answer="test",
                session_id=public["session_id"], question_id=public["question_id"],
                revision=0, submission_id="legacy-request")
        self.assertEqual(course._path(document, chat).read_bytes(), before)
        valid = json.dumps({"verdict": "correct", "confidence": 0.9, "misconception_id": None,
                            "feedback": "Good", "follow_up": ""})
        with patch.object(course, "_complete", return_value=valid):
            result = course.interactive_action(document, chat, unit_id, "answer", answer="test",
                session_id=public["session_id"], question_id=public["question_id"],
                revision=0, submission_id="legacy-request")
        ready = result["chapters"][0]["units"][0]["interactive"]
        self.assertEqual(ready["revision"], 1)
        request = {"session_id": ready["session_id"], "question_id": ready["question_id"],
                   "revision": 1, "submission_id": "continue-request"}
        completed = course.interactive_action(document, chat, unit_id, "continue", **request)
        self.assertEqual(completed["chapters"][0]["units"][0]["interactive"]["status"], "completed")
        self.assertEqual(completed["chapters"][0]["units"][0]["status"], "complete")
        self.assertEqual(completed["atoms"][0]["status"], "complete")
        self.assertFalse(completed["atoms"][1]["locked"])
        self.assertEqual(course.read(document, chat)["atoms"][0]["status"], "complete")
        retried = course.interactive_action(document, chat, unit_id, "continue", **request)
        self.assertEqual(retried["chapters"][0]["units"][0]["interactive"]["revision"], 2)
        legacy = course._state(document, chat, graph_one_chapter())
        legacy["atoms"]["a1"]["status"] = "taught"
        legacy["atoms"]["a1"].pop("completion_source", None)
        legacy["teaching_units"][unit_id]["status"] = "in_progress"
        course._save(document, chat, legacy)
        restored = course.read(document, chat)
        self.assertEqual(restored["atoms"][0]["status"], "complete")
        self.assertEqual(restored["chapters"][0]["units"][0]["status"], "complete")

    def test_failed_standard_test_keeps_next_unit_locked_until_retest_passes(self):
        self.env(graph_one_chapter(), make_complete())
        document, chat = "d" * 64, "chat-12345"
        roadmap = course.teaching_plan(document, chat, "Chapter 1")
        first, second = roadmap["chapters"][0]["units"][:2]
        course.teach_unit(document, chat, first["unit_id"])
        test = course.test(document, chat, "a1")["atoms"][0]["test"]
        failed = course.submit(document, chat, "a1", test["id"], ["B"] * 3)
        self.assertEqual(failed["atoms"][0]["status"], "taught")
        self.assertTrue(failed["atoms"][1]["locked"])
        with self.assertRaisesRegex(ValueError, "previous teaching unit"):
            course.teach_unit(document, chat, second["unit_id"])
        test = course.test(document, chat, "a1")["atoms"][0]["test"]
        passed = course.submit(document, chat, "a1", test["id"], ["A"] * 3)
        self.assertEqual(passed["atoms"][0]["status"], "taught")
        self.assertTrue(passed["atoms"][1]["locked"])
        test = course.unit_test(document, chat, first["unit_id"])["chapters"][0]["units"][0]["assessment"]
        passed = course.unit_submit(document, chat, first["unit_id"], test["id"], ["A"] * len(test["questions"]))
        self.assertFalse(passed["atoms"][1]["locked"])
        course.teach_unit(document, chat, second["unit_id"])

    def test_interactive_units_skip_unit_tests_but_require_chapter_test(self):
        base = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                return json.dumps({"verdict": "correct", "confidence": 0.9, "misconception_id": None,
                                   "feedback": "Good", "follow_up": ""})
            return base(system, user, limit)
        self.env(graph_two_chapters(), complete)
        document, chat = "d" * 64, "chat-12345"
        roadmap = course.teaching_plan(document, chat, "Chapter 1")
        for unit in roadmap["chapters"][0]["units"]:
            unit_id = unit["unit_id"]
            started = course.interactive_action(document, chat, unit_id, "start", "en")
            session = next(item for item in started["chapters"][0]["units"] if item["unit_id"] == unit_id)["interactive"]
            with self.assertRaisesRegex(ValueError, "unavailable for interactive lessons"):
                course.unit_test(document, chat, unit_id)
            with self.assertRaisesRegex(ValueError, "unavailable for interactive lessons"):
                course.unit_submit(document, chat, unit_id, "old-test", ["A"])
            request = {"session_id": session["session_id"], "question_id": session["question_id"],
                       "revision": session["revision"], "submission_id": "answer-request"}
            answered = course.interactive_action(document, chat, unit_id, "answer", answer="Because", **request)
            ready = next(item for item in answered["chapters"][0]["units"] if item["unit_id"] == unit_id)["interactive"]
            request = {"session_id": ready["session_id"], "question_id": ready["question_id"],
                       "revision": ready["revision"], "submission_id": "continue-request"}
            roadmap = course.interactive_action(document, chat, unit_id, "continue", **request)
            with self.assertRaisesRegex(ValueError, "unavailable for interactive lessons"):
                course.unit_test(document, chat, unit_id)
        self.assertTrue(roadmap["chapters"][0]["complete"])
        self.assertTrue(roadmap["chapters"][0]["quiz_required"])
        self.assertFalse(roadmap["chapters"][0]["quiz_complete"])
        self.assertFalse(roadmap["chapters"][1]["unlocked"])
        self.assertFalse(course.read(document, chat)["chapters"][1]["unlocked"])

    def test_interactive_completion_marks_all_atoms_in_grouped_unit(self):
        base = make_complete(analysis={"groups": [{"atom_ids": ["a1", "a2"], "rationale": "related"}]})
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                return json.dumps({"verdict": "correct", "confidence": 0.9, "misconception_id": None,
                                   "feedback": "Good", "follow_up": ""})
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]
        self.assertEqual(unit["atom_ids"], ["a1", "a2"])
        session = course.interactive_action(document, chat, unit["unit_id"], "start", "en")["chapters"][0]["units"][0]["interactive"]
        request = {"session_id": session["session_id"], "question_id": session["question_id"],
                   "revision": session["revision"], "submission_id": "answer-request"}
        ready = course.interactive_action(document, chat, unit["unit_id"], "answer", answer="Because", **request)["chapters"][0]["units"][0]["interactive"]
        request = {"session_id": ready["session_id"], "question_id": ready["question_id"],
                   "revision": ready["revision"], "submission_id": "continue-request"}
        result = course.interactive_action(document, chat, unit["unit_id"], "continue", **request)
        self.assertEqual([atom["status"] for atom in result["atoms"][:2]], ["complete", "complete"])
        self.assertFalse(result["atoms"][2]["locked"])

    def test_answer_and_continue_race_across_processes(self):
        import multiprocessing
        base = make_complete()
        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                return json.dumps({"verdict": "correct", "confidence": 0.9, "misconception_id": None,
                                   "feedback": "Good", "follow_up": ""})
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        started = course.interactive_action(document, chat, unit_id, "start", "en")
        session = started["chapters"][0]["units"][0]["interactive"]
        ctx = multiprocessing.get_context("fork")
        begin, results = ctx.Event(), ctx.Queue()
        def run(action):
            begin.wait(5)
            try:
                course.interactive_action(document, chat, unit_id, action, answer="answer" if action == "answer" else "",
                    session_id=session["session_id"], question_id=session["question_id"], revision=session["revision"],
                    submission_id="request-" + action)
                results.put((action, "ok"))
            except ValueError:
                results.put((action, "rejected"))
        workers = [ctx.Process(target=run, args=(action,)) for action in ("answer", "continue")]
        for worker in workers:
            worker.start()
        begin.set()
        for worker in workers:
            worker.join(10)
            self.assertEqual(worker.exitcode, 0)
        self.assertEqual(dict(results.get(timeout=1) for _ in workers), {"answer": "ok", "continue": "rejected"})
        resumed = course.read(document, chat)["chapters"][0]["units"][0]["interactive"]
        self.assertEqual(resumed["status"], "ready_to_continue")

    def test_simultaneous_answers_commit_only_once(self):
        import multiprocessing
        ctx = multiprocessing.get_context("fork")
        analyses = ctx.Barrier(2)
        base = make_complete()

        def complete(system, user, limit):
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "Why?", "expected_reasoning": "Because", "misconceptions": []})
            if "Interactive diagnosis prompt" in system:
                analyses.wait(timeout=5)
                return json.dumps({"verdict": "correct", "confidence": 0.9, "misconception_id": None,
                                   "feedback": "Good", "follow_up": ""})
            return base(system, user, limit)

        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        session = course.interactive_action(document, chat, unit_id, "start", "en")["chapters"][0]["units"][0]["interactive"]
        results = ctx.Queue()

        def answer(number):
            try:
                course.interactive_action(document, chat, unit_id, "answer", answer="answer",
                    session_id=session["session_id"], question_id=session["question_id"],
                    revision=session["revision"], submission_id=f"answer-request-{number}")
                results.put("ok")
            except course.InteractiveConflict:
                results.put("conflict")

        workers = [ctx.Process(target=answer, args=(number,)) for number in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(10)
            self.assertEqual(worker.exitcode, 0)
        self.assertCountEqual([results.get(timeout=1) for _ in workers], ["ok", "conflict"])
        stored = course._state(document, chat, graph_one_chapter())["teaching_units"][unit_id]["interactive"]
        self.assertEqual(stored["revision"], session["revision"] + 1)
        self.assertEqual(len(stored["processed_submissions"]), 1)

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
        self.assertIn("plain explanation", lesson["raw_draft"])
        self.assertEqual(lesson["covered_atom_ids"], [])
        self.assertTrue(lesson["warnings"])
        self.assertFalse(lesson["validated"])
        self.assertEqual(result["atoms"][0]["status"], "not_started")
        self.assertEqual(result["chapters"][0]["units"][0]["status"], "not_started")

    def test_title_only_is_not_substantive_but_short_explanation_can_pass(self):
        unit = {"unit_id": "unit", "title": "Variance", "atom_ids": ["a1"],
                "learning_objectives": ["Explain variance"], "teaching_depth": "brief"}
        raw = {"sections": [{"title": "Variance", "atom_ids": ["a1"], "content": "Variance", "source_refs": ["Page 2"]}]}
        with self.assertRaises(teacher.LessonError):
            teacher.parse_lesson(json.dumps(raw), unit)
        raw["sections"][0]["content"] = "Variance. Variance"
        with self.assertRaises(teacher.LessonError):
            teacher.parse_lesson(json.dumps(raw), unit)
        raw["sections"][0]["content"] = "Variance measures spread around the mean."
        lesson, _ = teacher.parse_lesson(json.dumps(raw), unit)
        sources = [{"node_id": "a1", "title": "Variance", "objective": "Explain variance",
                    "source": "[Page 2] Variance measures spread around the mean.", "pages": ["2"]}]
        teacher.validate_grounded_coverage(lesson, unit, sources,
            lambda *args: json.dumps({"assessments": [{"atom_id": "a1", "explains": True, "grounded": True}]}))
        self.assertTrue(lesson["validated"])
        self.assertEqual(lesson["provenance"], "source_grounded")
        raw["sections"][0]["source_refs"] = ["Page 99"]
        unsupported, _ = teacher.parse_lesson(json.dumps(raw), unit)
        teacher.validate_grounded_coverage(unsupported, unit, sources,
            lambda *args: self.fail("invented page must be rejected before model validation"))
        self.assertFalse(unsupported["validated"])
        raw["sections"][0]["source_refs"] = ["Page 2"]
        raw["sources"] = [{"page": 99, "ref": "Page 99"}]
        unsupported, _ = teacher.parse_lesson(json.dumps(raw), unit)
        teacher.validate_grounded_coverage(unsupported, unit, sources,
            lambda *args: self.fail("invented unscoped page must be rejected"))
        self.assertFalse(unsupported["validated"])

    def test_partial_coverage_only_advances_verified_atoms(self):
        analysis = {"groups": [{"title": "Pair", "atom_ids": ["a1", "a2"], "rationale": "related"}]}
        base = make_complete(analysis=analysis)
        def complete(system, user, limit):
            if "Lesson coverage verifier" in system:
                return json.dumps({"assessments": [{"atom_id": item["atom_id"], "explains": item["atom_id"] == "a1", "grounded": True}
                                                   for item in json.loads(user)["atoms"]]})
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        result = course.teach_unit(document, chat, unit_id)
        unit = result["chapters"][0]["units"][0]
        statuses = {atom["node_id"]: atom["status"] for atom in result["atoms"]}
        self.assertEqual(statuses["a1"], "taught")
        self.assertEqual(statuses["a2"], "not_started")
        self.assertEqual(unit["status"], "in_progress")
        self.assertFalse(unit["lesson"]["validated"])
        self.assertEqual(unit["lesson"]["covered_atom_ids"], ["a1"])
        self.assertEqual(result["progress"]["units_complete"], 0)
        self.assertEqual(result["progress"]["atoms_complete"], 0)
        with self.assertRaises(ValueError):
            course.test(document, chat, "a2")

    def test_coverage_verifier_failure_preserves_unverified_draft(self):
        base = make_complete()
        def complete(system, user, limit):
            if "Lesson coverage verifier" in system:
                return "invalid"
            return base(system, user, limit)
        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        result = course.teach_unit(document, chat, unit_id)
        unit = result["chapters"][0]["units"][0]
        self.assertFalse(unit["lesson"]["validated"])
        self.assertTrue(unit["lesson"]["warnings"])
        self.assertEqual(result["atoms"][0]["status"], "not_started")
        self.assertEqual(unit["status"], "not_started")

    def test_graph_metadata_and_legacy_chunks_are_not_textbook_sources(self):
        from knowledge_graph.sources import chunk_store
        with patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": str(Path(__file__).resolve().parents[4])}):
            from workers.import_graph import normalize, _metadata_chunks
        from tutor.agent_tools import _fetch_chunks
        from tutor import agent_tools
        import csv
        document = "d" * 64
        atoms, _, _ = normalize([{"title": "Variance", "learning_objective": "Variance",
                                  "source_ref": ["original-ref"]}], [])
        self.assertEqual(atoms[0]["source_chunk_ids"], ["original-ref"])
        chunk_id = document[:16] + "_graph_1"
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"CHUNK_STORE_DIR": directory}):
            chunk_store.clear_cache()
            chunk_store.save_chunks(document, _metadata_chunks(atoms, [chunk_id]))
            row = chunk_store.fetch(document, [chunk_id])[0]
            self.assertEqual(row["provenance"], "graph_metadata")
            self.assertIsNone(row["page_number"])
            topic = {"title": "Variance", "chunk_ids": [chunk_id]}
            with patch.object(course, "_fetch_chunks", side_effect=_fetch_chunks), patch.object(course, "_search_chunks", return_value=[]) as search:
                self.assertEqual(course._source(document, topic), "")
                self.assertEqual(course._onboarding_excerpts({"document_id": document, "topics": [topic]}), [])
                search.assert_called_once_with(document, "Variance", 5)
            with patch.object(agent_tools, "allowed_tools", return_value=["read_db"]), \
                 patch.object(agent_tools, "authorize_document"):
                self.assertEqual(agent_tools.dispatch_tool("read_db", {"chunk_ids": [chunk_id]}, document), [])
            with chunk_store.chunk_path(document).open("w", newline="", encoding="utf8") as stream:
                writer = csv.DictWriter(stream, fieldnames=["chunk_id", "page_number", "content"])
                writer.writeheader()
                writer.writerow({"chunk_id": chunk_id, "page_number": "1", "content": "Variance. Variance"})
                writer.writerow({"chunk_id": "unknown-id", "page_number": "1", "content": "Unknown"})
            chunk_store.clear_cache()
            legacy = chunk_store.load_chunks(document)
            self.assertEqual([row["provenance"] for row in legacy], ["graph_metadata", "unknown"])
            self.assertIsNone(legacy[0]["page_number"])
            self.assertEqual(chunk_store.document_text(document)[0], "")
            chunk_store.clear_cache()

    def test_legacy_pdf_chunk_identity_retains_document_provenance(self):
        from knowledge_graph.sources import chunk_store
        import csv
        document = "d" * 64
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"CHUNK_STORE_DIR": directory}):
            chunk_store.clear_cache()
            with chunk_store.chunk_path(document).open("w", newline="", encoding="utf8") as stream:
                writer = csv.DictWriter(stream, fieldnames=["chunk_id", "page_number", "content"])
                writer.writeheader()
                writer.writerow({"chunk_id": document[:16] + "_p3_c1", "page_number": "3", "content": "Document text."})
            row = chunk_store.load_chunks(document)[0]
            self.assertEqual(row["provenance"], "document")
            self.assertEqual(row["page_number"], 3)
            self.assertIn("Document text.", chunk_store.document_text(document)[0])
            chunk_store.clear_cache()

    def test_genuine_document_source_retains_page_and_content(self):
        from knowledge_graph.sources import chunk_store
        from tutor.agent_tools import _fetch_chunks
        document = "d" * 64
        chunk_id = document[:16] + "_p3_c1"
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"CHUNK_STORE_DIR": directory}):
            chunk_store.clear_cache()
            chunk_store.save_chunks(document, [{"chunk_id": chunk_id, "page_number": 3,
                                                "content": "Variance measures spread.", "provenance": "document"}])
            with patch.object(course, "_fetch_chunks", side_effect=_fetch_chunks):
                self.assertEqual(course._source(document, {"title": "Variance", "chunk_ids": [chunk_id]}),
                                 "[Page 3] Variance measures spread.")
            self.assertIn("[Page 3]", chunk_store.document_text(document)[0])
            chunk_store.clear_cache()

    def test_source_searches_when_referenced_chunks_are_not_documents(self):
        document = "d" * 64
        topic = {"node_id": "a1", "title": "Variance", "chunk_ids": ["ref"]}
        passage = {"chunk_id": "real", "provenance": "document", "page": 3, "text": "Variance measures spread."}
        for provenance in ("graph_metadata", "unknown"):
            with self.subTest(provenance=provenance), \
                 patch.object(course, "_fetch_chunks", return_value=[{"chunk_id": "ref", "provenance": provenance, "page": 1, "text": "Variance"}]), \
                 patch.object(course, "_search_chunks", return_value=[passage, passage]) as search:
                self.assertEqual(course._source(document, topic), "[Page 3] Variance measures spread.")
                search.assert_called_once_with(document, "Variance", 5)

    def test_source_does_not_search_when_references_have_valid_documents(self):
        passage = {"chunk_id": "real", "provenance": "document", "page": 7, "text": "A real passage."}
        chunks = [{"chunk_id": "metadata", "provenance": "graph_metadata", "page": 1, "text": "Heading"}, passage, passage]
        with patch.object(course, "_fetch_chunks", return_value=chunks), patch.object(course, "_search_chunks") as search:
            self.assertEqual(course._source("doc", {"title": "Example", "chunk_ids": ["ref"]}),
                             "[Page 7] A real passage.")
            search.assert_not_called()

    def test_source_filters_fallback_metadata_and_invalid_pages(self):
        chunks = [{"chunk_id": "metadata", "provenance": "graph_metadata", "page": 1, "text": "Heading"},
                  {"chunk_id": "unknown", "provenance": "unknown", "page": 2, "text": "Unknown"}]
        chunks.extend({"chunk_id": str(page), "provenance": "document", "page": page, "text": "Invalid"}
                      for page in (None, 0, -1, "abc", True))
        with patch.object(course, "_fetch_chunks", return_value=[]), patch.object(course, "_search_chunks", return_value=chunks):
            self.assertEqual(course._source("doc", {"title": "Example", "chunk_ids": ["missing"]}), "")

    def test_source_searches_when_referenced_document_has_invalid_page(self):
        bad = {"chunk_id": "bad", "provenance": "document", "page": None, "text": "Uncitable."}
        good = {"chunk_id": "good", "provenance": "document", "page": 2, "text": "Citable."}
        with patch.object(course, "_fetch_chunks", return_value=[bad]), \
             patch.object(course, "_search_chunks", return_value=[good]) as search:
            self.assertEqual(course._source("doc", {"title": "Example", "chunk_ids": ["bad"]}), "[Page 2] Citable.")
            search.assert_called_once_with("doc", "Example", 5)

    def test_source_without_references_uses_document_search(self):
        passage = {"chunk_id": "real", "provenance": "document", "page": 5, "text": "Document text."}
        with patch.object(course, "_fetch_chunks") as fetch, patch.object(course, "_search_chunks", return_value=[passage]) as search:
            self.assertEqual(course._source("doc", {"title": "Example"}), "[Page 5] Document text.")
            fetch.assert_not_called()
            search.assert_called_once_with("doc", "Example", 5)

    def test_source_logs_retrieval_failures_and_tries_search(self):
        passage = {"chunk_id": "real", "provenance": "document", "page": 5, "text": "Document text."}
        with patch.object(course, "_fetch_chunks", side_effect=RuntimeError("store unavailable")), \
             patch.object(course, "_search_chunks", return_value=[passage]), \
             self.assertLogs(course._LOGGER, level="WARNING") as logs:
            self.assertEqual(course._source("doc", {"title": "Example", "chunk_ids": ["ref"]}), "[Page 5] Document text.")
        self.assertIn("store unavailable", logs.output[0])

    def test_source_logs_search_failure(self):
        with patch.object(course, "_search_chunks", side_effect=RuntimeError("search unavailable")), \
             self.assertLogs(course._LOGGER, level="WARNING") as logs:
            self.assertEqual(course._source("doc", {"title": "Example"}), "")
        self.assertIn("search unavailable", logs.output[0])

    def test_no_instructional_source_persists_insufficient_draft(self):
        self.env(graph_one_chapter(), make_complete(), source=lambda *_: "")
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        result = course.teach_unit(document, chat, unit_id)
        unit = result["chapters"][0]["units"][0]
        self.assertEqual(unit["lesson"]["provenance"], "insufficient_source")
        self.assertFalse(unit["lesson"]["validated"])
        self.assertTrue(unit["lesson"]["warnings"])
        self.assertEqual(result["atoms"][0]["status"], "not_started")
        self.assertEqual(unit["status"], "not_started")
        self.assertNotIn("Page 1", unit["lesson"]["markdown"])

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

    def test_unit_assessment_gates_progress_at_seventy_percent(self):
        analysis = {"groups": [{"atom_ids": ["a1", "a2"], "rationale": "related"}]}
        self.env(graph_one_chapter(), make_complete(analysis=analysis))
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 1")
        unit = roadmap["chapters"][0]["units"][0]
        course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])

        test = course.test("d" * 64, "chat-12345", "a1")["atoms"][0]["test"]
        result = course.submit("d" * 64, "chat-12345", "a1", test["id"], ["A"] * 3)
        self.assertEqual(result["chapters"][0]["units"][0]["status"], "in_progress")

        questions = [{**QUESTIONS[0], "question": f"Unit question {index}"} for index in range(5)]
        with patch.object(course, "_atom_questions", return_value=questions):
            test = course.unit_test("d" * 64, "chat-12345", unit["unit_id"])["chapters"][0]["units"][0]["assessment"]
            self.assertEqual(len(test["questions"]), 5)
            self.assertNotIn("answer", test["questions"][0])
            result = course.unit_submit("d" * 64, "chat-12345", unit["unit_id"], test["id"], ["A", "A", "A", "B", "B"])
            self.assertFalse(result["result"]["passed"])
            self.assertEqual(result["chapters"][0]["units"][0]["status"], "in_progress")
            test = course.unit_test("d" * 64, "chat-12345", unit["unit_id"])["chapters"][0]["units"][0]["assessment"]
            with patch.object(course, "_review_answer", side_effect=[{"score": value} for value in [100, 100, 100, 50, 0]]):
                result = course.unit_submit("d" * 64, "chat-12345", unit["unit_id"], test["id"], ["A"] * 5)
            self.assertEqual(result["result"]["score"], 70)
            self.assertTrue(result["result"]["passed"])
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
            for node_id in unit["atom_ids"]:
                test = next(atom for atom in course.test("d" * 64, "chat-12345", node_id)["atoms"]
                            if atom["node_id"] == node_id)["test"]
                course.submit("d" * 64, "chat-12345", node_id, test["id"], ["A"] * 3)
            test = next(item for item in course.unit_test("d" * 64, "chat-12345", unit["unit_id"])["chapters"][0]["units"] if item["unit_id"] == unit["unit_id"])["assessment"]
            course.unit_submit("d" * 64, "chat-12345", unit["unit_id"], test["id"], ["A"] * len(test["questions"]))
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

    def test_legacy_title_only_lesson_does_not_advance_atom(self):
        self.env(graph_one_chapter(), lambda *args: "One")
        with patch.object(course, "_adaptive", return_value=False):
            result = course.teach("d" * 64, "chat-12345", "a1")
        self.assertEqual(result["atoms"][0]["lesson"], "One")
        self.assertEqual(result["atoms"][0]["status"], "not_started")
        with self.assertRaises(ValueError):
            course.test("d" * 64, "chat-12345", "a1")

    def test_interactive_start_preserves_insufficient_source_draft(self):
        self.env(graph_one_chapter(), make_complete(), source=lambda *_: "")
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        result = course.interactive_action(document, chat, unit_id, "start")
        self.assertEqual(result["chapters"][0]["units"][0]["lesson"]["provenance"], "insufficient_source")
        persisted = course.read(document, chat)["chapters"][0]["units"][0]["lesson"]
        self.assertEqual(persisted["provenance"], "insufficient_source")
        self.assertTrue(persisted["warnings"])
        self.assertEqual(result["atoms"][0]["status"], "not_started")

    def test_interactive_start_retries_cached_unverified_lesson(self):
        available = {"value": False}
        self.env(graph_one_chapter(), make_complete(),
                 source=lambda *_: "[Page 1] Source for One" if available["value"] else "")
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        first = course.teach_unit(document, chat, unit_id)["chapters"][0]["units"][0]["lesson"]
        self.assertFalse(first["validated"])
        available["value"] = True
        question = {"question": "Why?", "expected_reasoning": "Because", "misconceptions": []}
        with patch.object(course.interactive, "question", return_value=question):
            result = course.interactive_action(document, chat, unit_id, "start", "en")
        unit = result["chapters"][0]["units"][0]
        self.assertTrue(unit["lesson"]["validated"])
        self.assertEqual(unit["interactive"]["status"], "waiting_for_answer")
        self.assertEqual(result["atoms"][0]["status"], "taught")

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
                          return_value=[{"chunk_id": "c-a1", "page": 1, "text": "x", "provenance": "document"}]) as fetch:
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
            for node_id in unit["atom_ids"]:
                test = next(atom for atom in course.test("d" * 64, "chat-12345", node_id)["atoms"]
                            if atom["node_id"] == node_id)["test"]
                course.submit("d" * 64, "chat-12345", node_id, test["id"], ["A"] * 3)
            tested = course.unit_test("d" * 64, "chat-12345", unit["unit_id"])
            test = next(item for item in tested["chapters"][0]["units"] if item["unit_id"] == unit["unit_id"])["assessment"]
            course.unit_submit("d" * 64, "chat-12345", unit["unit_id"], test["id"], ["A"] * len(test["questions"]))
        quiz = course.chapter_quiz("d" * 64, "chat-12345", "Chapter 1")["chapters"][0]["quiz"]
        course.chapter_submit("d" * 64, "chat-12345", "Chapter 1", quiz["id"], ["A"] * len(quiz["questions"]))
        roadmap = course.teaching_plan("d" * 64, "chat-12345", "Chapter 2")
        self.assertTrue(roadmap["chapters"][1]["unlocked"])
        unit = roadmap["chapters"][1]["units"][0]
        result = course.teach_unit("d" * 64, "chat-12345", unit["unit_id"])
        self.assertEqual(result["progress"]["units_total"], 3)
        self.assertEqual(result["progress"]["units_complete"], 2)

    def test_source_deduplicates_same_content_and_normalizes_persian_pages(self):
        first = {"chunk_id": "first", "provenance": "document", "page": "۱۲", "text": "متن فارسی"}
        duplicate = {"chunk_id": "second", "provenance": "document", "page": "12", "text": "متن فارسی"}
        with patch.object(course, "_fetch_chunks", return_value=[first, duplicate]), \
             patch.object(course, "_search_chunks") as search:
            self.assertEqual(course._source("doc", {"title": "شبکه", "chunk_ids": ["first", "second"]}),
                             "[Page 12] متن فارسی")
            search.assert_not_called()

    def test_source_missing_references_logs_missing_content_not_failure(self):
        with patch.object(course, "_fetch_chunks", return_value=[]), \
             patch.object(course, "_search_chunks", return_value=[]), \
             self.assertLogs(course._LOGGER, level="INFO") as logs:
            self.assertEqual(course._source("doc", {"title": "شبکه", "chunk_ids": ["missing"]}), "")
        self.assertTrue(any("No eligible document chunks" in line for line in logs.output))
        self.assertFalse(any("Could not" in line for line in logs.output))

    def _persian_lesson(self, citation):
        unit = {"unit_id": "u1", "atom_ids": ["a1"], "learning_objectives": ["Explain PCA"],
                "atom_titles": {"a1": "PCA"}, "teaching_depth": "standard"}
        raw = {"sections": [{
            "title": "PCA", "atom_ids": ["a1"],
            "content": f"PCA uses Eigenvalue decomposition to reduce dimensions. {citation}",
            "source_refs": [],
        }]}
        lesson, _ = teacher.parse_lesson(json.dumps(raw), unit)
        sources = [{"node_id": "a1", "title": "PCA", "objective": "Explain PCA",
                    "source": "[Page 12] PCA uses Eigenvalue decomposition.",
                    "pages": ["۱۲"]}]
        return unit, lesson, sources

    def test_persian_and_arabic_page_citations_are_normalized(self):
        citations = ["[Page 12]", "[صفحه ۱۲]", "صفحهٔ ۱۲", "صفحه 12", "صفحه ١٢", "Page 12"]
        for citation in citations:
            with self.subTest(citation=citation):
                unit, lesson, sources = self._persian_lesson(citation)
                calls = []

                def complete(*args):
                    calls.append(1)
                    return json.dumps({"assessments": [
                        {"atom_id": "a1", "explains": True, "grounded": True}]})

                teacher.validate_grounded_coverage(lesson, unit, sources, complete)
                self.assertTrue(lesson["validated"], citation)
                self.assertEqual(len(calls), 1)

    def test_multiple_pages_in_one_citation_are_validated(self):
        unit = {"unit_id": "u1", "atom_ids": ["a1"], "learning_objectives": ["Explain PCA"],
                "atom_titles": {"a1": "PCA"}, "teaching_depth": "standard"}
        raw = {"sections": [{
            "title": "PCA", "atom_ids": ["a1"],
            "content": "PCA uses Eigenvalue decomposition. صفحه ۱۲ و ۱۴",
            "source_refs": [],
        }]}
        lesson, _ = teacher.parse_lesson(json.dumps(raw), unit)
        sources = [{"node_id": "a1", "title": "PCA", "objective": "Explain PCA",
                    "source": "[Page 12] PCA. [Page 14] Eigenvalues.", "pages": ["12", "14"]}]
        teacher.validate_grounded_coverage(lesson, unit, sources, lambda *_: json.dumps({
            "assessments": [{"atom_id": "a1", "explains": True, "grounded": True}]}))
        self.assertTrue(lesson["validated"])

    def test_page_parser_does_not_treat_counts_after_comma_as_pages(self):
        self.assertEqual(teacher.page_numbers_from_ref("طبق تمرین صفحه ۹۶، ۱۰۰ نمونه"), ["96"])
        self.assertEqual(teacher.page_numbers_from_ref("صفحه ۱۲ و ۱۴"), ["12", "14"])

    def test_invented_persian_page_citation_is_rejected_before_verifier(self):
        unit, lesson, sources = self._persian_lesson("صفحهٔ ۹۹")
        teacher.validate_grounded_coverage(
            lesson, unit, sources,
            lambda *_: self.fail("invented page must be rejected before semantic verification"))
        self.assertFalse(lesson["validated"])
        self.assertIn("citation_invalid", [item["code"] for item in lesson["diagnostics"]])

    def test_unverifiable_source_refs_without_pages_are_rejected(self):
        for mutation in ("section_ref", "atom_source"):
            with self.subTest(mutation=mutation):
                unit, lesson, sources = self._persian_lesson("Page 12")
                if mutation == "section_ref":
                    lesson["sections"][0]["source_refs"] = ["منبع نامشخص"]
                else:
                    lesson["sources"] = [{"atom_id": "a1", "ref": "منبع نامشخص"}]
                teacher.validate_grounded_coverage(
                    lesson, unit, sources,
                    lambda *_: self.fail("unverifiable source refs must be rejected before verification"))
                self.assertFalse(lesson["validated"])
                self.assertIn("citation_invalid", [item["code"] for item in lesson["diagnostics"]])

    def test_verifier_payload_maps_objective_source_and_section(self):
        unit, lesson, sources = self._persian_lesson("Page 12")
        seen = {}

        def complete(system, payload, limit):
            seen["payload"] = json.loads(payload)
            return json.dumps({"assessments": [
                {"atom_id": "a1", "explains": True, "grounded": True}] * 3})

        teacher.validate_grounded_coverage(lesson, unit, sources, complete)
        atom = seen["payload"]["atoms"][0]
        self.assertEqual(atom["atom_id"], "a1")
        self.assertEqual(atom["objective"], "Explain PCA")
        self.assertEqual(atom["pages"], ["12"])
        self.assertIn("PCA uses Eigenvalue", atom["source"])
        self.assertEqual(atom["sections"][0]["atom_ids"], ["a1"])
        self.assertTrue(lesson["validated"])

    def test_verifier_conflicting_duplicate_assessments_fail_closed(self):
        unit, lesson, sources = self._persian_lesson("Page 12")
        teacher.validate_grounded_coverage(lesson, unit, sources, lambda *_: json.dumps({
            "assessments": [
                {"atom_id": "a1", "explains": True, "grounded": True},
                {"atom_id": "a1", "explains": True, "grounded": False},
            ]}))
        self.assertFalse(lesson["validated"])
        self.assertIn("verifier_invalid_response", [item["code"] for item in lesson["diagnostics"]])

    def test_verifier_timeout_and_malformed_response_are_distinct(self):
        def timeout(*args):
            raise TimeoutError("slow verifier")

        cases = [(timeout, "verifier_unavailable"), (lambda *_: "not json", "verifier_invalid_response")]
        for complete, code in cases:
            with self.subTest(code=code):
                unit, lesson, sources = self._persian_lesson("Page 12")
                teacher.validate_grounded_coverage(lesson, unit, sources, complete)
                self.assertFalse(lesson["validated"])
                self.assertIn(code, [item["code"] for item in lesson["diagnostics"]])

    def test_semantic_coverage_failures_are_diagnosed(self):
        cases = [(True, False, "semantic_ungrounded"), (False, True, "objective_not_explained")]
        for explains, grounded, code in cases:
            with self.subTest(code=code):
                unit, lesson, sources = self._persian_lesson("Page 12")
                teacher.validate_grounded_coverage(lesson, unit, sources, lambda *_, e=explains, g=grounded: json.dumps({
                    "assessments": [{"atom_id": "a1", "explains": e, "grounded": g}]}))
                self.assertFalse(lesson["validated"])
                self.assertIn(code, [item["code"] for item in lesson["diagnostics"]])

    def test_verifier_json_with_trailing_prose_and_braces_is_parsed(self):
        unit, lesson, sources = self._persian_lesson("Page 12")
        raw = ('{"assessments":[{"atom_id":"a1","explains":true,"grounded":false}]}\n\n'
               'Reasoning: $\\sqrt{(x-\\mu)^T\\Sigma^{-1}(x-\\mu)}$')
        teacher.validate_grounded_coverage(lesson, unit, sources, lambda *_: raw)
        self.assertFalse(lesson["validated"])
        self.assertIn("semantic_ungrounded", [item["code"] for item in lesson["diagnostics"]])

    def test_interactive_start_rejects_genuinely_unverified_lesson(self):
        base = make_complete()

        def complete(system, user, limit):
            if "Lesson coverage verifier" in system:
                return json.dumps({"assessments": [
                    {"atom_id": item["atom_id"], "explains": True, "grounded": False}
                    for item in json.loads(user)["atoms"]]})
            return base(system, user, limit)

        self.env(graph_one_chapter(), complete)
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        first = course.teach_unit(document, chat, unit_id)["chapters"][0]["units"][0]["lesson"]
        self.assertFalse(first["validated"])
        with patch.object(course.interactive, "question") as question:
            result = course.interactive_action(document, chat, unit_id, "start", "en")
        unit = result["chapters"][0]["units"][0]
        self.assertIsNone(unit["interactive"])
        self.assertFalse(unit["lesson"]["validated"])
        question.assert_not_called()

    def test_interactive_start_after_successful_persian_validation(self):
        base = make_complete()

        def complete(system, user, limit):
            if "Lesson coverage verifier" in system:
                return json.dumps({"assessments": [
                    {"atom_id": item["atom_id"], "explains": True, "grounded": True}
                    for item in json.loads(user)["atoms"]]})
            if "Interactive tutor prompt" in system:
                return json.dumps({"question": "چرا؟", "expected_reasoning": "چون", "misconceptions": []})
            if "curriculum analyst" in system:
                return "{}"
            data = json.loads(user)
            return json.dumps({"title": "درس", "sections": [{
                "title": atom["title"], "atom_ids": [atom["node_id"]],
                "content": "این درس مفهوم را با جزئیات توضیح می‌دهد.", "source_refs": ["صفحه ۱"],
            } for atom in data["atoms"]]})

        self.env(graph_one_chapter(), complete, source=lambda *_: "[Page 1] منبع فارسی")
        document, chat = "d" * 64, "chat-12345"
        unit_id = course.teaching_plan(document, chat, "Chapter 1")["chapters"][0]["units"][0]["unit_id"]
        result = course.interactive_action(document, chat, unit_id, "start", "fa")
        unit = result["chapters"][0]["units"][0]
        self.assertTrue(unit["lesson"]["validated"])
        self.assertEqual(unit["interactive"]["status"], "waiting_for_answer")
        self.assertEqual(unit["interactive"]["language"], "fa")


if __name__ == "__main__":
    unittest.main()

"""Book-question extraction and book-first test construction."""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages import book_questions
from process.stages import stage_01_quiz as quiz
from process.stages import stage_02_03_course as course


def mcq(question, answer="A"):
    return {"question": question,
            "options": {letter: f"option {letter}" for letter in "ABCD"},
            "answer": answer, "explanation": "Because the book says so."}


class BookQuestionsTest(unittest.TestCase):
    def test_extracts_numbered_and_sentence_questions_from_collapsed_text(self):
        text = ("Chapter 1 Exercises 1. What is a token? 2. Explain how attention works. "
                "3. The sky is blue. 4. Why does scaling help?")
        questions = book_questions.find_book_questions(text)
        self.assertIn("What is a token?", questions)
        self.assertIn("Explain how attention works.", questions)
        self.assertIn("Why does scaling help?", questions)
        self.assertFalse(any("sky is blue" in question for question in questions))

    def test_prefers_a_book_question_then_fills_from_the_book_text(self):
        book_text = "Exercises 1. What is a token?"
        calls = []

        def complete(system, user, limit):
            calls.append(system)
            if "candidate list" in system:
                return json.dumps({"questions": [mcq("What is a token?")]})
            return json.dumps({"questions": [mcq("Generated one?"), mcq("Generated two?")]})

        questions = book_questions.build_questions(
            "Source passage about tokens.", book_text, complete, count=3, topic_title="Tokens")
        self.assertEqual(len(questions), 3)
        self.assertEqual(questions[0]["origin"], "book")
        self.assertEqual(questions[0]["question"], "What is a token?")
        self.assertEqual([q["origin"] for q in questions[1:]], ["generated", "generated"])

    def test_rejects_an_invented_question_and_falls_back_to_generation(self):
        book_text = "Exercises 1. What is a token?"

        def complete(system, user, limit):
            if "candidate list" in system:
                return json.dumps({"questions": [mcq("Invented question?")]})
            return json.dumps({"questions": [mcq(f"Generated {i}?") for i in range(3)]})

        questions = book_questions.build_questions(
            "Source passage.", book_text, complete, count=3, topic_title="Tokens")
        self.assertEqual(len(questions), 3)
        self.assertTrue(all(q["origin"] == "generated" for q in questions))

    def test_generates_from_book_text_when_the_book_has_no_questions(self):
        def complete(system, user, limit):
            return json.dumps({"questions": [mcq(f"Generated {i}?") for i in range(3)]})

        questions = book_questions.build_questions(
            "Source passage.", "Plain book text with no exercises.", complete,
            count=3, topic_title="Tokens")
        self.assertEqual(len(questions), 3)
        self.assertTrue(all(q["origin"] == "generated" for q in questions))

    def test_agent_can_return_more_questions_than_the_planning_estimate(self):
        def complete(system, user, limit):
            return json.dumps({"questions": [mcq(f"Generated {i}?") for i in range(5)]})

        questions = book_questions.build_questions(
            "A detailed source passage.", "No exercise questions here.", complete,
            count=2, topic_title="Tokens")
        self.assertEqual(len(questions), 5)

    def test_explanatory_question_and_free_text_grading_are_supported(self):
        def complete(system, user, limit):
            if "candidate list" in system:
                return json.dumps({"questions": [{
                    "type": "explanatory", "question": "Explain how tokens are used.",
                    "expected_answer": "Tokens represent pieces of text.",
                    "explanation": "Mention text representation."}]})
            raise AssertionError("A valid book question should not need regeneration.")

        questions = book_questions.build_questions(
            "Tokens represent text pieces.", "Exercises 1. Explain how tokens are used.",
            complete, count=1, topic_title="Tokens")
        self.assertEqual(questions[0]["type"], "explanatory")
        with patch.object(course, "_complete", return_value=json.dumps({
                "score": 90, "feedback": "Correct; equivalent wording accepted."})):
            review = course._review_answer(questions[0], "They split text into representable pieces.")
        self.assertEqual(review["score"], 90)
        self.assertTrue(review["correct"])

    def test_uses_all_available_book_questions_without_generation(self):
        book_text = "Exercises 1. What is a token? 2. Why use attention? 3. How do tokens work?"
        calls = []

        def complete(system, user, limit):
            calls.append(system)
            return json.dumps({"questions": [mcq("What is a token?"),
                                             mcq("Why use attention?"),
                                             mcq("How do tokens work?")]})

        questions = book_questions.build_questions(book_text, book_text, complete,
                                                   count=3, topic_title="Tokens")
        self.assertEqual([q["origin"] for q in questions], ["book"] * 3)
        self.assertEqual(len(calls), 1)

    def test_duplicate_book_questions_only_fill_remaining_slots(self):
        book_text = "Exercises 1. What is a token? 2. Why use attention?"
        calls = []

        def complete(system, user, limit):
            calls.append((system, json.loads(user)["count"]))
            if "candidate list" in system:
                return json.dumps({"questions": [mcq("What is a token?"),
                                                 mcq("What is a token?"),
                                                 mcq("Why use attention?")]})
            return json.dumps({"questions": [mcq("Generated from the text?")]})

        questions = book_questions.build_questions(book_text, book_text, complete,
                                                   count=3, topic_title="Tokens")
        self.assertEqual([q["origin"] for q in questions], ["book", "book", "generated"])
        self.assertEqual([count for _, count in calls], [3, 1])

    def test_final_quiz_prefers_book_question_before_generating(self):
        calls = []

        def complete(system, user, limit):
            calls.append(json.loads(user)["count"])
            if "candidate list" in system:
                return json.dumps({"questions": [mcq("What is a token?")]})
            return json.dumps({"questions": [mcq(f"Generated {index}?")
                                             for index in range(7)]})

        with tempfile.TemporaryDirectory() as directory:
            with (patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}),
                  patch.object(quiz, "_all_text", return_value=("Exercises 1. What is a token?", "Tokens")),
                  patch.object(course, "read", return_value={"ready_for_final": True}),
                  patch.object(quiz, "_complete", side_effect=complete)):
                result = quiz.generate("a" * 64, "chat-12345", final=True)
                self.assertEqual(len(result["questions"]), 8)
                self.assertEqual(result["questions"][0]["question"], "What is a token?")
                self.assertEqual(calls, [3, 2])

    def test_document_quiz_keeps_all_book_questions_without_a_global_cap(self):
        section = 0

        def build(source, book, complete, count, title):
            nonlocal section
            section += 1
            return [{**mcq(f"Book {section}?"), "origin": "book"}] + [
                {**mcq(f"Generated {section}-{index}?"), "origin": "generated"}
                for index in range(7)]

        with tempfile.TemporaryDirectory() as directory:
            with (patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}),
                  patch.object(course, "read", return_value={}),
                  patch.object(quiz, "_all_text", return_value=("x" * (5000 * 6), "Book")),
                  patch.object(quiz.book_questions, "build_questions", side_effect=build)):
                result = quiz.generate("a" * 64, "chat-12345")
                self.assertEqual(len(result["questions"]), 48)
                self.assertEqual([question["question"] for question in result["questions"][:6]],
                                 [f"Book {index}?" for index in range(1, 7)])

    def test_document_quiz_prepares_sections_concurrently_in_document_order(self):
        barrier = threading.Barrier(2, timeout=5)

        def build(source, book, complete, count, title):
            barrier.wait()
            return [{**mcq(title), "origin": "book"}]

        with tempfile.TemporaryDirectory() as directory:
            with (patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}),
                  patch.object(course, "read", return_value={}),
                  patch.object(quiz, "_all_text", return_value=("x" * 10000, "Book")),
                  patch.object(quiz.book_questions, "build_questions", side_effect=build)):
                result = quiz.generate("a" * 64, "chat-12345")
        self.assertEqual([item["question"] for item in result["questions"]],
                         ["Book (section 1/2)", "Book (section 2/2)"])

    def test_qwen_quiz_requests_disable_reasoning_and_bound_output(self):
        with (patch.dict(os.environ, {"SOURCE": "gapgpt", "AGENT_MODEL": "qwen3.8-flash"}),
              patch.object(quiz, "_complete", return_value="{}") as complete):
            quiz._quiz_complete("system", "question", 5000)
        complete.assert_called_once_with(
            "system For this quiz, return at most three questions with concise options and explanations.",
            "question\n/no_think", 3000)


if __name__ == "__main__":
    unittest.main()

"""Book-question extraction and book-first test construction."""
import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages import book_questions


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


if __name__ == "__main__":
    unittest.main()
